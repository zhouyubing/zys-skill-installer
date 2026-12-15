#!/usr/bin/env python3
"""artifact-ops.py — 技能安装产物的写入层：来源登记卡 / 安全审计报告 / 安装记录。

三个子命令共用同一套「落位判定」（引用 scripts/resolve-artifact-dir.py）。

  origin  写 <目标技能>/.skill-origin.json（来源卡，随技能走）
  audit   生成/追加 <skill>-安全审计报告-<YYYYMMDD>.md
  record  生成/追加 <skill>-安装记录-<YYYYMMDD>.md（文件名随最近动作日期改名）

设计要点：
  · 报告与记录首行固定写五个关联键（目标技能 / 路径 / commit / 落位依据 / 发起空间）
  · 记录文件改名后，把新路径回写进 .skill-origin.json 的 recordPath
  · 一律 --dry-run 可预演，不落盘
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import datetime

# 路径：技能根 / 数据根统一从 _paths 取（自我定位优先，不绑死任何客户端目录）
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402  路径推导单一来源（技能根/数据根，宿主无关）
SKILLS_ROOT, DATA_HOME = _paths.SKILLS_ROOT, _paths.DATA_HOME
RESOLVER = os.path.join(HERE, "resolve-artifact-dir.py")
# 代理：仅当显式设置 SKILL_HTTPS_PROXY 时才启用第二通道；未设置则不做任何代理切换
PROXY = os.environ.get("SKILL_HTTPS_PROXY", "").strip()
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".idea", ".vscode"}
SUFFIX_AUDIT = "安全审计报告"
SUFFIX_RECORD = "安装记录"


# ---------- 基础工具 ----------

def load_resolver():
    import importlib.util
    spec = importlib.util.spec_from_file_location("resolve_artifact_dir", RESOLVER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def today():
    return datetime.datetime.now().strftime("%Y%m%d")


def now_min():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def find_skill_dir(name):
    """在 skills 根与一级归集目录中定位目标技能目录。"""
    direct = os.path.join(SKILLS_ROOT, name)
    if os.path.isfile(os.path.join(direct, "SKILL.md")):
        return direct
    try:
        entries = sorted(os.listdir(SKILLS_ROOT))
    except OSError:
        return None
    for grp in entries:
        cand = os.path.join(SKILLS_ROOT, grp, name)
        if os.path.isfile(os.path.join(cand, "SKILL.md")):
            return cand
    return None


def dir_stats(path):
    count = 0
    size = 0
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in files:
            fp = os.path.join(root, fn)
            try:
                size += os.path.getsize(fp)
                count += 1
            except OSError:
                pass
    return count, size


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _api_branch_commit(repo, branch):
    """API 兜底：GET /repos/<o>/<r>/commits/<branch>（匿名 60/h；403 限流按失败处理）。"""
    m = re.match(r"^https?://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$", repo or "")
    if not m:
        return ""
    url = f"https://api.github.com/repos/{m.group(1)}/{m.group(2)}/commits/{branch}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "zys-skill-installer"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return (json.loads(resp.read().decode("utf-8")) or {}).get("sha", "")
    except Exception:
        return ""


def ls_remote(repo, branch, attempts=1, retry_gap=2.0, allow_api=False):
    """取上游 head commit。

    默认只试一轮（`judge` 等高频调用保持轻量）；`origin` 传 attempts=3 + allow_api=True：
    串行重试 + 轮间间隔，仍失败再走 GitHub API 兜底（与 SKILL.md 前置第 3 条口径一致：
    该通道偶发失败、重试可达，禁止并发）。
    失败来源：`unknown`（单轮未拿到）或 `unreachable`（重试 + API 兜底均失败）。
    """
    cmd = ["git", "ls-remote", repo, f"refs/heads/{branch}"]
    envs = [("ls-remote", None)]
    if PROXY:
        envs.append(("proxy", dict(os.environ, HTTPS_PROXY=PROXY, HTTP_PROXY=PROXY)))
    for i in range(max(1, attempts)):
        for source, env in envs:
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=20, env=env)
            except (OSError, subprocess.TimeoutExpired):
                continue
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.split()[0].strip(), source
        if i + 1 < attempts:
            time.sleep(retry_gap)
    if allow_api:
        sha = _api_branch_commit(repo, branch)
        if sha:
            return sha, "api"
    return "", ("unreachable" if (attempts > 1 or allow_api) else "unknown")


def header_block(skill, skill_path, commit, tier_reason, workspace):
    commit_txt = f"`{commit[:12]}`" if commit else "`未知`"
    return [
        f"> 目标技能：{skill} ｜ 路径：`{skill_path}` ｜ commit：{commit_txt}",
        f"> 落位依据：{tier_reason} ｜ 发起空间：`{workspace}` ｜ 生成：{now_min()}",
        "",
    ]


def branch_of(a, skill_dir):
    """--branch 未显式给出时，沿用登记卡里的分支，最后退回 main。"""
    if getattr(a, "branch", None):
        return a.branch
    if skill_dir:
        b = load_origin(skill_dir).get("branch")
        if b:
            return b
    return "main"


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def append_text(path, text):
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)


def read_text(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def load_origin(skill_dir):
    p = os.path.join(skill_dir, ".skill-origin.json")
    if os.path.isfile(p):
        try:
            return json.loads(read_text(p))
        except ValueError:
            return {}
    return {}


def save_origin(skill_dir, data, dry_run=False):
    p = os.path.join(skill_dir, ".skill-origin.json")
    if dry_run:
        print(f"[dry-run] 将写入 {p}")
        return p
    write_text(p, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    return p


def resolve_dir(workspace, override, skill=None):
    """skill 传技能绝对路径时，归集型技能会自动追加组名子目录（v1.4.0）。"""
    mod = load_resolver()
    return mod.resolve(workspace, override, skill)


# ---------- origin ----------

def cmd_origin(a):
    skill_dir = find_skill_dir(a.skill)
    if not skill_dir:
        print(f"[ERR] 未找到目标技能目录：{SKILLS_ROOT}\\<name> 或 {SKILLS_ROOT}\\<group>\\<name>（name={a.skill}）", file=sys.stderr)
        return 2

    commit, commit_source = a.commit or "", "manual"
    if not commit and a.repo:
        commit, commit_source = ls_remote(a.repo, a.branch, attempts=3, allow_api=True)

    count, size = dir_stats(skill_dir)
    sk = os.path.join(skill_dir, "SKILL.md")
    sha = sha256_file(sk) if os.path.isfile(sk) else ""

    r = resolve_dir(a.workspace, a.dir, skill_dir)
    old = load_origin(skill_dir)
    data = {
        "skill": a.skill,
        "skillPath": skill_dir,
        "repo": a.repo or old.get("repo", ""),
        "branch": a.branch,
        "commit": commit,
        "commitSource": commit_source,
        "commitDate": old.get("commitDate", ""),
        "method": a.method,
        "installedAt": now_min(),
        "firstInstalledAt": old.get("firstInstalledAt") or now_min(),
        "fileCount": count,
        "bytes": size,
        "skillMdSha256": sha,
        "auditVerdict": a.verdict or old.get("auditVerdict", ""),
        "artifactDir": r["dir"],
        "artifactTier": r["tier"],
        "auditReport": old.get("auditReport", ""),
        "recordPath": old.get("recordPath", ""),
        "localPatches": old.get("localPatches", []),
        "workspace": os.path.abspath(a.workspace),
    }
    p = save_origin(skill_dir, data, a.dry_run)
    if a.json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
    else:
        print(f"来源登记卡：{p}")
        if commit:
            print(f"  commit：{commit}（来源 {commit_source}）")
        else:
            print(f"  commit：未知（来源 {commit_source}）", file=sys.stderr)
            print("  ⚠️ 未取到 commit（已串行重试 3 次 + API 兜底仍失败）：该技能在更新台账中会显示 "
                  "NO_COMMIT（无更新依据），无法进入更新管理。\n"
                  f"     请稍后重跑：bash run.sh origin --skill {a.skill} --repo {a.repo} 补齐 commit。",
                  file=sys.stderr)
        print(f"  文件 {count} 个 / {size} B　SKILL.md sha256={sha[:16]}…")
        print(f"  落位判定：档 {r['tier']} → {r['dir']}")
        print(f"            {r['reason']}")
    return 0


# ---------- audit ----------

AUDIT_TMPL = """# {skill} 安全审计报告

{header}## 一、来源

| 项 | 值 |
| --- | --- |
| 仓库 | `{repo}` |
| 分支 | `{branch}` |
| commit | `{commit}` |
| 审计时刻 | {now} |

## 二、四类关键词命中

| 类别 | 命中数 | 代表文件 | 是否误报 |
| --- | --- | --- | --- |
| 命令执行 | 待填 | 待填 | 待填 |
| 网络外送 | 待填 | 待填 | 待填 |
| 凭据/密钥 | 待填 | 待填 | 待填 |
| 破坏/提权/隐藏 | 待填 | 待填 | 待填 |

## 三、结论

**评级：{verdict}**（P0 高危停止 / P1 需确认 / P2 安全）

- 判断依据：（待填）
- 真实代码是否逐文件 Read：（是 / 否 / 无代码）

## 四、依赖状态表

| 项 | 状态 | 影响面 |
| --- | --- | --- |
| Python 包 | 待填 | — |
| 外部二进制 | 待填 | — |
| 浏览器内核 | 待填 | — |
| 端到端真实调用 | 待填 | — |

## 五、本地补丁与重施提示

- （无 / 逐条列出：改了哪、为什么、上游更新后须重施）
"""


def cmd_audit(a):
    skill_dir = find_skill_dir(a.skill)
    r = resolve_dir(a.workspace, a.dir, skill_dir)
    if not a.dry_run:
        os.makedirs(r["dir"], exist_ok=True)
    path = os.path.join(r["dir"], f"{a.skill}-{SUFFIX_AUDIT}-{today()}.md")
    header = header_block(a.skill, skill_dir or "(未定位)", a.commit, f"档 {r['tier']}（{r['reason']}）", os.path.abspath(a.workspace))

    if os.path.isfile(path):
        body = [f"## 复检 {datetime.datetime.now().strftime('%H:%M')}", ""]
        body += [f"- 复检结论：{a.verdict or '待填'}", f"- commit：`{a.commit or '未知'}`"]
        if a.note:
            body.append(f"- 备注：{a.note}")
        body.append("")
        if a.dry_run:
            print(f"[dry-run] 将追加到 {path}")
        else:
            append_text(path, "\n".join(body) + "\n")
    else:
        text = AUDIT_TMPL.format(
            skill=a.skill,
            header="\n".join(header) + "\n",
            repo=a.repo or "（待填）",
            branch=branch_of(a, skill_dir),
            commit=a.commit or "（待填）",
            now=now_min(),
            verdict=a.verdict or "待定",
        )
        if a.dry_run:
            print(f"[dry-run] 将创建 {path}")
        else:
            write_text(path, text)

    if skill_dir and not a.dry_run:
        d = load_origin(skill_dir)
        if d:
            d["auditReport"] = path
            d["artifactDir"] = r["dir"]
            save_origin(skill_dir, d)

    print(path)
    print(f"档位：{r['tier']}　依据：{r['reason']}", file=sys.stderr)
    return 0


# ---------- record ----------

def pick_record(d, skill):
    try:
        files = [f for f in os.listdir(d) if f.startswith(f"{skill}-{SUFFIX_RECORD}-") and f.endswith(".md")]
    except OSError:
        return None
    if not files:
        return None
    files.sort(key=lambda f: os.path.getmtime(os.path.join(d, f)), reverse=True)
    return os.path.join(d, files[0])


def cmd_record(a):
    skill_dir = find_skill_dir(a.skill)
    r = resolve_dir(a.workspace, a.dir, skill_dir)
    d = r["dir"]
    if not a.dry_run:
        os.makedirs(d, exist_ok=True)
    target = os.path.join(d, f"{a.skill}-{SUFFIX_RECORD}-{today()}.md")
    existing = pick_record(d, a.skill)
    renamed_from = ""

    if existing and os.path.abspath(existing) != os.path.abspath(target):
        renamed_from = existing
        if os.path.isfile(target):
            # 同日文件已存在 → 合并旧内容
            if a.dry_run:
                print(f"[dry-run] 将合并 {existing} → {target}")
            else:
                append_text(target, "\n\n" + read_text(existing).strip() + "\n")
                os.remove(existing)
        else:
            if a.dry_run:
                print(f"[dry-run] 将改名 {existing} → {target}")
            else:
                shutil.move(existing, target)

    new_file = not os.path.isfile(target)
    if new_file:
        header = header_block(a.skill, skill_dir or "(未定位)", a.commit, f"档 {r['tier']}（{r['reason']}）", os.path.abspath(a.workspace))
        head = [f"# {a.skill} 安装记录", ""] + header + ["## 事件", ""]
        if a.dry_run:
            print(f"[dry-run] 将创建 {target}")
        else:
            write_text(target, "\n".join(head) + "\n")

    entry = [f"### {now_min()} · {a.action}", ""]
    entry.append(f"- 结果：{a.result}")
    entry.append(f"- commit：`{a.commit or '未知'}`")
    entry.append(f"- 落位档位：{r['tier']}（{r['reason']}）")
    if renamed_from:
        entry.append(f"- 记录改名：`{os.path.basename(renamed_from)}` → `{os.path.basename(target)}`")
    if a.note:
        entry.append(f"- 备注：{a.note}")
    entry.append("")

    if a.dry_run:
        print("[dry-run] 将追加事件：")
        print("\n".join(entry))
    else:
        append_text(target, "\n".join(entry) + "\n")

    if skill_dir and not a.dry_run:
        d0 = load_origin(skill_dir)
        if d0:
            d0["recordPath"] = target
            d0["artifactDir"] = d
            save_origin(skill_dir, d0)

    print(target)
    print(f"档位：{r['tier']}　依据：{r['reason']}", file=sys.stderr)
    return 0


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser(description="技能安装产物写入：origin / audit / record")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("origin", help="写来源登记卡 .skill-origin.json")
    p1.add_argument("--skill", required=True)
    p1.add_argument("--repo", default="")
    p1.add_argument("--branch", default="main")
    p1.add_argument("--commit", default="")
    p1.add_argument("--method", default="zip", choices=["zip", "clone", "junction", "copy"])
    p1.add_argument("--verdict", default="")
    p1.add_argument("--workspace", default=os.getcwd())
    p1.add_argument("--dir", default=None)
    p1.add_argument("--dry-run", action="store_true")
    p1.add_argument("--json", action="store_true")

    p2 = sub.add_parser("audit", help="生成/追加安全审计报告")
    p2.add_argument("--skill", required=True)
    p2.add_argument("--repo", default="")
    p2.add_argument("--branch", default=None)
    p2.add_argument("--commit", default="")
    p2.add_argument("--verdict", default="")
    p2.add_argument("--note", default="")
    p2.add_argument("--workspace", default=os.getcwd())
    p2.add_argument("--dir", default=None)
    p2.add_argument("--dry-run", action="store_true")

    p3 = sub.add_parser("record", help="生成/追加安装记录")
    p3.add_argument("--skill", required=True)
    p3.add_argument("--action", required=True, choices=["install", "update", "uninstall", "rollback"])
    p3.add_argument("--commit", default="")
    p3.add_argument("--result", default="ok")
    p3.add_argument("--note", default="")
    p3.add_argument("--workspace", default=os.getcwd())
    p3.add_argument("--dir", default=None)
    p3.add_argument("--dry-run", action="store_true")

    a = ap.parse_args()
    return {"origin": cmd_origin, "audit": cmd_audit, "record": cmd_record}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main() or 0)
