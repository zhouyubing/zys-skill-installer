#!/usr/bin/env python3
"""probe-deps.py — 依赖预检（只读，B 档核心）。

回答一个具体问题：**装这个技能，本机哪些依赖能复用、哪些要新装、大概多吃多少盘？**

四条机制（来自真实踩坑）：
  1. **revision 级比对**：不只看「浏览器装没装」，而看「缓存里的 chromium revision 是否等于
     playwright 包期望的 revision」。只看目录存在会误判，且会在装 node 依赖时白下 400MB+。
  2. **实测优先**：ffmpeg 不看文件在不在，跑 `-encoders` 查 libx264/aac；浏览器不看退出码，
     真 `launch()` 一次（`--fast` 可跳过）。
  3. **共享 vs 各自一份**：npm 全局 / ms-playwright / venv 包是全机共享；`node_modules` 默认一技能一份。
  4. **瘦身 ffmpeg 陷阱**：`ms-playwright/ffmpeg-*` 是 `--disable-everything` 构建，
     没有 H.264/AAC/MP4，**不能**替代通用 ffmpeg。

用法:
  python probe-deps.py                       # 全机体检
  python probe-deps.py --skill huashu-design # 额外评估某技能的需求与缺口
  python probe-deps.py --json                # 机器可读
  python probe-deps.py --fast                # 跳过浏览器真实启动（仅静态判定）
  python probe-deps.py --scan-browsers       # 额外浅扫系统浏览器（Edge/Chrome 可作 channel 复用）

只读：不安装、不修改、不写任何文件。
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
# 路径：技能根 / 数据根统一从 _paths 取（自我定位优先，不绑死任何客户端目录）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths  # noqa: E402
SKILLS_ROOT, DATA_HOME = _paths.SKILLS_ROOT, _paths.DATA_HOME
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", os.path.join(HOME, "AppData", "Local"))
MS_PW = os.path.join(LOCALAPPDATA, "ms-playwright")
# 解释器：WORKBUDDY_PYTHON 优先；托管 venv 默认路径可按平台回退
PY_OVERRIDE = os.environ.get("WORKBUDDY_PYTHON", "").strip()
VENV = PY_OVERRIDE or os.path.join(DATA_HOME, "binaries", "python", "envs", "default", "Scripts", "python.exe")
# 经验值：仅在缓存目录不存在时用于估算
FALLBACK_CHROMIUM_MB = 428
FALLBACK_HEADLESS_MB = 272


def resolve_exe(name):
    """Windows 下 npm 是 npm.cmd，直接 subprocess 调裸名会 WinError 2。"""
    return shutil.which(name) or shutil.which(name + ".cmd") or shutil.which(name + ".exe") or name


def run(cmd, timeout=30, env=None):
    if cmd and cmd[0] in ("npm", "node", "npx"):
        cmd = [resolve_exe(cmd[0])] + list(cmd[1:])
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env=env, encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


def dir_size(path):
    total = 0
    for dp, dns, fns in os.walk(path):
        for f in fns:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total


def mb(n):
    return f"{n / 1048576:.0f} MB"


# ---------- 1. Python 侧 ----------

def probe_python():
    info = {"executable": sys.executable, "version": sys.version.split()[0]}
    try:
        from importlib.metadata import distributions
        info["packageCount"] = sum(1 for _ in distributions())
    except Exception:
        info["packageCount"] = None

    pw = {"installed": False}
    try:
        import playwright  # noqa
        from playwright._impl._driver import compute_driver_executable  # noqa
        try:
            from playwright._repo_version import version as pw_version
        except Exception:
            pw_version = getattr(playwright, "__version__", "?")
        pw["installed"] = True
        pw["version"] = pw_version
        # 包期望的浏览器 revision
        cands = [
            os.path.join(os.path.dirname(playwright.__file__), "driver", "package", "browsers.json"),
        ]
        for c in cands:
            if os.path.isfile(c):
                try:
                    data = json.load(open(c, encoding="utf-8"))
                    revs = {}
                    for b in data.get("browsers", []):
                        if b.get("name") in ("chromium", "chromium-headless-shell", "ffmpeg"):
                            revs[b["name"]] = b.get("revision")
                    pw["expectedRevisions"] = revs
                    pw["browsersJson"] = c
                    break
                except Exception:
                    pass
    except Exception as e:
        pw["error"] = str(e).splitlines()[0][:120]
    info["playwright"] = pw
    return info


# ---------- 2. 浏览器缓存（revision 级） ----------

def probe_ms_playwright():
    out = {"root": MS_PW, "exists": os.path.isdir(MS_PW), "components": {}, "bytes": 0, "revisions": []}
    if not out["exists"]:
        return out
    for name in sorted(os.listdir(MS_PW)):
        p = os.path.join(MS_PW, name)
        if not os.path.isdir(p) or name.startswith(".") or name in ("__dirlock",):
            continue
        size = dir_size(p)
        complete = os.path.isfile(os.path.join(p, "INSTALLATION_COMPLETE"))
        out["components"][name] = {"bytes": size, "complete": complete}
        out["bytes"] += size
        m = re.match(r"(chromium|chromium_headless_shell|chromium-headless-shell)-(\d+)$", name)
        if m:
            out["revisions"].append({"kind": m.group(1), "revision": m.group(2), "complete": complete})
    return out


def browser_verdict(py_info, ms, node_rev=None):
    """核心判定：revision 是否匹配。"""
    exp = (py_info.get("playwright", {}) or {}).get("expectedRevisions", {}) or {}
    py_rev = exp.get("chromium")
    installed = {r["revision"] for r in ms.get("revisions", []) if r["kind"].startswith("chromium")}
    v = {"pythonExpected": py_rev, "installed": sorted(installed), "nodeExpected": node_rev}

    chromium_bytes = sum(c["bytes"] for n, c in ms.get("components", {}).items() if n.startswith("chromium-"))
    est = chromium_bytes or FALLBACK_CHROMIUM_MB * 1048576

    if not ms.get("exists"):
        v["status"] = "需下载"
        v["detail"] = f"无 ms-playwright 缓存 → 需下载 chromium（≈{mb(est)}）"
        v["extraBytes"] = est
    elif py_rev and py_rev in installed:
        v["status"] = "可复用"
        v["detail"] = f"缓存已有 chromium-{py_rev}，与 python playwright 期望一致"
        v["extraBytes"] = 0
    elif py_rev and py_rev not in installed:
        v["status"] = "需下载（revision 不匹配）"
        v["detail"] = f"包期望 chromium-{py_rev}，缓存只有 {sorted(installed) or '无'}"
        v["extraBytes"] = est
    else:
        v["status"] = "未知"
        v["detail"] = "未能读出 playwright 期望 revision（playwright 未装或结构变化）"
        v["extraBytes"] = 0

    if node_rev and py_rev and node_rev != py_rev:
        v["nodeExtraBytes"] = est
        v["warning"] = (f"node 侧期望 chromium-{node_rev} ≠ python 侧 {py_rev} → "
                        f"装 node 依赖会**再下一份**（≈{mb(est)}）；建议锁 playwright@"
                        f"{(py_info.get('playwright') or {}).get('version','?')} 或设 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1")
    return v


def probe_browser_launch(fast=False):
    if fast:
        return {"tested": False, "reason": "--fast 跳过真实启动"}
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        return {"tested": False, "reason": f"playwright 不可导入：{str(e)[:100]}"}
    t0 = time.time()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            pg = b.new_page()
            pg.set_content("<h1>probe</h1>")
            title = pg.evaluate("() => document.querySelector('h1').textContent")
            b.close()
        return {"tested": True, "ok": True, "value": title, "seconds": round(time.time() - t0, 1)}
    except Exception as e:
        # 关键：区分「能力不可用」与「退出期噪音」——这里记录真实异常类型
        return {"tested": True, "ok": False, "error": f"{type(e).__name__}: {str(e).splitlines()[0][:160]}",
                "seconds": round(time.time() - t0, 1)}


# ---------- 3. ffmpeg（实测编码器） ----------

FFMPEG_CODECS = ("libx264", "aac", "libvpx", "libvpx-vp9")


def find_ffmpeg():
    """PATH → <DATA_HOME>/binaries/ffmpeg 逐级回退（已装未入 PATH 是常见状态）。"""
    p = shutil.which("ffmpeg")
    if p:
        return p, "PATH"
    exe = ".exe" if os.name == "nt" else ""
    for pat in (
        os.path.join(DATA_HOME, "binaries", "ffmpeg", "*", "bin", "ffmpeg" + exe),
        os.path.join(DATA_HOME, "binaries", "ffmpeg", "*", "ffmpeg" + exe),
        os.path.join(DATA_HOME, "binaries", "ffmpeg", "current", "bin", "ffmpeg" + exe),
    ):
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[-1], "binaries（未入 PATH）"
    return None, ""


def probe_ffmpeg():
    path, src = find_ffmpeg()
    out = {"path": path, "source": src, "usableForMP4": False, "encoders": {}}
    if not path:
        out["status"] = "缺失"
    else:
        rc, txt = run([out["path"], "-hide_banner", "-encoders"], timeout=20)
        if rc == 0:
            for c in FFMPEG_CODECS:
                out["encoders"][c] = bool(re.search(rf"\b{c}\b", txt))
            out["usableForMP4"] = out["encoders"].get("libx264") and out["encoders"].get("aac")
            out["status"] = "可用" if out["usableForMP4"] else "存在但缺 H.264/AAC"
            if src != "PATH":
                out["status"] += "；已装但未入当前 PATH（重启客户端或临时 export 后生效）"
            rc2, v = run([out["path"], "-version"], timeout=20)
            m = re.search(r"ffmpeg version (\S+)", v)
            out["version"] = m.group(1) if m else "?"
        else:
            out["status"] = "无法执行"

    # 瘦身 ffmpeg 陷阱
    slim = sorted(glob.glob(os.path.join(MS_PW, "ffmpeg-*", "ffmpeg*.exe")))
    out["slimInPlaywright"] = slim
    out["slimNote"] = ("ms-playwright 内的 ffmpeg 为 --disable-everything 构建（仅 mjpeg/vp8/webm），"
                       "不能替代通用 ffmpeg 做 MP4/GIF") if slim else ""
    return out


# ---------- 4. Node / npm ----------

def probe_node():
    out = {}
    out["node"] = (run(["node", "-v"])[1] or "").strip() or None
    out["npm"] = (run(["npm", "-v"])[1] or "").strip() or None
    rc, txt = run(["npm", "ls", "-g", "--depth=0", "--json"], timeout=60)
    gems = {}
    try:
        data = json.loads(txt[txt.find("{"):]) if "{" in txt else {}
        for k, v in (data.get("dependencies") or {}).items():
            gems[k] = v.get("version", "?")
    except Exception:
        pass
    out["globalPackages"] = gems
    out["globalCount"] = len(gems)
    return out


def node_expected_revision(skill_dir):
    """从技能本地 playwright-core/browsers.json 读 node 侧期望 revision。"""
    if not skill_dir:
        return None, None
    for cand in (
        os.path.join(skill_dir, "node_modules", "playwright-core", "browsers.json"),
        os.path.join(skill_dir, "node_modules", "playwright", "node_modules", "playwright-core", "browsers.json"),
    ):
        if os.path.isfile(cand):
            try:
                data = json.load(open(cand, encoding="utf-8"))
                for b in data.get("browsers", []):
                    if b.get("name") == "chromium":
                        return b.get("revision"), cand
            except Exception:
                pass
    return None, None


def skill_playwright_req(skill_dir):
    p = os.path.join(skill_dir, "package.json")
    if not os.path.isfile(p):
        return None
    try:
        data = json.load(open(p, encoding="utf-8"))
    except Exception:
        return None
    for sec in ("dependencies", "devDependencies"):
        v = (data.get(sec) or {}).get("playwright") or (data.get(sec) or {}).get("playwright-core")
        if v:
            return v
    return None


# ---------- 5. 技能侧 ----------

def find_skill_dir(name):
    direct = os.path.join(SKILLS_ROOT, name)
    if os.path.isfile(os.path.join(direct, "SKILL.md")):
        return direct
    try:
        for grp in sorted(os.listdir(SKILLS_ROOT)):
            cand = os.path.join(SKILLS_ROOT, grp, name)
            if os.path.isfile(os.path.join(cand, "SKILL.md")):
                return cand
    except OSError:
        pass
    return None


def probe_skill(skill):
    sd = find_skill_dir(skill)
    if not sd:
        return {"skill": skill, "found": False}
    out = {"skill": skill, "found": True, "path": sd}
    out["playwrightRequirement"] = skill_playwright_req(sd)
    rev, src = node_expected_revision(sd)
    out["nodeExpectedRevision"] = rev
    out["nodeBrowsersJson"] = src

    nm = os.path.join(sd, "node_modules")
    if os.path.isdir(nm):
        cnt = 0
        if os.path.isdir(os.path.join(nm)):
            try:
                cnt = len([d for d in os.listdir(nm) if not d.startswith(".")])
            except OSError:
                pass
        out["nodeModules"] = {"exists": True, "bytes": dir_size(nm), "topLevelCount": cnt}
    else:
        out["nodeModules"] = {"exists": False, "bytes": 0}

    reqs = [
        f for f in ("requirements.txt", "pyproject.toml")
        if os.path.isfile(os.path.join(sd, f))
    ]
    out["pythonRequirementFiles"] = reqs
    return out


def scan_all_node_modules():
    rows = []
    try:
        for name in sorted(os.listdir(SKILLS_ROOT)):
            top = os.path.join(SKILLS_ROOT, name)
            if not os.path.isdir(top):
                continue
            cands = [top] if os.path.isfile(os.path.join(top, "SKILL.md")) else [
                os.path.join(top, d) for d in sorted(os.listdir(top)) if os.path.isdir(os.path.join(top, d))
            ]
            for c in cands:
                nm = os.path.join(c, "node_modules")
                if os.path.isdir(nm):
                    rows.append({"skill": os.path.basename(c), "bytes": dir_size(nm),
                                 "topLevelCount": len([d for d in os.listdir(nm) if not d.startswith(".")])})
    except OSError:
        pass
    rows.sort(key=lambda r: r["bytes"], reverse=True)
    return rows


def scan_system_browsers():
    """浅扫已知位置，找可作 channel 复用的系统浏览器（不做全盘遍历）。"""
    known = {
        "Edge": [
            os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                         r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                         r"Microsoft\Edge\Application\msedge.exe"),
        ],
        "Chrome": [
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                         r"Google\Chrome\Application\chrome.exe"),
            os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                         r"Google\Chrome\Application\chrome.exe"),
        ],
    }
    out = {}
    for k, paths in known.items():
        for p in paths:
            if os.path.isfile(p):
                out[k] = p
                break
    return out


# ---------- 6. 输出 ----------

def render(r):
    P = print
    P("=== 1. Python 运行时 ===")
    py = r["python"]
    P(f"  解释器：{py['executable']}")
    P(f"  版本：{py['version']}　已装包：{py.get('packageCount')}")
    pw = py.get("playwright") or {}
    if pw.get("installed"):
        P(f"  playwright：{pw.get('version')}　期望 revision：{pw.get('expectedRevisions')}")
    else:
        P(f"  playwright：未安装（{pw.get('error','—')}）")

    P("")
    P("=== 2. 浏览器内核（revision 级）===")
    bv = r["browser"]
    ms = r["msPlaywright"]
    P(f"  缓存目录：{ms['root']}　存在={ms['exists']}　总计 {mb(ms['bytes'])}")
    for n, c in ms["components"].items():
        P(f"    - {n:<38} {mb(c['bytes']):>9}　完成={c['complete']}")
    P(f"  判定：{bv['status']}　{bv['detail']}")
    if bv.get("extraBytes"):
        P(f"  预计新增：{mb(bv['extraBytes'])}")
    if bv.get("warning"):
        P(f"  ⚠️ {bv['warning']}")

    bl = r["browserLaunch"]
    if bl.get("tested"):
        if bl.get("ok"):
            P(f"  实测启动：✅ {bl['value']}（{bl['seconds']}s）")
        else:
            P(f"  实测启动：❌ {bl.get('error')}")
    else:
        P(f"  实测启动：跳过（{bl.get('reason')}）")

    P("")
    P("=== 3. ffmpeg（按编码器实测，不看文件在不在）===")
    ff = r["ffmpeg"]
    if ff.get("path"):
        P(f"  路径：{ff['path']}　来源：{ff.get('source','')}　版本：{ff.get('version','?')}")
        enc = "  ".join(f"{k}={'✓' if v else '✗'}" for k, v in ff["encoders"].items())
        P(f"  编码器：{enc}")
        P(f"  可做 MP4：{'✅' if ff['usableForMP4'] else '❌'}（{ff['status']}）")
    else:
        P("  路径：未找到（PATH 中无 ffmpeg）")
    if ff.get("slimInPlaywright"):
        P(f"  ⚠️ {ff['slimNote']}")

    P("")
    P("=== 4. Node / npm ===")
    nd = r["node"]
    P(f"  node：{nd.get('node')}　npm：{nd.get('npm')}　全局包：{nd.get('globalCount')} 个")
    if nd.get("globalPackages"):
        P("    " + "、".join(f"{k}@{v}" for k, v in list(nd["globalPackages"].items())[:12]))

    P("")
    P("=== 5. 各技能 node_modules（默认一技能一份）===")
    if r["nodeModulesScan"]:
        for row in r["nodeModulesScan"]:
            P(f"  {row['skill']:<34} {mb(row['bytes']):>9}　顶层 {row['topLevelCount']} 包")
        P(f"  合计：{mb(sum(x['bytes'] for x in r['nodeModulesScan']))}")
    else:
        P("  未发现（全库无 node_modules）")

    if r.get("skill"):
        s = r["skill"]
        P("")
        P(f"=== 6. 目标技能：{s['skill']} ===")
        if not s["found"]:
            P("  [ERR] 目录不存在")
        else:
            P(f"  路径：{s['path']}")
            P(f"  package.json 的 playwright 要求：{s['playwrightRequirement'] or '—'}")
            P(f"  node 侧期望 revision：{s['nodeExpectedRevision'] or '—（未装 node 依赖）'}")
            nm = s["nodeModules"]
            nm_txt = (f"有，{mb(nm['bytes'])}，顶层 {nm['topLevelCount']} 包") if nm["exists"] else "无"
            P(f"  node_modules：{nm_txt}")
            P(f"  Python 依赖清单：{', '.join(s['pythonRequirementFiles']) or '无'}")

    P("")
    P("=== 结论 ===")
    reuse, need = [], []
    if bv["status"] == "可复用":
        reuse.append("chromium（revision 一致）")
    elif bv.get("extraBytes"):
        need.append(f"chromium ≈{mb(bv['extraBytes'])}")
    if ff.get("usableForMP4"):
        reuse.append("ffmpeg（libx264+aac 齐备）")
    else:
        need.append("ffmpeg（需装通用版，≈315MB 解压后）" if not ff.get("path") else "ffmpeg（缺 H.264/AAC，需换通用版）")
    if bv.get("nodeExtraBytes"):
        need.append(f"chromium ≈{mb(bv['nodeExtraBytes'])}（node 侧 revision 不匹配）")
    P(f"  可复用：{'、'.join(reuse) or '无'}")
    P(f"  需新装：{'、'.join(need) or '无'}")
    total = bv.get("extraBytes", 0) + bv.get("nodeExtraBytes", 0)
    if total:
        P(f"  预计新增体积：≥{mb(total)}（不含 node_modules 与 ffmpeg）")
    P("  提示：装 node 依赖前先设 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1，或把 playwright 锁到与 python 侧同版本。")


def main():
    ap = argparse.ArgumentParser(description="依赖预检（只读）")
    ap.add_argument("--skill", default=None, help="额外评估某技能的需求与缺口")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fast", action="store_true", help="跳过浏览器真实启动")
    ap.add_argument("--scan-browsers", action="store_true", help="浅扫系统 Edge/Chrome（可作 channel 复用）")
    a = ap.parse_args()

    py = probe_python()
    ms = probe_ms_playwright()
    skill = probe_skill(a.skill) if a.skill else None
    node_rev = (skill or {}).get("nodeExpectedRevision")
    res = {
        "python": py,
        "msPlaywright": ms,
        "browser": browser_verdict(py, ms, node_rev),
        "browserLaunch": probe_browser_launch(fast=a.fast),
        "ffmpeg": probe_ffmpeg(),
        "node": probe_node(),
        "nodeModulesScan": scan_all_node_modules(),
        "skill": skill,
        "generatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    if a.scan_browsers:
        res["systemBrowsers"] = scan_system_browsers()

    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        render(res)
        if a.scan_browsers:
            print("")
            print("=== 7. 系统浏览器（可作 channel 复用）===")
            sb = res.get("systemBrowsers") or {}
            print("  " + ("、".join(f"{k}: {v}" for k, v in sb.items()) if sb else "未发现"))
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
