# 依赖核查与兼容性判定

> 本文件是 `SKILL.md` 第 4 步的展开：**审计通过 ≠ 能跑**。
> 上游 README 常只讲「怎么装」，不讲「装完要什么」。四节分别对应
> ⓿ 共享依赖预检（先跑探针）　① 运行时依赖核查　② 外部二进制落位　③ 外部 API 密钥与兼容性。

---

## ⓿ 先跑预检：`run.sh deps`（只读，不改任何东西）

```bash
bash run.sh deps --skill <目标技能>          # 推荐：安装前跑一次
bash run.sh deps                             # 全机体检
bash run.sh deps --skill <名> --fast         # 跳过浏览器真实启动（省 8s）
bash run.sh deps --json                      # 机器可读
```

输出四问的答案：**哪些能复用 / 哪些要新装 / 预计新增多少体积 / 有没有版本打架风险**。

### 共享 vs 各自一份（矩阵，2026-10-25 实测）

| 依赖 | 位置 | 是否共享 | 本机实测 |
| --- | --- | --- | --- |
| npm 包管理器 | node 内置 | ✅ 全局唯一 | npm 11.9.0 / node v24.14.0 |
| **playwright 浏览器内核** | `%LOCALAPPDATA%\ms-playwright` | ✅ **全机一份** | chromium 427MB + headless 271MB + ffmpeg 3MB ≈ 701MB |
| Python 包 | 托管 venv | ✅ 全机一份 | 159 包 |
| **node 包** | 各技能 `node_modules` | ❌ **默认一技能一份** | huashu-design 64MB / fbs-bookwriter 52MB |
| ffmpeg | PATH 或 `binaries/ffmpeg` | ✅ 一份够全局用 | 9.0.2-essentials（libx264+aac ✓） |

**结论**：真正会重复的只有 `node_modules`；浏览器与 Python 包**不需要**每个技能各装一份。

### 三条判定机制（来自真实踩坑，缺一条就会误判）

**机制 1 · revision 级比对**——不看「浏览器装没装」，看**缓存里的 chromium revision 是否等于包期望的 revision**。

```
python playwright 1.62.0 → browsers.json 期望 chromium revision=1234
ms-playwright/chromium-1234 存在 → 可复用（0 新增）
若 node 侧 playwright 解析到别的 revision（如 1155）→ 装 node 依赖时会**再下一份 ≈427MB**
```

只看目录存在会得出「已装」的错误结论，然后在装 node 依赖时白下 400MB+。规避：把 node 侧
`playwright` 锁到与 python 侧同版本，或设 `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`。

**机制 2 · 实测优先**——ffmpeg 不看文件在不在，跑 `-encoders` 查 `libx264` / `aac`；
浏览器不看退出码，真 `launch()` 一次。

**机制 3 · 误判防线**——区分「脚本报错」与「能力不可用」。反例：某次 `capabilities.py` 退出时抛
`Task was destroyed` + `TargetClosedError`，但 `playwright ✓` 已在此前输出——那是 **asyncio 事件循环
关闭的清理噪音**，不是能力缺失。只看退出码/stderr 尾部必误判（详见 `pitfalls.md` 坑 9）。

### 另外两条容易错过的细节

- **瘦身 ffmpeg 不能冒充通用 ffmpeg**：`ms-playwright/ffmpeg-1011` 是 `--disable-everything` 构建，
  只有 mjpeg / vp8 / webm，**没有 H.264、没有 AAC、没有 MP4**（坑 10）。
- **已装但未入 PATH**：ffmpeg 装在 `~/.workbuddy/binaries/ffmpeg` 时，当前进程不会立刻继承注册表 PATH；
  探针会标「已装但未入当前 PATH」，重启客户端或临时 `export PATH` 后生效——**不要据此判定"缺失"**。

---


## 一、运行时依赖核查（含 scripts 的技能必做）

### 1. Python 包

```bash
grep -rn "^import \|^from " *.py
"$VENV" -m pip list          # 对照是否已装
```

- 一律装在**隔离 venv**（`~/.workbuddy/binaries/python/envs/default/`），**绝不全局 `pip install`**。
- 本机 venv 已有（实测）：`pillow` / `pymupdf` / `pypdf` / `pypdfium2` / `reportlab` / `openpyxl`。
- ⚠️ 不要把包装进基础环境：`pyvenv.cfg` 的 `include-system-site-packages = false` 是**隔离设计**，
  母体只当「解释器 + pip」的干净底座，升级 Python 不牵连已装包。

### 2. 外部二进制

```bash
which pdftotext pdfinfo pdftoppm ffmpeg 2>/dev/null
```

缺失时**不要擅自改造上游代码**——先说明影响面，再给两条路径让用户选：
① 安装该二进制（保持上游原样，便于后续更新）；② 用本机已有等价库覆写（偏离上游，须确认）。

### 3. 浏览器内核

`pip install playwright` 只是壳，还需 `python -m playwright install chromium`。

**体积与耗时实测（2026-09-14，勿再按「130MB / 几分钟」估）**：

- 落位 **4 个组件共 703MB**：`chromium-1234` 428M + `chromium_headless_shell-1234` 272M
  + `ffmpeg-1011` 3.4M + `winldd-1007` 260K；
- 本机网络下耗时 **48m23s**；
- 位置在默认用户目录 `%LOCALAPPDATA%\ms-playwright\`，**不在** `~/.workbuddy/binaries/`；
- 一律 `run_in_background`，**不要在会话中等它**。

**判「慢」还是「卡」的唯一可靠方法**：不看进度条、不看后台输出，直接查落盘产物——
`ls %LOCALAPPDATA%\ms-playwright\` 看各组件体积，以及组件内是否存在
**`INSTALLATION_COMPLETE`** 标记文件（有即该组件已好）。
曾因此误判卡死：主包 428M 其实早已完成，真正在跑的是第二个变体包。

三条反直觉事实：
- 下载临时包在 `%TEMP%\playwright-download-XXXX\`，**完成即自动清理**；
- `ms-playwright/__dirlock` 是空目录，进程运行中必然存在，结束即消失，**不是残留故障**；
- `curl https://cdn.playwright.dev/` 根路径返回 **400 属正常**（无默认页），**不能**作为通道不通的判据。

### 4. 语法与导入冒烟

```bash
"$VENV" -m py_compile <file>
"$VENV" -c "import sys; sys.path.insert(0,'<skill>'); import <mod>; print(dir(<mod>))"
```

零依赖模块要确认真能加载（如 chart.py 可 import 后列出可用函数）。

### 5. 端到端真实调用（不可省，与冒烟是两回事）

冒烟只证明「模块能加载」，不证明「主链路能跑通」。必须用一个**真实样本**跑完整流程。

反例实证（2026-09-14）：`pdfinfo -v` 输出正常、模块导入正常，但真跑 `render.py` 直接崩——
病因藏在子进程编码层（见 `pitfalls.md` 坑 3）。**只做冒烟必漏此类缺陷。**

验证产物建议保留为可复用脚本（`poppler-verify.py` / `chromium-verify.py`）供升级后回归。
跨工具链示例：装完 playwright 内核，不能只跑 `playwright --version`，要用 `render.py`
真渲染一份「中文 + CSS + SVG」的 HTML → PDF → `pdftotext` 回读断言中文正确、
乱码字符数为 0，并肉眼复核成图。

### 6. 报告口径

安装报告中**单列「依赖状态表」**，逐项标 ✅/❌ 并写明影响面——
不要只说「已安装完成」而把依赖缺口留给用户运行时才发现。

---

## 二、外部二进制（CLI 工具）落位规范

适用于技能以**裸名**调用外部二进制的情形（实测：huashu-report → poppler 三件套）。

**前置判定**：`grep -n "subprocess.run(\[" <script>`。若为裸名且上游无环境变量覆盖入口，
则二进制**必须落在 PATH 上**，别无他法。

### 四层结构（隔离安装 + 双联接 + PATH 保险层）

| 层 | 作用 |
| --- | --- |
| `~/.workbuddy/binaries/<tool>/<version>/` | 真实目录，与 PortableGit / node / python 同口径 |
| `.../<tool>/current` → 版本目录（junction） | **版本轮换只重指它**，其余层永不改动 |
| `~/bin`（即 `%USERPROFILE%\bin`）→ `current\...\bin`（junction） | **立即生效入口** |
| 注册表用户 PATH 追加 `.../current/.../bin` | 保险层（重启后生效），原值先备份到 `~/.workbuddy/backups/` |

### 核心技巧：~/bin 不存在，正好利用

`~/bin` 已注册在 PATH 中但**目录不存在**。把不存在的 PATH 目录建成 junction 指向工具 bin，
即可**立即生效、无需重启 WorkBuddy**——绕开「注册表 PATH 改动要等重启才被 bash 继承」这一长期约束。
原理：PATH 解析按目录查找、不缓存目录内容；目录本身早已在 PATH 中，新建内容立即可见。
此法可复用于任何 CLI 工具。

### 多工具共用同一 PATH 入口

若 `~/bin` 已被 poppler 占用，**不要直接重指**（会连带 poppler 一起失效）。
正解是建一个 `bin-shim` 目录，把各工具 bin / 可执行文件都放进去，再把 `~/bin` 一次性指向 shim：

- `bin-shim/pandoc.exe`（复制件；跨盘符无法硬链接，只能复制）
- `bin-shim/poppler-bin` → `poppler/current/Library/bin`（junction）
- ⚠️ 复制件**不会**随源目录升级自动更新，升级时须重新复制；
- ⚠️ 必须在技能文档里标注「此目录同时承载 X 与 Y，禁止整体删除 / 重指」。

### 验证：跑上游函数，而不是敲命令

`-v` 正常 ≠ 能跑。用**真实样本**驱动上游的**真实函数**：

```python
import sys; sys.path.insert(0, r"<skill>\assets")
import render
print(render.page_count(pdf))      # → pdfinfo
print(render.page_texts(pdf, 3))   # → pdftotext
print(render.geometry_check(pdf))  # → pdftoppm
```

把「三件套各自对应的上游函数 + 耗时 + 结果」写进安装报告。

---

## 三、外部 API 类技能：密钥与兼容性核查

适用于技能自带脚本会调用**外部 AI/云 API**（生图、语音、翻译、检索等）。
此类 README 往往只说「填你自己的 key」，不说 key 能否复用本机已有凭证。

### 必答三问（缺一不可，写进安装报告）

1. **是否必须配 Key？** 有无「只出提示词 / 不调 API」的降级用法（有些技能明确支持，是可选项）。
2. **Key 存到哪、怎么配？** 找到配置文件的**实际解析路径**——上游常写 Linux 风格路径
   （`~/.config/<name>/config.yaml`），Windows 下多解析为 `C:\Users\<u>\.config\...`
   （`pathlib.Path.home()` 行为），需实测确认。
3. **本机已有 Key 能否直接复用？** ← **最易错，必须实测，不可推断。**

### 零成本端点探测法

**不要**为了验证兼容性先真调一次 API（产生费用、可能生成无用产物）。
用**无效模型名**或**空参数**触发特定错误码，即可判定端点存在性与请求结构：

| 返回 | 含义 |
| --- | --- |
| `404` | **路由不存在**（端点根本不提供） |
| `400` + `"Model not exist."`（或同类模型级报错） | **端点存在，且请求结构正确** |
| `400` + 参数级报错（如 `Field 'x' cannot be an empty string.`） | **模型名有效，已进入参数校验层** |
| `401` / `403` | 凭据或权限问题（非路由问题） |

**务必设对照组**：同时请求一个已知必定存在的端点（如兼容模式 `/chat/completions`）。
若对照组返回 `400`、目标端点返回 `404`，才能确证「路由不存在」而非整体认证失败或网络不通。

**实测案例（2026-09-21，xiaohu-ip-studio）**：该技能走 OpenAI 标准图像协议
（`/images/generations` + `/images/edits`），本机只有 DashScope Key。探测 4 个路径变体
（`compatible-mode/v1`、无 `compatible-mode`、`images/edits`、国际站 `dashscope-intl`）**全部 404**
→ 确证 DashScope **不提供任何 OpenAI 兼容的图像端点**，本机 Key 无法直接复用；
同时探测出两个原生端点可用（万相 `text2image/image-synthesis` 异步、
qwen-image `multimodal-generation/generation` 同步），为后续适配提供准确依据。

### 兼容性陷阱与处理原则

- **「本机有同类 Key」≠「能用」**：同一云厂商的不同产品线协议可能完全不同
  （DashScope 的 chat 走 OpenAI 兼容、图像走私有异步协议，即典型）。
- **绝不擅自改造上游代码**。探测清楚后给用户**三条路径**：① 改造脚本适配本机已有服务
  （说明改动量、偏离上游的代价、上游更新后须重施）；② 采购/注册上游默认服务所需 Key
  （说明成本与网络前提）；③ 用降级用法。改造是「重大改动」，须先讨论确认再动手。
- 若判定要改造，**新增后端分支**而非修改现有分支，以保留上游代码完整性；
  改造前备份原件到 `~/.workbuddy/backups/<skill>-<时间戳>/`，**原件与改造版都要留**。
- **改造后两条模式都要实测**：若技能存在「有输入 / 无输入」两条分支
  （如配图技能的「有参考图 / 无参考图」），只测一条会漏掉模式切换缺陷。
  验收标准：每条分支各跑一次真实调用 + 产物经**视觉复核** + 日志参数（模型、尺寸）与预期一致。
  本机改造 DashScope 后端即按此验收（无参考图 → `qwen-image-3.0-pro`；有参考图 → 自动切
  `wan2.7-image` 并锁住角色形象）。
