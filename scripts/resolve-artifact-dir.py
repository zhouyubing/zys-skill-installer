#!/usr/bin/env python3
"""resolve-artifact-dir.py — 判定「安全审计报告 / 安装记录」应落哪个目录。

六档判定（先命中先落位）：
  1 用户显式指定（--dir）
  2 技能配置 ~/.workbuddy/skills/zys-skill-installer/config.json 的 auditDir
  3 工作空间自述文件声明（CODEBUDDY.md > .codebuddy/CODEBUDDY.md > AGENTS.md > README.md，互斥）
  4 跟随既有惯例（cwd 下已存在同类文件，>=1 个即采用）
  5 通用语义目录（docs/reports/audits/security/文档/报告/审计/归档…）
  6 默认：安装器自身 _audits/

归集细分（v1.4.0 新增，正交后处理）：
  六档定出「基准目录」后，若目标技能位于归集目录下（即父目录不是 skills/ 根），
  则在基准目录下再追加一层 <GroupName>/。例：
    skills/huashu-skills/huashu-design → 01-安装配置/huashu-skills/
    skills/zys-skill-installer        → 01-安装配置/        （单一技能，不细分）
  **档 1、档 2 不细分**——用户显式指定（--dir）或已配 auditDir 时以显式意图为准。

负向排除：自动生成的临时空间（~/WorkBuddy/<时间戳>）、%TEMP%/AppData、空目录 → 直接档 6。

用法:
  python resolve-artifact-dir.py --workspace "<cwd>" [--dir <显式目录>] [--skill <技能名或路径>] [--json]
  python resolve-artifact-dir.py --self-test      # 打印本机各空间的判定结果

输出（--json 时）: {"dir": "...", "tier": 3, "reason": "...", "grouped": true, "group": "huashu-skills"}
"""
import argparse
import json
import os
import re
import sys
import datetime

# 数据根：WORKBUDDY_HOME 优先，默认 ~/.workbuddy（与 run.sh 同一口径）
# 路径：技能根 / 数据根统一从 _paths 取（自我定位优先，不绑死任何客户端目录）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths  # noqa: E402
SKILLS_ROOT, DATA_HOME = _paths.SKILLS_ROOT, _paths.DATA_HOME
INSTALLER_DIR = _paths.SKILL_DIR          # 本技能自身所在目录（比按名拼接更可靠）
DEFAULT_DIR = os.path.join(INSTALLER_DIR, "_audits")
CONFIG_PATH = os.path.join(INSTALLER_DIR, "config.json")

GUIDANCE_FILES = ["CODEBUDDY.md", os.path.join(".codebuddy", "CODEBUDDY.md"), "AGENTS.md", "README.md"]
SEMANTIC_DIRS = ["docs", "reports", "audits", "audit", "security", "文档", "报告", "审计", "归档"]

KW_STRONG = ("安全审计", "审计报告", "安装报告", "audit report")
KW_MED = ("报告", "report")
KW_WEAK = ("归档", "落盘", "产物", "artifact", "docs")

# 产物类型亲和度：审计报告 / 安装记录应落到「报告 / 记录 / 审计」语义的目录，
# 而不是源材料库或案例库（A+B 组合中的 B）。
KW_AFFINITY = ("审计", "报告", "记录", "日志", "audit", "report", "record", "install", "log")
# 只读语境（A）：同一分句声明「只读 / 不改动 / 源文件」→ 硬排除，绝不写入
KW_READONLY = ("只读", "不改动", "禁止写入", "勿写", "源文件")
# 源材料语义（B 中的降权项，不排除——目录名可能就叫 case-reports）
KW_MATERIAL = ("案例", "素材", "资产", "case", "asset", "source")


def is_readonly_ctx(ctx):
    """候选所在分句是否声明为只读 / 源材料存放处。"""
    low = ctx.lower()
    return any(k in ctx or k in low for k in KW_READONLY)


def dir_affinity(ctx, cand_path):
    """同分决胜：按候选所在分句语义 + 目录名给加减分。

    ctx 为候选所属的「分句」（叙述行）或「整行」（表格行）。
    命中亲和词 +2；命中源材料语义 -3（负分足以压过亲和）。
    """
    hay = (ctx + " " + os.path.basename(cand_path)).lower()
    s = 0
    if any(k in hay for k in KW_AFFINITY):
        s += 2
    if any(k in hay for k in KW_MATERIAL):
        s -= 3
    return s

PRECEDENT_PAT = re.compile(r"(安全审计|技能审计|审计报告|安装记录|install-record|skill-audit)", re.I)
CLEANABLE = ("临时", "temp", "tmp", "cache", "缓存")
ADHOC_PAT = re.compile(r"[\\/]WorkBuddy[\\/]\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}[\\/]?$", re.I)


def norm(p):
    return os.path.normpath(os.path.abspath(os.path.expanduser(p)))


def keyword_kind(text):
    """返回 (权重, 类别)。类别决定是否可单独作为判据。

    strong   安全审计/审计报告/安装报告 —— 语义明确，可直接采用
    report   报告/report              —— 需同时具备落盘语义（挡「行业报告库」）
    place    落盘/产物/输出/artifact   —— 可直接采用（本身就是归档语义）
    archive  归档/docs                —— 单独出现不采用（多为「退役归档」「文档库」，非报告归档处）
    """
    low = text.lower()
    if any(k in text or k in low for k in KW_STRONG):
        return 3, "strong"
    if any(k in text or k in low for k in KW_MED):
        return 2, "report"
    if any(k in text for k in ("落盘", "归入", "存放", "放在", "统一放", "统一走")):
        return 2, "place"
    if "产物" in text and ("→" in text or "->" in text):
        return 2, "place"
    if any(k in text or k in low for k in KW_WEAK):
        return 1, "archive"
    return 0, "none"


def keyword_score(text):
    return keyword_kind(text)[0]


def has_placement_semantics(text):
    """是否具备「归档/落盘」语义。用于挡掉「行业报告库」这类同词异义的误判。"""
    return any(k in text for k in ("落盘", "归档", "存放", "放在", "归入", "输出", "产物", "统一走", "→", "->"))


def valid_candidate(raw, cwd):
    """反引号内容 -> 可用目录（或 None）。"""
    p = raw.strip().strip("\"'").rstrip("/\\")
    if not p or len(p) > 200:
        return None
    if p.startswith(("http://", "https://", "~", "/", "\\", "$", "<")):
        return None
    if any(x in p for x in ("...", "<", ">", "*", "?", "|")):
        return None
    if re.search(r"\.[A-Za-z0-9]{1,5}$", os.path.basename(p)):   # 看起来是文件而非目录
        return None
    base = os.path.basename(p).lower()
    if any(k in base for k in ("临时", "temp", "tmp", "cache", "缓存")):
        return None      # 会被清理的目录不能放长期留痕
    full = norm(os.path.join(cwd, p))
    if not norm(full).startswith(norm(cwd)):
        return None
    return full


def parse_guidance(path, cwd):
    """在自述文件中找「报告落盘目录」声明，返回 (dir, reason) 或 None。"""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.read().splitlines()
    except OSError:
        return None

    best = None   # (score, dir, reason)
    for i, line in enumerate(lines, 1):
        if "`" not in line:
            continue
        score, kind = keyword_kind(line)
        if kind in ("none", "archive"):
            continue
        stripped = line.strip()
        is_table = stripped.startswith("|")
        # 表格行多为「目录清单」，只认强关键词；弱关键词只在叙述式落盘规则里采信
        if is_table and kind != "strong":
            continue
        # 「报告」类弱关键词必须同时具备落盘语义，避免把「行业报告库」认成归档处
        if kind == "report" and not has_placement_semantics(line):
            continue

        candidates = []      # [(候选原文, 所属上下文)]；上下文用于同分决胜
        stripped = line.strip()
        if stripped.startswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if cells:
                for m in re.findall(r"`([^`]+)`", cells[0]):
                    candidates.append((m, line))
        if not candidates:
            for seg in re.split(r"[；;。]", line):
                if keyword_score(seg) == 0:
                    continue
                for m in re.findall(r"`([^`]+)`", seg):
                    candidates.append((m, seg))
        if not candidates:
            continue

        for raw, ctx in candidates:
            d = valid_candidate(raw, cwd)
            if not d:
                continue
            if is_readonly_ctx(ctx):
                continue        # A：同分句声明为只读 / 源材料 → 不写入该目录
            # 基准分放大 10 倍，让亲和度在小范围内决胜而不改变档位语义
            s = score * 10 + dir_affinity(ctx, d)
            if not os.path.isdir(d):
                s -= 5          # 目录还不存在，降权但不否决
            if best is None or s > best[0]:
                best = (s, d, f"{os.path.basename(path)} 第 {i} 行声明")

    if best:
        return best[1], best[2]
    return None


def find_guidance(cwd):
    """按客户端同构的互斥优先级，返回第一个存在自述文件。"""
    for rel in GUIDANCE_FILES:
        p = os.path.join(cwd, rel)
        if os.path.isfile(p):
            return p
    return None


def find_precedent(cwd):
    """cwd 下（深度<=2）已存在的同类报告文件 -> 其所在目录。"""
    newest = None
    for root, dirs, files in os.walk(cwd):
        depth = os.path.relpath(root, cwd).count(os.sep) + (0 if root == cwd else 1)
        if depth > 2:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__", ".workbuddy")]
        low = root.lower()
        if any(k in root or k in low for k in CLEANABLE):
            dirs[:] = []
            continue
        for fn in files:
            if not fn.lower().endswith(".md"):
                continue
            if not PRECEDENT_PAT.search(fn):
                continue
            fp = os.path.join(root, fn)
            try:
                mt = os.path.getmtime(fp)
            except OSError:
                continue
            if newest is None or mt > newest[0]:
                newest = (mt, root, fn)
    return (newest[1], newest[2]) if newest else None


def find_semantic(cwd):
    for name in SEMANTIC_DIRS:
        p = os.path.join(cwd, name)
        if os.path.isdir(p):
            return p
    return None


def is_ad_hoc(cwd):
    if ADHOC_PAT.search(norm(cwd)):
        return "客户端自动生成的临时空间（WorkBuddy/<时间戳>）"
    low = norm(cwd).lower()
    if "\\appdata\\local\\temp" in low or "\\appdata\\roaming\\temp" in low or low.startswith(norm(os.environ.get("TEMP", "\\__none__")).lower()):
        return "位于 %TEMP% / AppData 下"
    try:
        entries = [e for e in os.listdir(cwd) if e not in (".", "..")]
    except OSError:
        return "目录不可读"
    if not entries:
        return "空目录（不会被再次打开）"
    return None


def load_config_dir():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        v = cfg.get("auditDir")
        if isinstance(v, str) and v.strip():
            return norm(v.strip())
    except (OSError, ValueError):
        pass
    return None


def read_frontmatter_name(skill_md):
    """从 SKILL.md 前 20 行取 frontmatter 的 name。"""
    try:
        with open(skill_md, "r", encoding="utf-8", errors="ignore") as f:
            for _ in range(20):
                line = f.readline()
                if not line:
                    break
                if line.lstrip().startswith("name:"):
                    return line.split(":", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    return None


def find_skill_root(skill):
    """定位技能目录（深度 <=3）：先看根级同名目录，再递归按目录名 / frontmatter name 匹配。"""
    if not skill:
        return None
    if not os.path.isdir(SKILLS_ROOT):
        return None
    if os.path.sep in skill or "/" in skill or "\\" in skill:
        p = norm(skill)
        return p if os.path.isfile(os.path.join(p, "SKILL.md")) else None
    cand = os.path.join(SKILLS_ROOT, skill)
    if os.path.isfile(os.path.join(cand, "SKILL.md")):
        return cand

    by_name = None
    for cur, dirs, files in os.walk(SKILLS_ROOT):
        depth = os.path.relpath(cur, SKILLS_ROOT).count(os.sep) + (0 if cur == SKILLS_ROOT else 1)
        if depth > 3:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__", "_audits", "_recycle", ".workbuddy")]
        if "SKILL.md" not in files:
            continue
        if os.path.basename(cur) == skill:
            return cur
        if by_name is None and read_frontmatter_name(os.path.join(cur, "SKILL.md")) == skill:
            by_name = cur
    return by_name


def group_of(skill_path):
    """归集型 → 组名（技能目录的父目录名）；单一技能（父目录即 skills 根）→ None。"""
    if not skill_path:
        return None
    s = norm(skill_path)
    parent = os.path.dirname(s)
    if norm(parent) == norm(SKILLS_ROOT) or not norm(s).startswith(norm(SKILLS_ROOT)):
        return None
    return os.path.basename(parent)


def apply_group(base, tier, reason, skill):
    """在基准目录上叠加归集细分。档 1/2 由调用方跳过，不走这里。"""
    sp = find_skill_root(skill)
    grp = group_of(sp)
    out = {"dir": base, "tier": tier, "reason": reason, "grouped": False}
    if sp:
        out["skillPath"] = sp
    if grp:
        out["dir"] = os.path.join(base, grp)
        out["group"] = grp
        out["grouped"] = True
        out["reason"] = f"{reason} ＋ 归集组 {grp}/"
    return out


def resolve(cwd, override=None, skill=None):
    cwd = norm(cwd)

    if override:
        return {"dir": norm(override), "tier": 1, "reason": "用户显式指定（--dir）", "grouped": False}

    cfg = load_config_dir()
    if cfg:
        return {"dir": cfg, "tier": 2, "reason": f"config.json auditDir（{CONFIG_PATH}）", "grouped": False}

    bad = is_ad_hoc(cwd)
    if bad:
        return apply_group(DEFAULT_DIR, 6, f"负向排除：{bad}", skill)

    g = find_guidance(cwd)
    if g:
        hit = parse_guidance(g, cwd)
        if hit:
            return apply_group(hit[0], 3, f"{os.path.basename(g)} → {hit[1]}", skill)

    prec = find_precedent(cwd)
    if prec:
        return apply_group(prec[0], 4, f"跟随既有文件 {prec[1]}", skill)

    sem = find_semantic(cwd)
    if sem:
        return apply_group(sem, 5, f"语义目录 {os.path.basename(sem)}/", skill)

    return apply_group(DEFAULT_DIR, 6, "无自述文件 / 无既有惯例 / 无语义目录 → 默认", skill)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", default=os.getcwd())
    ap.add_argument("--dir", default=None)
    ap.add_argument("--skill", default=None, help="技能名或绝对路径；归集型技能据此追加组名子目录")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", nargs="*", metavar="PATH",
                    help="对给定工作空间逐个预演落位判定（须至少传一个路径，不写死任何本机目录）")
    a = ap.parse_args()

    if a.self_test is not None:
        targets = list(a.self_test)
        if not targets:
            print("[ERR] --self-test 需要至少一个工作空间路径，例如："
                  "--self-test /path/to/workspace", file=sys.stderr)
            return 2
        for t in targets:
            if not os.path.isdir(t):
                print(f"跳过（不存在）{t}")
                continue
            r = resolve(t, skill=a.skill)
            print(f"[档 {r['tier']}] {t}\n         → {r['dir']}\n         依据：{r['reason']}")
        return 0

    r = resolve(a.workspace, a.dir, a.skill)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print(r["dir"])
        print(f"档位：{r['tier']}　依据：{r['reason']}", file=sys.stderr)


if __name__ == "__main__":
    main()
