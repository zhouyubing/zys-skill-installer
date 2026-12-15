#!/usr/bin/env bash
# 技能安装助手 · 入口脚本（本机适配新增，不属于上游内容）
# 作用：消除「每次手写解释器绝对路径」；集中自检；子命令透传。
# 路径推导与 Python 侧同源（scripts/_paths.py）：**自我定位优先，不绑死任何客户端目录**。

# 严格模式：未定义变量与管道失败即报错。
# 刻意不启用 -e —— doctor 需逐项容错跑完七项，遇错即退会让"体检"失去意义。
set -uo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"

# 自我定位：技能目录的父目录（归集型 skills/<group>/<name> 再上溯一层）
_SELF_ROOT="$(dirname "$SKILL_DIR")"
if [ "$(basename "$_SELF_ROOT")" != "skills" ]; then
  _GP="$(dirname "$_SELF_ROOT")"
  [ "$(basename "$_GP")" = "skills" ] && _SELF_ROOT="$_GP"
fi
unset _GP

# 技能根优先级：SKILLS_ROOT > SKILL_HOME/WORKBUDDY_HOME > 自我定位 > ~/.workbuddy
if [ -n "${SKILLS_ROOT:-}" ]; then
  SKILLS_ROOT="${SKILLS_ROOT%/}"
  WB_HOME="$(dirname "$SKILLS_ROOT")"
  ROOT_SOURCE="环境变量 SKILLS_ROOT"
elif [ -n "${SKILL_HOME:-}" ] || [ -n "${WORKBUDDY_HOME:-}" ]; then
  WB_HOME="${SKILL_HOME:-${WORKBUDDY_HOME}}"
  WB_HOME="${WB_HOME%/}"
  SKILLS_ROOT="$WB_HOME/skills"
  ROOT_SOURCE="环境变量 SKILL_HOME / WORKBUDDY_HOME"
else
  SKILLS_ROOT="$_SELF_ROOT"
  WB_HOME="$(dirname "$SKILLS_ROOT")"
  ROOT_SOURCE="自我定位（本技能所在位置）"
fi

VENV_PY="${WORKBUDDY_PYTHON:-$WB_HOME/binaries/python/envs/default/Scripts/python.exe}"
if [ ! -x "$VENV_PY" ]; then
  for _c in python3 python; do
    _p="$(command -v "$_c" 2>/dev/null)"
    [ -n "$_p" ] && { VENV_PY="$_p"; break; }
  done
  unset _c _p
fi

SCRIPTS_DIR="$SKILL_DIR/scripts"
DIFF="$SCRIPTS_DIR/diff-skills.py"
OPS="$SCRIPTS_DIR/artifact-ops.py"
RESOLVE="$SCRIPTS_DIR/resolve-artifact-dir.py"
UPD="$SCRIPTS_DIR/update-skill.py"
GUIDE="$SCRIPTS_DIR/guide-ops.py"
PROBE="$SCRIPTS_DIR/probe-deps.py"
PRECHECK="$SCRIPTS_DIR/precheck-uninstall.py"
BACKUPS_DIR="$WB_HOME/backups"
AUDITS_DIR="$SKILL_DIR/_audits"
CACHE="$WB_HOME/.skill-list-cache.json"
RECYCLE_DIR="$WB_HOME/_recycle"
MEMORY_DIR="$WB_HOME/memory"
STATUS_FILE="$WB_HOME/.skill-update-status.json"

paths_cmd() {
  if [ "${1:-}" = "--json" ]; then
    cat <<EOF
{
 "skills_root": "$SKILLS_ROOT",
 "data_root": "$WB_HOME",
 "skill_dir": "$SKILL_DIR",
 "recycle_dir": "$RECYCLE_DIR",
 "memory_dir": "$MEMORY_DIR",
 "backups_dir": "$BACKUPS_DIR",
 "cache": "$CACHE",
 "status_file": "$STATUS_FILE",
 "source": "$ROOT_SOURCE"
}
EOF
    return 0
  fi
  cat <<EOF
路径（均由本技能所在位置推导，来源：$ROOT_SOURCE）
  SKILLS_ROOT = $SKILLS_ROOT
  WB_HOME     = $WB_HOME
  SKILL_DIR   = $SKILL_DIR
  RECYCLE_DIR = $RECYCLE_DIR
  MEMORY_DIR  = $MEMORY_DIR   ← 客户端私有结构，跨宿主不可假定存在
  BACKUPS_DIR = $BACKUPS_DIR
  CACHE       = $CACHE
  STATUS_FILE = $STATUS_FILE
EOF
}

usage() {
  cat <<EOF
技能安装助手（ZYS Skill Installer）· run.sh

安装类
  bash run.sh origin --skill <name> --repo <url> [--branch main] [--verdict P2]
                                       写来源登记卡 .skill-origin.json（commit 缺失时自动 ls-remote）
  bash run.sh audit  --skill <name> [--repo <url>] [--commit <hash>] [--verdict P2]
                                       生成/追加 安全审计报告
  bash run.sh record --skill <name> --action install|update|uninstall|rollback
                                       生成/追加 安装记录（文件名随动作日期改名）

更新类
  bash run.sh check  --skill <name> [--deep] [--exit-code]   只检查是否落后（默认 commit 级）
  bash run.sh check  --all [--json] [--exit-code]            批量体检（只报告，不更新）
  bash run.sh status [--refresh] [--group <G>] [--json] [--exit-code]
                                       更新台账：总览上次体检；--refresh 联网体检并落盘
  bash run.sh update --skill <name> [--yes] [--force] [--strict-verify]   执行更新（默认计划模式）
  bash run.sh update --all [--yes] [--strict-verify]        批量更新所有落后技能（串行）
  bash run.sh update --group <GroupName> [--yes]            整组逐个更新 + 汇总

依赖预检
  bash run.sh deps [--skill <name>] [--json] [--fast] [--scan-browsers]
                                       只读体检：可复用 / 需新装 / 预计新增体积（安装前跑一次）

路径
  bash run.sh paths [--json]           打印 技能根 / 数据根 / 回收区 / 时间线 / 备份 等实测路径
                                       （文档中的 <技能根> <数据根> 以此输出为准，勿手写宿主路径）

卸载前体检
  bash run.sh precheck --skill <name> [--json]
                                       只读：面板卸载会漏掉什么（服务端授权 / 目录外数据 / 留痕）

使用指南
  bash run.sh guide scaffold --skill <name>   生成 <name>-使用指南-<日期>.md 骨架（已存在则跳过）
  bash run.sh guide refresh  --skill <name>   只刷锚点（commit / 最后刷新）
  bash run.sh guide impact   --skill <name> --old <hash> --new <hash> --files a,b,c
  bash run.sh guide path     --skill <name>   打印指南路径

判定与自检
  bash run.sh resolve [--workspace <cwd>] [--dir <path>]   只判定报告落位（1–6 档），不写盘
  bash run.sh doctor                    环境 / 脚本 / 联接 / 注册表 / 元数据 / _audits / 备份 七项自检

其他
  bash run.sh diff --local <本地> --repo <上游>            逐文件 md5 比对（更新流程）
  bash run.sh help [diff|origin|audit|record|check|update|guide|deps]   透传脚本 --help

通用参数：--workspace <cwd>（默认当前目录）、--dir <路径>（强制落位）、--dry-run（预演）

说明：
  · SKILLS_ROOT = $SKILLS_ROOT（来源：$ROOT_SOURCE）
  · WB_HOME = $WB_HOME（数据根：备份 / 台账 / 缓存）
  · VENV_PY = $VENV_PY（可用 WORKBUDDY_PYTHON 覆盖）
  · SKILL_DIR = $SKILL_DIR
  · 换客户端（如豆包工作 .agents/skills）无需改配置：本技能会按自身位置自动定位技能根；
    如需显式指定，设 SKILLS_ROOT 或 SKILL_HOME
  · 未匹配子命令时，参数原样交给 diff-skills.py（主能力）。
EOF
}

check_env() {
  local bad=0 f
  if [ ! -x "$VENV_PY" ]; then
    echo "[ERR] 未找到 Python 解释器：$VENV_PY"
    echo "      → 设置环境变量 WORKBUDDY_PYTHON 指向可用的 python，或设置 WORKBUDDY_HOME 指向托管根目录"
    echo "      （默认探测 ${WB_HOME} 与本机 python3 / python）"
    bad=1
  fi
  for f in "$DIFF" "$OPS" "$RESOLVE" "$UPD" "$GUIDE" "$PROBE" "$PRECHECK"; do
    if [ ! -f "$f" ]; then
      echo "[ERR] 缺少脚本：$f"
      echo "      → 检查 SKILL_DIR 是否指向技能根目录（当前：$SKILL_DIR）"
      bad=1
    fi
  done
  [ "$bad" -eq 0 ] || exit 1
}

need_pkg() {
  local mod="$1" pkg="${2:-$1}"
  "$VENV_PY" -c "import $mod" 2>/dev/null && return 0
  echo "[hint] 未检测到可选依赖 $mod（pip 包：$pkg）——不阻断；若上游脚本报 ModuleNotFoundError 再装："
  echo "       \"$VENV_PY\" -m pip install $pkg"
  return 0
}

dep_check() {
  local missing=""
  for m in argparse hashlib json os sys shutil; do
    "$VENV_PY" -c "import $m" 2>/dev/null || missing="$missing $m"
  done
  if [ -n "$missing" ]; then
    echo "[warn] 标准库模块导入失败：$missing —— 解释器可能损坏，建议重建 venv"
  fi
}

doctor() {
  local hard_fail=0
  check_env
  echo "== 1. 解释器 =="
  "$VENV_PY" --version
  "$VENV_PY" -c "import sys; print('executable:', sys.executable)"
  echo
  echo "== 2. 脚本语法 =="
  local f
  for f in "$DIFF" "$OPS" "$RESOLVE" "$UPD" "$GUIDE" "$PROBE" "$PRECHECK"; do
    if "$VENV_PY" -c "import ast,sys; ast.parse(open(sys.argv[1],encoding='utf-8').read())" "$f" 2>/dev/null; then
      echo "OK  $(basename "$f") 编译通过"
    else
      echo "FAIL $(basename "$f") 编译失败"
      hard_fail=1
    fi
  done
  dep_check
  echo
  echo "== 3. 归集目录根联接自检（坑 8 复发检测）=="
  if [ ! -d "$SKILLS_ROOT" ]; then
    echo "SKIP 技能目录不存在（$SKILLS_ROOT）——尚未安装任何技能"
  else
  "$VENV_PY" - "$SKILLS_ROOT" <<'PY'
import os, sys
root = sys.argv[1]
hits = []
for n in sorted(os.listdir(root)):
    p = os.path.join(root, n)
    if not os.path.isdir(p):
        continue
    try:
        t = os.readlink(p)
    except OSError:
        continue
    t = os.path.normpath(t.replace('\\\\?\\', ''))
    parts = os.path.relpath(t, root).split(os.sep)
    if len(parts) == 2:
        hits.append((n, t))
if hits:
    print(f"WARN 发现 {len(hits)} 个指向归集目录内部的根联接（会导致重复注册）：")
    for n, t in hits[:10]:
        print(f"     {n} -> {t}")
    print("     处置：删除联接即可（不影响被指向的真实目录）")
else:
    print("OK  未发现归集类根联接")
PY
  fi
  echo
  echo "== 4. 注册表重名自检 =="
  if [ -f "$CACHE" ]; then
    "$VENV_PY" - "$CACHE" <<'PY'
import json, sys, collections
d = json.load(open(sys.argv[1], encoding='utf-8'))
c = collections.Counter(r['name'] for r in d.get('results', []))
dup = {k: v for k, v in c.items() if v > 1}
if dup:
    print(f"WARN 存在 {len(dup)} 组重名，共多出 {sum(v - 1 for v in dup.values())} 条：")
    for k, v in list(dup.items())[:10]:
        print(f"     {k} × {v}")
    print("     （缓存可能未刷新，先重开面板再复测；仍重名则按 references/pitfalls.md 坑 8 处置）")
else:
    print(f"OK  共 {len(d.get('results', []))} 条记录，无重名")
PY
  else
    echo "SKIP 未找到缓存文件（面板未打开过）"
  fi
  echo
  echo "== 5. 元数据自查（T1/T2 字段覆盖率）=="
  if [ ! -d "$SKILLS_ROOT" ]; then
    echo "SKIP 技能目录不存在（$SKILLS_ROOT）——尚未安装任何技能"
  else
  "$VENV_PY" - "$SKILLS_ROOT" <<'PY'
import os, re, sys
root = sys.argv[1]
keys = ["display_name", "version", "author", "license", "description_zh", "agent_created"]
total = 0
hits = {k: 0 for k in keys}
missing_agent = []
for name in sorted(os.listdir(root)):
    top = os.path.join(root, name)
    if not os.path.isdir(top):
        continue
    if os.path.isfile(os.path.join(top, "SKILL.md")):
        cands = [top]
    else:
        try:
            cands = [os.path.join(top, d) for d in sorted(os.listdir(top))]
        except OSError:
            cands = []
    for c in cands:
        sk = os.path.join(c, "SKILL.md")
        if not os.path.isfile(sk):
            continue
        total += 1
        try:
            txt = open(sk, encoding="utf-8", errors="ignore").read(4000)
        except OSError:
            continue
        m = re.match(r"^---\r?\n(.*?)\r?\n---", txt, re.S)
        fm = m.group(1) if m else ""
        for k in keys:
            if re.search(rf"^{k}\s*:", fm, re.M):
                hits[k] += 1
        if not re.search(r"^agent_created\s*:", fm, re.M):
            missing_agent.append(os.path.basename(c))
print(f"扫描用户技能目录 {total} 个（不含插件/连接器）")
for k in keys:
    pct = (hits[k] / total * 100) if total else 0
    print(f"  {k:<16} {hits[k]:>3}/{total}  {pct:5.1f}%")
if missing_agent:
    print(f"WARN 缺 agent_created（T1 必填）{len(missing_agent)} 个：{', '.join(missing_agent[:8])}")
else:
    print("OK  所有技能均声明 agent_created")
PY
  fi
  echo
  echo "== 6. _audits 体量 =="
  if [ -d "$AUDITS_DIR" ]; then
    local n size
    n=$(find "$AUDITS_DIR" -maxdepth 1 -type f -name "*.md" ! -name "README.md" | wc -l)
    size=$(du -sk "$AUDITS_DIR" 2>/dev/null | awk '{print $1}')
    echo "报告/记录 ${n} 份，约 ${size:-0} KB"
    if [ "${n:-0}" -ge 50 ] || [ "${size:-0}" -ge 5120 ]; then
      echo "WARN 已超阈值（50 份或 5MB），建议归档后再继续累积"
    fi
  else
    echo "SKIP 尚无 _audits 目录"
  fi
  echo
  echo "== 7. 更新备份体量 =="
  if [ -d "$BACKUPS_DIR" ]; then
    local bn bsize
    bn=$(find "$BACKUPS_DIR" -maxdepth 1 -mindepth 1 -type d | wc -l)
    bsize=$(du -sk "$BACKUPS_DIR" 2>/dev/null | awk '{print $1}')
    echo "备份 ${bn} 份，约 ${bsize:-0} KB（不自动清理）"
    if [ "${bn:-0}" -ge 10 ]; then
      echo "WARN 备份已超 10 份，建议人工清理旧备份"
    fi
  else
    echo "SKIP 尚无 backups 目录"
  fi
  echo
  if [ "$hard_fail" -ne 0 ]; then
    echo "[ERR] 存在硬失败项（见上），请先修复后再使用"
    return 1
  fi
  echo "OK  全部检查项通过（WARN / SKIP 不影响退出码）"
  return 0
}

cmd="${1:-}"
case "$cmd" in
  ""|-h|--help|help-all) usage ;;
  doctor) doctor ;;
  resolve)
    shift; check_env
    exec "$VENV_PY" "$RESOLVE" "$@"
    ;;
  origin)
    shift; check_env; dep_check
    exec "$VENV_PY" "$OPS" origin "$@"
    ;;
  audit)
    shift; check_env; dep_check
    exec "$VENV_PY" "$OPS" audit "$@"
    ;;
  record)
    shift; check_env; dep_check
    exec "$VENV_PY" "$OPS" record "$@"
    ;;
  check|update)
    sub="$cmd"; shift; check_env; dep_check
    exec "$VENV_PY" "$UPD" "$sub" "$@"
    ;;
  status)
    shift; check_env; dep_check
    exec "$VENV_PY" "$UPD" status "$@"
    ;;
  guide)
    shift; check_env; dep_check
    exec "$VENV_PY" "$GUIDE" "$@"
    ;;
  deps)
    shift; check_env; dep_check
    exec "$VENV_PY" "$PROBE" "$@"
    ;;
  paths)
    shift
    paths_cmd "$@"
    exit $?
    ;;
  precheck)
    shift; check_env; dep_check
    exec "$VENV_PY" "$PRECHECK" "$@"
    ;;
  help)
    shift
    check_env
    case "${1:-diff}" in
      diff|diff-skills|diff-skills.py) exec "$VENV_PY" "$DIFF" --help ;;
      origin|audit|record) exec "$VENV_PY" "$OPS" "${1}" --help ;;
      check|update) exec "$VENV_PY" "$UPD" "${1}" --help ;;
      status) exec "$VENV_PY" "$UPD" status --help ;;
      guide) exec "$VENV_PY" "$GUIDE" "${1}" --help ;;
      deps) exec "$VENV_PY" "$PROBE" --help ;;
      precheck) exec "$VENV_PY" "$PRECHECK" --help ;;
      *) echo "[ERR] 未知脚本：$1（可用：diff / origin / audit / record / check / update / status / guide / deps / precheck）"; exit 1 ;;
    esac
    ;;
  diff)
    shift; check_env; dep_check
    exec "$VENV_PY" "$DIFF" "$@"
    ;;
  *)
    check_env; dep_check
    exec "$VENV_PY" "$DIFF" "$@"
    ;;
esac
