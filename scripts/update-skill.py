#!/usr/bin/env python3
"""update-skill.py — 已装技能的「检查更新 / 执行更新」（v1.2）。

先比锚点，再谈下载：
  check  : 读 .skill-origin.json 的 commit → git ls-remote（默认通道；设置了 SKILL_HTTPS_PROXY 才追加代理）→ 判定
  update : 下载 codeload → 文件级比对 → 打印计划 → (需 --yes) 备份 → 整体覆盖 → 复验 → 记一条 record

用法:
  python update-skill.py check  --skill <name> [--deep] [--json]
  python update-skill.py check  --all
  python update-skill.py update --skill <name> [--yes] [--force]
  python update-skill.py update --group <GroupName> [--yes]

约定（v1.2 决策）：
  · 默认 commit 级判定（零成本）；--deep 才下载做文件级比对
  · 无登记卡 / 无 commit → 报「无更新依据」并停止，绝不猜仓库（自建技能即属此类）
  · 本地有补丁（localPatches 非空或比对出 local_only）→ 覆盖 + 打印补丁清单要求重施，不做三方合并
  · 备份：<dataHome>/backups/<repo>-<时间戳>/，不自动清理
  · 失败零改动；备份不成功即中止
  · 不改 version，只记录 旧 commit → 新 commit
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

# 数据根：WORKBUDDY_HOME 优先，默认 ~/.workbuddy（与 run.sh 同一口径）
DATA_HOME = os.environ.get("WORKBUDDY_HOME") or os.path.join(os.path.expanduser("~"), ".workbuddy")
SKILLS_ROOT = os.path.join(DATA_HOME, "skills")
BACKUPS = os.path.join(DATA_HOME, "backups")
# 代理：仅当显式设置 SKILL_HTTPS_PROXY 时才启用第二通道；未设置则不做任何代理切换
PROXY = os.environ.get("SKILL_HTTPS_PROXY", "").strip()
HERE = os.path.dirname(os.path.abspath(__file__))
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".idea", ".vscode"}
SKIP_FILES = {".skill-origin.json"}   # 本机元数据，不算本地自定义

# 平台安装痕迹：存在即拒绝本地替换（会破坏平台元数据，且平台升级会覆盖本地改动）
PLATFORM_MARKERS = ("_skillhub_meta.json", "_knot_meta.json")

# 覆盖时永不触碰的本地状态（用户配置 / 审计记录）
PRESERVE_EXACT = {"config.json", "_skillhub_meta.json", "_knot_meta.json"}
PRESERVE_PREFIX = ("_audits/",)


def is_preserved(rel):
    """rel 为仓库相对路径（/ 分隔）。命中则不覆盖、且不参与复验失败判定"""
    return rel in PRESERVE_EXACT or any(rel.startswith(p) for p in PRESERVE_PREFIX)


def load_mod(filename, modname):
    spec = importlib.util.spec_from_file_location(modname, os.path.join(HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ops = load_mod("artifact-ops.py", "artifact_ops")


# ---------- 文件级比对 ----------

def rel_is_skipped(dp, fn, root):
    if fn in SKIP_FILES:
        return True
    return False


def scan_tree(root):
    out = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for fn in fns:
            if rel_is_skipped(dp, fn, root):
                continue
            fp = os.path.join(dp, fn)
            rel = os.path.relpath(fp, root).replace("\\", "/")
            try:
                with open(fp, "rb") as f:
                    out[rel] = hashlib.md5(f.read()).hexdigest()
            except OSError:
                out[rel] = "ERR"
    return out


def diff_tree(local, repo):
    a, b = scan_tree(local), scan_tree(repo)
    return {
        "changed": sorted(k for k in a if k in b and a[k] != b[k]),
        "repo_added": sorted(k for k in b if k not in a),
        "local_only": sorted(k for k in a if k not in b),
    }


# ---------- 网络 ----------

def curl_download(url, dest):
    """先走默认通道；仅当设置了 SKILL_HTTPS_PROXY 时才追加代理通道。返回 (ok, channel)。"""
    base = ["curl", "-sL", "--max-time", "300", "-o", dest]
    attempts = [("default", [])]
    if PROXY:
        attempts.append(("proxy", ["-x", PROXY]))
    for channel, extra in attempts:
        try:
            r = subprocess.run(base + extra + [url], capture_output=True, text=True, timeout=330)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0 and os.path.isfile(dest) and os.path.getsize(dest) > 0:
            return True, channel
    return False, ""


def safe_extract(zf, dest):
    """解压并拒绝越界条目（zip-slip 防护）。返回被拒条目列表。

    不使用 extractall：逐条判定目标路径必须落在 dest 之内，
    含绝对路径或 `..` 的条目一律拒绝，防止恶意包写出临时目录。
    """
    dest_abs = os.path.abspath(dest)
    bad = []
    for name in zf.namelist():
        if name.endswith("/"):
            continue
        target = os.path.abspath(os.path.join(dest, name))
        if not (target == dest_abs or target.startswith(dest_abs + os.sep)):
            bad.append(name)
            continue
        parent = os.path.dirname(target) or dest_abs
        os.makedirs(parent, exist_ok=True)
        with zf.open(name) as src, open(target, "wb") as out:
            shutil.copyfileobj(src, out)
    return bad


def locate_skill_root(extract_dir, skill):
    """在解压树中定位目标技能根（支持根级 / 子目录 / 集合内）。"""
    if os.path.isfile(os.path.join(extract_dir, "SKILL.md")):
        return extract_dir
    tops = [os.path.join(extract_dir, d) for d in os.listdir(extract_dir) if os.path.isdir(os.path.join(extract_dir, d))]
    # 常见：codeload 会多包一层 <repo>-<branch>
    for t in tops:
        if os.path.isfile(os.path.join(t, "SKILL.md")):
            return t
        cand = os.path.join(t, skill)
        if os.path.isfile(os.path.join(cand, "SKILL.md")):
            return cand
        for d in sorted(os.listdir(t)):
            sub = os.path.join(t, d, skill)
            if os.path.isfile(os.path.join(sub, "SKILL.md")):
                return sub
    return None


# ---------- 判定 ----------

def judge(skill_dir, origin, branch=None, force=False):
    repo = (origin or {}).get("repo", "")
    if not repo:
        return {"status": "NO_ORIGIN", "reason": "无来源登记卡（自建技能 / 未登记来源）→ 无更新依据"}
    if not repo_path(repo):
        return {"status": "BAD_REPO", "reason": f"仓库地址不合规（需 owner/repo 或 github 链接）：{repo}"}
    local_commit = (origin or {}).get("commit", "")
    if not local_commit:
        return {"status": "NO_COMMIT", "reason": "登记卡缺 commit → 无法判定（不猜仓库、不猜版本）"}
    branch = branch or origin.get("branch") or "main"
    head, src = ops.ls_remote(repo, branch)
    if not head:
        return {"status": "UNREACHABLE", "reason": f"上游不可达（已试默认通道{'与代理' if PROXY else ''}）：{repo}"}
    if head == local_commit and not force:
        return {"status": "LATEST", "local": local_commit, "upstream": head, "channel": src, "repo": repo, "branch": branch}
    return {
        "status": "BEHIND" if head != local_commit else "FORCED",
        "local": local_commit,
        "upstream": head,
        "channel": src,
        "repo": repo,
        "branch": branch,
    }


# ---------- check ----------

def fmt(d):
    return (d or "")[:7] or "—"


def do_check_one(skill, deep=False, json_out=False):
    sd = ops.find_skill_dir(skill)
    if not sd:
        r = {"skill": skill, "status": "MISSING", "reason": "技能目录不存在"}
        if json_out:
            print(json.dumps(r, ensure_ascii=False))
        else:
            print(f"{skill:<34} MISSING  技能目录不存在")
        return r
    origin = ops.load_origin(sd)
    r = judge(sd, origin)
    r["skill"] = skill
    if r["status"] == "BEHIND" and deep:
        # 深度模式：下载后做文件级比对（成本高，按需）
        tmp = tempfile.mkdtemp(prefix="skill-check-")
        try:
            url = f"https://codeload.github.com/{repo_path(r['repo'])}/zip/refs/heads/{r['branch']}"
            z = os.path.join(tmp, "up.zip")
            ok, ch = curl_download(url, z)
            if ok:
                with zipfile.ZipFile(z) as zf:
                    bad = safe_extract(zf, tmp)
                if bad:
                    print(f"[WARN] 已拒绝 {len(bad)} 个越界条目（zip-slip）："
                          f"{', '.join(bad[:3])}", file=sys.stderr)
                root = locate_skill_root(tmp, skill)
                if root:
                    r["diff"] = diff_tree(sd, root)
                    r["downloadChannel"] = ch
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    if json_out:
        print(json.dumps(r, ensure_ascii=False))
        return r

    if r["status"] == "BEHIND":
        line = f"{skill:<34} BEHIND   {fmt(r['local'])} → {fmt(r['upstream'])}"
        if "diff" in r:
            d = r["diff"]
            line += f"   覆盖 {len(d['changed'])} / 新增 {len(d['repo_added'])} / 本地独有 {len(d['local_only'])}"
        print(line)
    else:
        print(f"{skill:<34} {r['status']:<8} {r.get('reason','')}")
    return r


REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*$")


def repo_path(repo):
    """规整为 owner/repo；不合规返回空串（由调用方按 BAD_REPO 处理）。"""
    p = re.sub(r"^https?://github\.com/", "", (repo or "").strip()).rstrip("/")
    if p.endswith(".git"):
        p = p[:-4]
    return p if REPO_RE.match(p) else ""


def iter_installed_skills(group=None):
    base = os.path.join(SKILLS_ROOT, group) if group else SKILLS_ROOT
    if not os.path.isdir(base):
        return []
    out = []
    for name in sorted(os.listdir(base)):
        top = os.path.join(base, name)
        if not os.path.isdir(top):
            continue
        if os.path.isfile(os.path.join(top, "SKILL.md")):
            out.append(name)
        else:
            for d in sorted(os.listdir(top)):
                if os.path.isfile(os.path.join(top, d, "SKILL.md")):
                    out.append(d)
    return out


STATUS_FILE = os.path.join(DATA_HOME, ".skill-update-status.json")


def iter_origin_skills(group=None):
    """只返回有来源登记卡（能判更新）的技能名；自建技能天然无更新依据。"""
    out = []
    for s in iter_installed_skills(group=group):
        sd = ops.find_skill_dir(s)
        if sd and ops.load_origin(sd).get("repo"):
            out.append(s)
    return out


def do_check_all(json_out=False):
    skills = iter_installed_skills()
    rows = []
    only_with_origin = []
    for s in skills:
        sd = ops.find_skill_dir(s)
        if sd and ops.load_origin(sd).get("repo"):
            only_with_origin.append(s)
    print(f"共 {len(skills)} 个技能，其中 {len(only_with_origin)} 个有来源登记卡（只有这些能判更新）\n", file=sys.stderr)
    for s in only_with_origin:
        rows.append(do_check_one(s, deep=False, json_out=json_out))
    behind = [r for r in rows if r["status"] == "BEHIND"]
    print(f"\n汇总：{len(rows)} 个可判，落后 {len(behind)} 个" + (f"：{', '.join(r['skill'] for r in behind)}" if behind else ""), file=sys.stderr)
    return rows


# ---------- status（更新台账） ----------

def do_status(refresh=False, group=None, json_out=False, exit_code=False):
    """更新台账：--refresh 联网体检并落盘；无参则读上次结果（零网络）。"""
    if refresh:
        entries = []
        for s in iter_origin_skills(group):
            sd = ops.find_skill_dir(s)
            if not sd:
                continue
            origin = ops.load_origin(sd)
            r = judge(sd, origin)
            entries.append({
                "skill": s,
                "status": r.get("status", ""),
                "local": r.get("local", origin.get("commit", "")),
                "upstream": r.get("upstream", ""),
                "repo": r.get("repo", origin.get("repo", "")),
                "branch": r.get("branch", origin.get("branch", "main")),
                "reason": r.get("reason", ""),
                "checkedAt": ops.now_min(),
            })
        data = {"generatedAt": ops.now_min(), "count": len(entries), "entries": entries}
        try:
            parent = os.path.dirname(STATUS_FILE)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(STATUS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        except OSError as e:
            print(f"[WARN] 台账写入失败（不影响本次输出）：{e}", file=sys.stderr)
    else:
        if not os.path.isfile(STATUS_FILE):
            print(f"[ERR] 尚无更新台账：{STATUS_FILE}", file=sys.stderr)
            print("      先跑：bash run.sh status --refresh", file=sys.stderr)
            return 3
        with open(STATUS_FILE, encoding="utf-8") as f:
            data = json.load(f)

    entries = data.get("entries", [])
    behind = [e for e in entries if e.get("status") == "BEHIND"]
    unreachable = [e for e in entries if e.get("status") == "UNREACHABLE"]

    if json_out:
        print(json.dumps(data, ensure_ascii=False, indent=1))
    else:
        print(f"更新台账（生成于 {data.get('generatedAt', '?')}，可判技能 {len(entries)} 个）\n")
        print(f"  {'技能':<30}{'本地':<10}{'上游':<10}{'状态':<14}依据")
        print(f"  {'-' * 30}{'-' * 10}{'-' * 10}{'-' * 14}{'-' * 24}")
        for e in entries:
            print(f"  {e.get('skill', ''):<30}{fmt(e.get('local')):<10}{fmt(e.get('upstream')):<10}"
                  f"{e.get('status', ''):<14}{e.get('reason', '')[:30]}")
        print(f"\n  落后 {len(behind)} 个" + (f"：{', '.join(e['skill'] for e in behind)}" if behind else "")
              + (f"；上游不可达 {len(unreachable)} 个：{', '.join(e['skill'] for e in unreachable)}" if unreachable else ""))

    if exit_code:
        return 10 if behind else (11 if unreachable else 0)
    return 0


# ---------- update ----------

def backup_dir(repo, skill):
    name = repo_path(repo).replace("/", "-") or skill
    ts = time.strftime("%Y%m%d-%H%M%S")
    dst = os.path.join(BACKUPS, f"{name}-{ts}")
    return dst


def do_update_one(skill, apply=False, force=False, strict_verify=False):
    sd = ops.find_skill_dir(skill)
    if not sd:
        print(f"[ERR] 技能目录不存在：{skill}", file=sys.stderr)
        return 1

    # 平台安装 → 拒绝本地替换（在联网判定之前拦下，避免白跑网络）
    markers = [m for m in PLATFORM_MARKERS if os.path.isfile(os.path.join(sd, m))]
    if markers:
        print(f"[PLATFORM] {skill} 属平台安装（检测到 {', '.join(markers)}）", file=sys.stderr)
        print("           本地替换会破坏平台元数据，且下次平台升级会覆盖你的改动。", file=sys.stderr)
        print("           正确做法：在 WorkBuddy 技能市场内更新；确需手动替换请先卸载再重装。", file=sys.stderr)
        return 6

    origin = ops.load_origin(sd)
    r = judge(sd, origin, force=force)
    status = r["status"]

    if status in ("NO_ORIGIN", "NO_COMMIT", "UNREACHABLE", "BAD_REPO"):
        print(f"[{status}] {skill}：{r['reason']}", file=sys.stderr)
        return 2
    if status == "LATEST":
        print(f"[LATEST] {skill} 已是最新（{fmt(r['local'])}）", file=sys.stderr)
        return 0

    print(f"[{status}] {skill}：{fmt(r['local'])} → {fmt(r['upstream'])}（{r['repo']}#{r['branch']}）")

    tmp = tempfile.mkdtemp(prefix="skill-update-")
    try:
        url = f"https://codeload.github.com/{repo_path(r['repo'])}/zip/refs/heads/{r['branch']}"
        z = os.path.join(tmp, "up.zip")
        ok, ch = curl_download(url, z)
        if not ok:
            print("[ERR] 下载失败（默认通道" + ("与代理" if PROXY else "") + "均失败）。提示：如需走代理，设置环境变量 SKILL_HTTPS_PROXY 后重试。", file=sys.stderr)
            return 3
        zip_sha = ops.sha256_file(z)
        prev_dl = origin.get("lastDownload") or {}
        prev_sha = prev_dl.get("zipSha256", "")
        verify_note = ""
        if prev_dl.get("commit") == r["upstream"] and prev_sha and prev_sha != zip_sha:
            msg = (f"同一 commit（{fmt(r['upstream'])}）的下载包哈希与上次记录不同："
                   f"{prev_sha[:12]} → {zip_sha[:12]}")
            if strict_verify:
                print(f"[ERR] {msg}；--strict-verify 下中止（本地零改动）", file=sys.stderr)
                return 7
            print(f"  ⚠️ {msg}（可能上游重打包；加 --strict-verify 可强制中止）")
            verify_note = "；下载包哈希与上次不同（已告警）"
        with zipfile.ZipFile(z) as zf:
            bad = safe_extract(zf, tmp)
        if bad:
            print(f"[ERR] 压缩包含 {len(bad)} 个越界条目（zip-slip），更新中止（本地零改动）："
                  f"{', '.join(bad[:3])}", file=sys.stderr)
            return 3
        new_root = locate_skill_root(tmp, skill)
        if not new_root:
            print("[ERR] 解压后未找到 SKILL.md，更新中止（本地零改动）", file=sys.stderr)
            return 3

        d = diff_tree(sd, new_root)
        total = len(d["changed"]) + len(d["repo_added"])
        print(f"  下载通道：{ch}")
        print(f"  将覆盖 {len(d['changed'])} 个 / 新增 {len(d['repo_added'])} 个 / 本地独有 {len(d['local_only'])} 个")
        if d["changed"][:8]:
            print(f"  变更示例：{', '.join(d['changed'][:8])}")
        patches = origin.get("localPatches") or []
        if patches or d["local_only"]:
            print("  ⚠️ 本地自定义需人工确认重施（不做三方合并）：")
            for p in patches:
                print(f"     - 补丁：{p}")
            if d["local_only"]:
                print(f"     - 本地独有文件：{', '.join(d['local_only'][:10])}")
        if total == 0 and not force:
            print("  文件层面无差异 → 仅回写 commit，不覆盖任何文件")

        if not apply:
            print("\n[计划模式] 未写盘。确认后加 --yes 执行。")
            return 0

        # 备份（必须成功才继续）
        bdir = backup_dir(r["repo"], skill)
        try:
            os.makedirs(os.path.dirname(bdir), exist_ok=True)
            shutil.copytree(sd, bdir)
        except OSError as e:
            print(f"[ERR] 备份失败，更新中止（本地零改动）：{e}", file=sys.stderr)
            return 4
        print(f"  备份：{bdir}")

        # 覆盖（保留本地独有文件 + 本地状态文件）
        kept_state = []
        for rel in list(d["changed"]) + list(d["repo_added"]):
            if is_preserved(rel):
                kept_state.append(rel)
                continue
            src = os.path.join(new_root, rel.replace("/", os.sep))
            dst = os.path.join(sd, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
        if kept_state:
            print(f"  保留本地状态 {len(kept_state)} 个（不覆盖）：{', '.join(kept_state[:8])}")

        # 复验（保留项不计入不一致）
        after = diff_tree(sd, new_root)
        bad = [x for x in after["changed"] + after["repo_added"] if not is_preserved(x)]
        if bad:
            print(f"[ERR] 复验失败，仍有 {len(bad)} 个文件与上游不一致；备份在 {bdir}", file=sys.stderr)
            return 5

        # 回写登记卡
        origin.update({
            "commit": r["upstream"],
            "commitSource": "ls-remote",
            "installedAt": ops.now_min(),
            "updatedAt": ops.now_min(),
            "fileCount": ops.dir_stats(sd)[0],
            "bytes": ops.dir_stats(sd)[1],
            "skillMdSha256": ops.sha256_file(os.path.join(sd, "SKILL.md")),
            "previousCommit": r["local"],
            "lastDownload": {"commit": r["upstream"], "zipSha256": zip_sha, "at": ops.now_min()},
        })
        ops.save_origin(sd, origin)

        # 记一条安装记录（旧 → 新）
        note = f"更新 {fmt(r['local'])} → {fmt(r['upstream'])}；覆盖 {len(d['changed'])}、新增 {len(d['repo_added'])}、保留本地独有 {len(d['local_only'])}；备份 {os.path.basename(bdir)}"
        if patches:
            note += "；需重施补丁 " + str(len(patches)) + " 项"
        note += verify_note
        subprocess.run([
            sys.executable, os.path.join(HERE, "artifact-ops.py"), "record",
            "--skill", skill, "--action", "update", "--commit", r["upstream"],
            "--note", note,
        ], check=False)

        # 更新影响摘要（仅当已有使用指南时生效）
        files = list(d["changed"]) + list(d["repo_added"])
        subprocess.run([
            sys.executable, os.path.join(HERE, "guide-ops.py"), "impact",
            "--skill", skill, "--old", r["local"], "--new", r["upstream"],
            "--files", ",".join(files), "--workspace", os.getcwd(),
        ], check=False)

        print(f"[OK] {skill} 已更新至 {fmt(r['upstream'])}；备份 {bdir}")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def do_update_all(apply=False, strict_verify=False):
    """批量更新所有落后的技能（串行 + 汇总）。"""
    targets = []
    for s in iter_origin_skills():
        sd = ops.find_skill_dir(s)
        if not sd:
            continue
        if judge(sd, ops.load_origin(sd))["status"] == "BEHIND":
            targets.append(s)
    print(f"可判技能中落后 {len(targets)} 个" + (f"：{', '.join(targets)}" if targets else ""))
    if not targets:
        return 0
    results = []
    for s in targets:   # 串行，避免代理并发失败
        results.append((s, do_update_one(s, apply=apply, strict_verify=strict_verify)))
    print("\n=== 汇总 ===")
    label = {0: "已更新/已最新", 2: "无更新依据", 3: "下载或解压失败", 4: "备份失败",
             5: "复验失败", 7: "包哈希变化（已中止）", 1: "目录不存在"}
    for s, c in results:
        print(f"  {s:<34} {label.get(c, c)}")
    return 0 if all(c in (0, 2) for _, c in results) else 6


def do_update_group(group, apply=False, strict_verify=False):
    skills = iter_installed_skills(group=group)
    print(f"组 {group}：{len(skills)} 个技能")
    results = []
    for s in skills:   # 串行，避免代理并发失败
        code = do_update_one(s, apply=apply, strict_verify=strict_verify)
        results.append((s, code))
    print("\n=== 汇总 ===")
    label = {0: "已最新/已更新", 2: "无更新依据", 3: "下载或解压失败", 4: "备份失败",
             5: "复验失败", 7: "包哈希变化（已中止）", 1: "目录不存在"}
    for s, c in results:
        print(f"  {s:<34} {label.get(c, c)}")
    bad = [s for s, c in results if c not in (0, 2)]
    return 0 if not bad else 6


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser(description="已装技能的检查更新 / 执行更新")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="只检查，不改动")
    c.add_argument("--skill", default=None)
    c.add_argument("--all", action="store_true")
    c.add_argument("--deep", action="store_true", help="下载后做文件级比对（成本高）")
    c.add_argument("--json", action="store_true")
    c.add_argument("--exit-code", action="store_true",
                   help="有落后 → 10；上游不可达 → 11（供定时任务判定）")

    st = sub.add_parser("status", help="更新台账：总览上次体检结果；--refresh 联网体检并落盘")
    st.add_argument("--refresh", action="store_true", help="联网检查并写台账（较慢）")
    st.add_argument("--group", default=None)
    st.add_argument("--json", action="store_true")
    st.add_argument("--exit-code", action="store_true", help="有落后 → 10；上游不可达 → 11")

    u = sub.add_parser("update", help="执行更新（默认计划模式，需 --yes 落盘）")
    u.add_argument("--skill", default=None)
    u.add_argument("--group", default=None)
    u.add_argument("--all", action="store_true", help="批量更新所有落后技能（串行）")
    u.add_argument("--yes", action="store_true", help="确认写盘")
    u.add_argument("--force", action="store_true", help="commit 相同也强制重下")
    u.add_argument("--strict-verify", action="store_true",
                   help="同一 commit 的下载包哈希与上次记录不同时中止（默认仅告警）")

    a = ap.parse_args()
    if a.cmd == "check":
        if a.all:
            rows = do_check_all(json_out=a.json)
            if a.exit_code:
                stat = [r.get("status") for r in (rows or [])]
                return 10 if "BEHIND" in stat else (11 if "UNREACHABLE" in stat else 0)
            return 0
        if not a.skill:
            print("[ERR] 需要 --skill 或 --all", file=sys.stderr)
            return 2
        r = do_check_one(a.skill, deep=a.deep, json_out=a.json)
        if a.exit_code and r:
            return 10 if r.get("status") == "BEHIND" else (11 if r.get("status") == "UNREACHABLE" else 0)
        return 0

    if a.cmd == "status":
        return do_status(refresh=a.refresh, group=a.group, json_out=a.json, exit_code=a.exit_code)

    if a.cmd == "update":
        if a.all:
            return do_update_all(apply=a.yes, strict_verify=a.strict_verify)
        if a.group:
            return do_update_group(a.group, apply=a.yes, strict_verify=a.strict_verify)
        if not a.skill:
            print("[ERR] 需要 --skill 或 --group", file=sys.stderr)
            return 2
        return do_update_one(a.skill, apply=a.yes, force=a.force, strict_verify=a.strict_verify)
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
