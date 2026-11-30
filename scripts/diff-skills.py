#!/usr/bin/env python3
"""diff-skills.py — 比对本地已装技能与上游仓库的逐文件差异（供技能更新流程复用）。

用法:
    python diff-skills.py --local <本地归集目录> --repo <上游 skills 目录> [--skip node_modules,.git]

说明:
    - 本地目录可为 A 方案的归集文件夹（如 ~/.workbuddy/skills/baoyu-skills）。
    - 输出每个技能的 status / 版本号 / changed / repo_added / local_only 清单（JSON）。
    - status=SAME 表示无需更新；UPDATED 表示有差异。
    - local_only 列出的文件 = 仓库没有、仅本地存在 → 属自定义项，更新时必须保留。

Windows 提示: 用 venv 解释器
    $HOME/.workbuddy/binaries/python/envs/default/Scripts/python.exe
    （可由环境变量 WORKBUDDY_PYTHON 覆盖；run.sh 已按此推导）
"""

import argparse
import hashlib
import json
import os

DEFAULT_SKIP = {".git", ".github", "node_modules", "__pycache__", ".DS_Store"}


def scan(root, skip):
    out = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in skip]
        for fn in fns:
            fp = os.path.join(dp, fn)
            rel = os.path.relpath(fp, root).replace("\\", "/")
            try:
                with open(fp, "rb") as f:
                    out[rel] = hashlib.md5(f.read()).hexdigest()
            except Exception:
                out[rel] = "ERR"
    return out


def front_version(p):
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            for line in f.read(4000).splitlines():
                s = line.strip()
                if s.startswith("version"):
                    return s.split(":", 1)[1].strip().strip('"')
    except Exception:
        pass
    return "?"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--skip", default="")
    a = ap.parse_args()
    skip = DEFAULT_SKIP | {s.strip() for s in a.skip.split(",") if s.strip()}

    report = {}
    for name in sorted(os.listdir(a.local)):
        lp, rp = os.path.join(a.local, name), os.path.join(a.repo, name)
        if not os.path.isdir(lp):
            continue
        if not os.path.isdir(rp):
            report[name] = {"status": "REPO_MISSING"}
            continue
        x, y = scan(lp, skip), scan(rp, skip)
        changed = sorted(k for k in x if k in y and x[k] != y[k])
        added = sorted(k for k in y if k not in x)
        local_only = sorted(k for k in x if k not in y)
        report[name] = {
            "status": "UPDATED" if (changed or added or local_only) else "SAME",
            "local_ver": front_version(os.path.join(lp, "SKILL.md")),
            "repo_ver": front_version(os.path.join(rp, "SKILL.md")),
            "changed": changed,
            "repo_added": added,
            "local_only": local_only,
            "counts": "local=%d repo=%d changed=%d new=%d local_only=%d" % (
                len(x), len(y), len(changed), len(added), len(local_only)),
        }

    print(json.dumps(report, ensure_ascii=False, indent=1))
    todo = [k for k, v in report.items() if v.get("status") == "UPDATED"]
    print("\n待更新:", ", ".join(todo) if todo else "无", file=__import__("sys").stderr)


if __name__ == "__main__":
    main()
