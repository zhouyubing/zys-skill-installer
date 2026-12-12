#!/usr/bin/env python3
"""precheck-uninstall.py — 卸载前只读体检（A 档）。

只回答一个问题：**如果用技能面板直接卸载，会漏掉什么？**
三类盲区：① 删目录不会撤销的服务端授权；② 技能目录之外的配置与缓存；③ 卸载留痕。

严格只读：不删、不移、不改任何文件，也不执行任何外部命令。
"""
import argparse
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")


def load(filename, modname):
    spec = importlib.util.spec_from_file_location(modname, os.path.join(HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ops = load("artifact-ops.py", "artifact_ops")

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".idea", ".vscode",
             "tests", "test", "__tests__"}   # 测试目录里多为构造的假令牌，不参与判定
CODE_EXT = {".py", ".js", ".cjs", ".mjs", ".sh", ".ps1", ".ts"}
TEXT_EXT = CODE_EXT | {".md", ".json", ".yaml", ".yml", ".txt", ".toml"}

# 授权痕迹：只在代码文件里找，避免文档里的普通叙述污染结论
AUTH_PATTERNS = [
    (r"\blogout\b", "登出命令（可能撤销服务端授权）"),
    (r"\bget[-_]user[-_]?info\b|getUserInfo", "用户信息查询（常用于复核登录态是否失效）"),
    (r"access_token|refresh_token|\boauth2?\b", "令牌 / OAuth 痕迹"),
    (r"--token\b|Bearer\s+[A-Za-z0-9]", "令牌传递参数"),
]

# 代码里指向家目录之外的固定路径（只提取第一段，用于定位配置目录）
HOME_PATTERNS = [
    r'Path\.home\(\)\s*/\s*["\']([^"\']+)["\']',
    r'expanduser\(\s*["\']~/?([^"\']+)["\']',
    r'os\.path\.join\(\s*HOME\s*,\s*["\']([^"\']+)["\']',
    r'os\.path\.expanduser\(\s*["\']~/?([^"\']+)["\']',
]

MAX_PER_PATTERN = 3
MAX_FILES = 3000          # 超大技能集合的上限，避免体检变成全盘扫描
MAX_BYTES = 512 * 1024    # 单文件超过则不读（多为数据/资产）
SELF_NAME = os.path.basename(os.path.abspath(__file__))

# 通用家目录根：属平台或系统级，不作为"本技能的目录外数据"上报
GENERIC_ROOTS = {".workbuddy", "AppData", "Application Data", ".config", ".cache",
                 ".local", ".npm", ".ssh", ".git", "Documents", "Desktop", "Downloads"}


def scan_code(skill_dir):
    """返回 (授权命中, 家目录路径痕迹)。"""
    auth_hits, home_segs = [], set()
    seen_auth = {}
    scanned = 0
    for dp, dns, fns in os.walk(skill_dir):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for fn in fns:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in TEXT_EXT or fn == SELF_NAME:
                continue
            if fn.startswith(("test_", "conftest")) or fn.endswith((".test.js", ".spec.js", ".test.ts")):
                continue
            fp = os.path.join(dp, fn)
            try:
                if os.path.getsize(fp) > MAX_BYTES:
                    continue
            except OSError:
                continue
            scanned += 1
            if scanned > MAX_FILES:
                return auth_hits, home_segs
            rel = os.path.relpath(fp, skill_dir).replace("\\", "/")
            try:
                with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.read().splitlines()
            except OSError:
                continue
            for i, line in enumerate(lines, 1):
                probe = line[:400]
                for pat in HOME_PATTERNS:
                    for m in re.findall(pat, probe):
                        seg = m.strip().strip("/\\")
                        if seg and not seg.startswith(("$", "<", "{")):
                            first = seg.split("/")[0].split("\\")[0]
                            if first not in GENERIC_ROOTS:
                                home_segs.add(seg)
                if ext in CODE_EXT:
                    for pat, label in AUTH_PATTERNS:
                        if re.search(pat, probe, re.I):
                            n = seen_auth.get(label, 0)
                            if n < MAX_PER_PATTERN:
                                auth_hits.append((rel, i, label, probe.strip()[:90]))
                                seen_auth[label] = n + 1
                            break
    return auth_hits, home_segs


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0


def main():
    ap = argparse.ArgumentParser(description="卸载前只读体检：面板卸载会漏掉什么")
    ap.add_argument("--skill", required=True, help="技能名或绝对路径")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    sd = ops.find_skill_dir(a.skill) or (a.skill if os.path.isdir(a.skill) else None)
    if not sd or not os.path.isdir(sd):
        print(f"[ERR] 未找到技能目录：{a.skill}", file=sys.stderr)
        return 2

    name = os.path.basename(sd.rstrip("\\/"))
    origin = ops.load_origin(sd) or {}
    count, size = ops.dir_stats(sd)
    version = ""
    try:
        head = open(os.path.join(sd, "SKILL.md"), encoding="utf-8", errors="ignore").read(3000)
        m = re.search(r"^version:\s*(\S+)", head, re.M)
        version = m.group(1) if m else ""
    except OSError:
        pass

    platform = [p for p in ("_skillhub_meta.json", "_knot_meta.json")
                if os.path.isfile(os.path.join(sd, p))]
    auth_hits, home_segs = scan_code(sd)

    # 家目录下实际存在、且与技能或代码痕迹相关的目录；区分「专属」与「依赖」
    key = name.replace("zys-", "").lower()
    group = os.path.basename(os.path.dirname(sd.rstrip("\\/")))
    gkey = group.lower().replace("-skills", "") if group and group != "skills" else ""
    candidates = []
    for seg in sorted(home_segs):
        p = os.path.join(HOME, seg.replace("/", os.sep).replace("\\", os.sep))
        if not os.path.isdir(p):
            continue
        low = seg.lower()
        own = key in low or (gkey and gkey in low)
        candidates.append((p, "专属" if own else "依赖"))
    for guess in (f".{name}", f".{name.replace('zys-', '')}"):
        p = os.path.join(HOME, guess)
        if os.path.isdir(p) and not any(c[0] == p for c in candidates):
            candidates.append((p, "专属"))

    data = {
        "skill": name,
        "path": sd,
        "version": version,
        "fileCount": count,
        "bytes": size,
        "origin": {k: origin.get(k) for k in ("repo", "branch", "commit", "installedAt") if origin.get(k)},
        "platformInstalled": bool(platform),
        "authHits": [{"file": f, "line": l, "kind": k, "snippet": s} for f, l, k, s in auth_hits],
        "outsideDirs": [{"path": p, "why": w} for p, w in candidates],
        "homeRefs": sorted(home_segs),
    }

    if a.json:
        import json as _json
        print(_json.dumps(data, ensure_ascii=False, indent=1))
        return 0

    print(f"== 卸载前体检（只读）：{name} ==\n")
    print("① 身份")
    print(f"   {('v' + version) if version else '版本未知'} ｜ {count} 文件 ｜ {human(size)}")
    print(f"   {sd}")
    if origin.get("repo"):
        print(f"   来源：{origin.get('repo')} @ {(origin.get('commit') or '')[:7]}"
              f"（安装于 {origin.get('installedAt', '未知')}）")
    else:
        print("   来源：无来源登记卡（自建或未登记）")
    print(f"   平台安装：{'是（' + ', '.join(platform) + '）' if platform else '否'}")

    print("\n② 删目录不会撤销的服务端授权")
    if auth_hits:
        for f, l, k, s in auth_hits:
            print(f"   {f}:{l}  {k}")
            print(f"      {s}")
        print("   → 处置：先跑技能自带 uninstall.sh 或对应 CLI 的 logout，"
              "再用 get-user-info 复核应返回未登录")
    else:
        print("   未在代码中发现授权相关调用（纯本地技能，此项可略）")

    print("\n③ 技能目录之外的数据（面板不会清理）")
    own = [c for c in candidates if c[1] == "专属"]
    dep = [c for c in candidates if c[1] == "依赖"]
    if own:
        for p, _ in own:
            try:
                sz = sum(os.path.getsize(os.path.join(dp, fn))
                         for dp, _, fns in os.walk(p) for fn in fns)
                print(f"   [专属] {p}（{human(sz)}）→ 卸载后可一并清理")
            except OSError:
                print(f"   [专属] {p} → 卸载后可一并清理")
    if dep:
        for p, _ in dep:
            try:
                sz = sum(os.path.getsize(os.path.join(dp, fn))
                         for dp, _, fns in os.walk(p) for fn in fns)
                print(f"   [依赖] {p}（{human(sz)}）→ 该技能所依赖的外部工具目录，"
                      f"卸载不该清它（此处仅提示依赖关系）")
            except OSError:
                print(f"   [依赖] {p} → 仅提示依赖关系，勿清")
    if not candidates:
        print("   未发现（家目录下无同名或代码引用的目录）")
    elif not own:
        print("   结论：无本技能专属目录，删技能目录即可（上面仅列出被依赖的外部工具）")
    if home_segs:
        print(f"   代码中引用过的家目录路径：{', '.join('~/' + s for s in data['homeRefs'][:8])}")

    print("\n④ 面板卸载会漏掉什么")
    miss = []
    if auth_hits:
        miss.append("服务端授权（删文件不等于登出）")
    if own:
        miss.append(f"{len(own)} 处本技能专属的目录外配置/缓存")
    miss.append("卸载留痕（何时卸的、卸的哪个版本）")
    for m in miss:
        print(f"   - {m}")

    print("\n⑤ 建议步骤（可复制）")
    step = 1
    if auth_hits:
        print(f"   {step}) 撤销授权：在技能目录执行其自带 uninstall.sh，或按 ② 中的命令 logout 并复核")
        step += 1
    print(f"   {step}) 卸载：技能面板「卸载」；如需可回退，改为把目录移入 "
          f"_recycle/<{name}>_<时间戳>/")
    step += 1
    print(f"   {step}) 留痕：bash run.sh record --skill {name} --action uninstall")
    step += 1
    if own:
        print(f"   {step}) 复核残留：{', '.join(c[0] for c in own)}")
    else:
        print(f"   {step}) 复核残留：ls ~/.workbuddy/skills/ | grep {name}")

    print("\n本体检为只读，未做任何改动。")
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
