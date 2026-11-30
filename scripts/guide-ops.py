#!/usr/bin/env python3
"""guide-ops.py — 目标技能的「本机使用指南」：生成骨架 / 刷锚点 / 更新影响摘要。

  scaffold  生成 <skill>-使用指南-<YYYYMMDD>.md 骨架（已存在则跳过）
  refresh   只刷锚点（commit / 最后刷新），正文不动
  impact    按变更类型追加「⚠️ 最近更新影响」区块
  path      打印指南当前路径

落位沿用 1–6 档判定（resolve-artifact-dir.py）；日期语义=首次生成日，之后不改名。
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
SUFFIX = "使用指南"


def load_mod(filename, modname):
    spec = importlib.util.spec_from_file_location(modname, os.path.join(HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ops = load_mod("artifact-ops.py", "artifact_ops")


def today():
    return datetime.datetime.now().strftime("%Y%m%d")


def stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def find_guide(skill, skill_dir=None, adir=None):
    """优先读登记卡 guidePath，其次在落位目录里找 <skill>-使用指南-*.md（取 mtime 最新）。"""
    if skill_dir:
        d = ops.load_origin(skill_dir)
        p = d.get("guidePath", "")
        if p and os.path.isfile(p):
            return p
    cands = []
    if adir:
        cands.append(adir)
    if skill_dir:
        cands.append(skill_dir)
    for base in cands:
        if not os.path.isdir(base):
            continue
        files = [f for f in os.listdir(base) if f.startswith(f"{skill}-{SUFFIX}-") and f.endswith(".md")]
        if files:
            files.sort(key=lambda f: os.path.getmtime(os.path.join(base, f)), reverse=True)
            return os.path.join(base, files[0])
    return ""


TMPL = """# {skill} 本机使用指南

> 目标技能：{skill} ｜ 路径：`{path}` ｜ commit：`{commit}`
> 安装日：{installed} ｜ 指南生成：{now} ｜ 最后刷新：{now}
> 落位依据：档 {tier}（{reason}） ｜ 发起空间：`{workspace}`
> 最近更新：—
> 依据图例：[实测] 本机实跑/实测 · [上游文档] 源自 SKILL.md/README · [推断] 未验证 · 待补充，原因：___

## 1. 一句话定位与适用边界

- 做什么：（一句话）[上游文档]
- 该用：（场景判断句）
- 不该用：（反例，避免误触发）
- 上游审计结论：{verdict}

## 2. 快速开始（≤3 步）

1. 待补充，原因：需读上游 SKILL.md 的「快速开始」章节并本机实跑一次
2. …
3. …

> 在本客户端可直接说：「…」（触发语句必须来自实测或 description 原文）

## 3. 本机配置现状

| 项 | 状态 | 依据 | 缺口的实际影响 |
| --- | --- | --- | --- |
| Python 依赖 | 待补充 | — | — |
| 外部二进制 | 待补充 | — | — |
| API Key / 环境变量 | 待补充 | — | — |

## 4. 推荐用法（3–5 条）

| 你想做什么 | 这么说 / 这么输入 | 备注 |
| --- | --- | --- |
| 待补充 | — | — |

## 5. 常见坑

| 现象 | 原因 | 规避 |
| --- | --- | --- |
| 待补充 | — | — |

## 6. 已知限制

- 待补充，原因：需对照上游文档与本机实测确认

## 7. 版本锚点

| 项 | 值 |
| --- | --- |
| 仓库 | `{repo}`（分支 `{branch}`） |
| commit | `{commit}`（来源：登记卡） |
| 安装 / 更新 | {installed} |
| 指南生成 | {now} |
| 上游文档 | `SKILL.md`、`README.md` |
"""


def cmd_scaffold(a):
    sd = ops.find_skill_dir(a.skill)
    if not sd:
        print(f"[ERR] 技能目录不存在：{a.skill}", file=sys.stderr)
        return 2
    origin = ops.load_origin(sd)
    r = ops.resolve_dir(a.workspace, a.dir, sd)
    adir = r["dir"]
    existing = find_guide(a.skill, sd, adir)
    if existing:
        print(existing)
        print("已存在，跳过生成（用 `guide refresh` 刷锚点，或手动编辑）", file=sys.stderr)
        return 0

    os.makedirs(adir, exist_ok=True)
    path = os.path.join(adir, f"{a.skill}-{SUFFIX}-{today()}.md")
    text = TMPL.format(
        skill=a.skill,
        path=sd,
        commit=(a.commit or origin.get("commit") or "待登记"),
        installed=origin.get("installedAt") or "待登记",
        now=stamp(),
        tier=r["tier"],
        reason=r["reason"],
        workspace=os.path.abspath(a.workspace),
        verdict=(a.verdict or origin.get("auditVerdict") or "待定"),
        repo=(a.repo or origin.get("repo") or "（自建 / 无外来来源）"),
        branch=(a.branch or origin.get("branch") or "—"),
    )
    if a.dry_run:
        print(f"[dry-run] 将创建 {path}")
        return 0
    ops.write_text(path, text)
    if origin:
        origin["guidePath"] = path
        ops.save_origin(sd, origin)
    print(path)
    print(f"档位：{r['tier']}　依据：{r['reason']}", file=sys.stderr)
    return 0


def _replace_line(text, prefix, newline):
    pat = re.compile(rf"^{re.escape(prefix)}.*$", re.M)
    if pat.search(text):
        return pat.sub(newline, text, count=1)
    return text


def cmd_refresh(a):
    sd = ops.find_skill_dir(a.skill)
    r = ops.resolve_dir(a.workspace, a.dir, sd)
    p = find_guide(a.skill, sd, r["dir"])
    if not p:
        print(f"[ERR] 未找到使用指南（先 `guide scaffold --skill {a.skill}`）", file=sys.stderr)
        return 2
    text = ops.read_text(p)
    origin = ops.load_origin(sd) if sd else {}
    commit = origin.get("commit") or ""
    if commit:
        text = re.sub(r"(> 目标技能：.*?commit：)`[^`]*`", lambda m: m.group(1) + f"`{commit[:12]}`", text, count=1)
    # 只改「最后刷新」与锚点表里的指南生成
    text = re.sub(r"最后刷新：[0-9\-: ]+", f"最后刷新：{stamp()}", text, count=1)
    text = _replace_line(text, "| 指南生成 |", f"| 指南生成 | {stamp()} |")
    if a.dry_run:
        print(f"[dry-run] 将刷新 {p}")
        return 0
    ops.write_text(p, text)
    print(p)
    return 0


def _line_of(text, prefix):
    for ln in text.splitlines():
        if ln.startswith(prefix):
            return ln
    return ""


def cmd_impact(a):
    sd = ops.find_skill_dir(a.skill)
    r = ops.resolve_dir(a.workspace, a.dir, sd)
    p = find_guide(a.skill, sd, r["dir"])
    if not p:
        print(f"[SKIP] 无使用指南，跳过影响摘要：{a.skill}", file=sys.stderr)
        return 0

    files = [x.strip() for x in (a.files or "").split(",") if x.strip()]
    contract = [f for f in files if f == "SKILL.md" or f.startswith("scripts/") or f.startswith("scripts\\")]
    text = ops.read_text(p)
    text = re.sub(r"最后刷新：[0-9\-: ]+", f"最后刷新：{stamp()}", text, count=1)
    text = _replace_line(text, "| 指南生成 |", f"| 指南生成 | {stamp()} |")

    if not contract:
        text = _replace_line(
            text, "> 最近更新：",
            f"> 最近更新：{datetime.datetime.now().strftime('%Y-%m-%d')} 共 {len(files)} 个文件（资源/文档），用法不变",
        )
    else:
        head = "、".join(contract[:6]) + ("…" if len(contract) > 6 else "")
        block = (
            f"## ⚠️ 最近更新影响（{a.old[:7] or '—'} → {a.new[:7] or '—'}，{datetime.datetime.now().strftime('%Y-%m-%d')}）\n\n"
            f"- 变更文件：{head}（共 {len(files)} 个）\n"
            f"- 用法变化：待补充，原因：需对照 diff 填写（≤5 条）\n"
            f"- 依赖变化：待补充，原因：需核对此 commit 的依赖清单\n\n"
        )
        # 替换旧的影响区块，或插入到 "## 1." 之前
        pat = re.compile(r"## ⚠️ 最近更新影响.*?(?=\n## )", re.S)
        if pat.search(text):
            text = pat.sub(block, text, count=1)
        else:
            idx = text.find("## 1.")
            if idx > 0:
                text = text[:idx] + block + text[idx:]
            else:
                text += "\n" + block
        text = _replace_line(
            text, "> 最近更新：",
            f"> 最近更新：{datetime.datetime.now().strftime('%Y-%m-%d')} 契约变更（{head}），见下方「最近更新影响」",
        )

    if a.dry_run:
        print(f"[dry-run] 将更新影响摘要 {p}")
        return 0
    ops.write_text(p, text)
    print(p)
    return 0


def cmd_path(a):
    sd = ops.find_skill_dir(a.skill)
    r = ops.resolve_dir(a.workspace, a.dir, sd)
    p = find_guide(a.skill, sd, r["dir"])
    if not p:
        print("[NONE] 无使用指南", file=sys.stderr)
        return 1
    print(p)
    return 0


def main():
    ap = argparse.ArgumentParser(description="目标技能使用指南：scaffold / refresh / impact / path")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, need_skill=True):
        if need_skill:
            p.add_argument("--skill", required=True)
        p.add_argument("--workspace", default=os.getcwd())
        p.add_argument("--dir", default=None)
        p.add_argument("--dry-run", action="store_true")

    s = sub.add_parser("scaffold")
    common(s)
    s.add_argument("--repo", default="")
    s.add_argument("--branch", default="")
    s.add_argument("--commit", default="")
    s.add_argument("--verdict", default="")

    r = sub.add_parser("refresh")
    common(r)

    i = sub.add_parser("impact")
    common(i)
    i.add_argument("--old", default="")
    i.add_argument("--new", default="")
    i.add_argument("--files", default="")

    pth = sub.add_parser("path")
    common(pth)

    a = ap.parse_args()
    return {"scaffold": cmd_scaffold, "refresh": cmd_refresh, "impact": cmd_impact, "path": cmd_path}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main() or 0)
