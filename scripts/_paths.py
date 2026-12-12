#!/usr/bin/env python3
"""路径推导的单一来源。

技能会被装进不同 Agent 客户端的技能目录：WorkBuddy 的 `~/.workbuddy/skills`、
其他客户端的 `.agents/skills` 等。脚本**不需要知道宿主叫什么**——它永远知道自己在哪里。

技能根优先级（高 → 低）：
  1. `SKILLS_ROOT`                直接指定技能根目录
  2. `SKILL_HOME` / `WORKBUDDY_HOME`  数据根，其下 `skills/` 即技能根（旧变量名保留兼容）
  3. **自我定位**：本文件所在技能目录的父目录（归集型 `skills/<group>/<name>/` 再上溯一层）
  4. `~/.workbuddy/skills`        最后回落（仅为无任何线索时的兜底）

数据根（备份 / 台账 / 更新缓存）与技能根同源推导，保证两者不会指向不同客户端。
"""
import os

ROOT_SOURCE = ""

# 本技能所在目录：`<技能根>/<name>/scripts/_paths.py`
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _self_skills_root():
    """由本文件位置反推技能根。"""
    parent = os.path.dirname(SKILL_DIR)
    if os.path.basename(parent).lower() == "skills":
        return parent                       # skills/<name>/
    grand = os.path.dirname(parent)
    if os.path.basename(grand).lower() == "skills":
        return grand                        # 归集型：skills/<group>/<name>/
    return parent                           # 非标准布局：退回父目录


def _resolve():
    env_root = os.environ.get("SKILLS_ROOT", "").strip()
    if env_root:
        root = os.path.abspath(env_root)
        return root, os.path.dirname(root), "环境变量 SKILLS_ROOT"

    env_home = (os.environ.get("SKILL_HOME") or os.environ.get("WORKBUDDY_HOME") or "").strip()
    if env_home:
        home = os.path.abspath(env_home)
        return os.path.join(home, "skills"), home, "环境变量 SKILL_HOME / WORKBUDDY_HOME"

    located = _self_skills_root()
    if os.path.isdir(located):
        return located, os.path.dirname(located), "自我定位（本技能所在位置）"

    fallback = os.path.join(os.path.expanduser("~"), ".workbuddy")
    return os.path.join(fallback, "skills"), fallback, "回落默认 ~/.workbuddy"


SKILLS_ROOT, DATA_HOME, ROOT_SOURCE = _resolve()


if __name__ == "__main__":
    print(f"SKILL_DIR  = {SKILL_DIR}")
    print(f"SKILLS_ROOT= {SKILLS_ROOT}")
    print(f"DATA_HOME  = {DATA_HOME}")
    print(f"来源        = {ROOT_SOURCE}")
