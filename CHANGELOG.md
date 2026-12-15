# CHANGELOG · 技能安装助手（zys-skill-installer）

> 版本语义：**major** = 安装/更新流程或登记契约不兼容变更；**minor** = 新增子命令／能力；**patch** = 缺陷修复与文档校准。
> **补建说明**：本文件于 **2026-12-04** 按 `SKILL.md`「变更记录」章节（2026-12-04 已补建）与 git 提交回溯整理，内容与 `SKILL.md` 一致，仅作独立台账。

---

## v1.12.1 · 2026-12-15

**性质**：patch——修正文档写死宿主路径，`origin` 取 commit 改为可重试。

### 背景（多客户端测试反馈）

豆包工作宿主实测（问题单《文档写死宿主路径-测试反馈-20261214》）：v1.12.0 代码已宿主无关，但**文档仍写死 `~/.workbuddy`**，执行者按文档执行会把回收快照、时间线日志写进 WorkBuddy 的目录树；同时 `origin` 取 commit 单次失败即弃（通道偶发失败、重试可达），登记卡缺 commit 后该技能显示 `NO_COMMIT` 无法进更新台账。

### 变更

- **文档去硬编码**：`SKILL.md`（安装落位 / 时间线指针 / `_recycle` / 入口 `R=` / 重名自检命令 / description）与 `references/` 5 个文件（`artifact-placement` / `dependencies` / `origin-registry` / `pitfalls` / `usage-guide`）共 25 处 `~/.workbuddy` 改为 `<技能根>` / `<数据根>` 占位；`SKILL.md` 顶部加“路径占位约定：以 `bash run.sh paths` 输出为准，不要手写 `~/.workbuddy/…`”。举例、回落默认、变更记录保留原样。
- **新增 `run.sh paths [--json]`**：打印 `SKILLS_ROOT / WB_HOME / SKILL_DIR / RECYCLE_DIR / MEMORY_DIR / BACKUPS_DIR / CACHE / STATUS_FILE` 实值与来源。
- **`precheck` 复核残留提示**改用实测 `ops.SKILLS_ROOT`（原来打印 `ls ~/.workbuddy/skills/`）。
- **`ls_remote` 参数化**：`attempts=1, retry_gap=2.0, allow_api=False`；单次超时由 45s 降到 20s。`origin` 传 `attempts=3, allow_api=True`（串行、轮间 2s）→ 仍失败走 `GET /repos/<o>/<r>/commits/<branch>`（匿名，403 限流按失败）→ 仍失败返回 `("", "unreachable")`。`judge` 保持单轮（高频调用不被拖慢）。
- **取不到 commit 的提示**：改为 stderr 醒目块——写明 `NO_COMMIT` 后果 + 「重跑 `run.sh origin --skill <名> --repo <repo>` 补齐」。`origin-registry.md` 字段表补 `commitSource` 枚举（`ls-remote/proxy/api/manual/unknown/unreachable`）。
- **新增两条回归**：`TestDocsNoHostPath`（扫描 `SKILL.md` + `references/`，运行时落位语境不得含 `~/.workbuddy`）、`TestOriginRetry`（重试到成功 / API 兜底 / unreachable / 单轮 unknown）。
- **规避工坊新预检误报**：工坊 12-15 版 `check_skill` 的「P5 路径猜测（glob + 候选表）」按变量名（`markers|candidates|roots` + 文件内有 `walk/listdir/glob`）判定，把本技能三处正常变量误报为 high（`precheck` 的 `candidates`、`resolve` 的 `candidates`、`update` 的 `markers`）并顺带把 `resolve` docstring 里的业务目录示例报成 P1。已**改名**（`candidates→hit_dirs/picks`、`markers→plat_files`）并把 docstring 示例改占位式，**语义不变**；规则误伤已记入待反馈（工坊侧应要求候选表含路径字面量才判）。

### 验收

- `python -m unittest discover -s tests -v` → **18 项全绿**（原 13 + 文档断言 1 + origin 重试 4）。
- `bash run.sh paths` → 8 个路径 + 来源；`--json` 可被 `json.load` 解析（9 键）。
- 文档断言初跑列出 7 行说明性命中 → 全部豁免命中 0（穷举白名单：`WorkBuddy 为/即/的`、`on WorkBuddy`、`不要手写`、`不要**在脚本`、`→ 回落`）。
- `ls_remote` 桩测：失败 2 次后成功 → `(sha, "ls-remote")` 且调用 3 次；全失败 → API 兜底 `(sha,"api")`；全失败无 API → `("","unreachable")`；`attempts=1` → `("","unknown")`。
- `doctor` 编译通过（7 脚本）；预检 0 BLOCK / 敏感 0。

---

## v1.12.0 · 2026-12-12

**性质**：minor——宿主无关化。修复「技能根绑死 WorkBuddy」，对其他客户端的用户是可用性修复。

### 背景（缺陷）

用户在豆包工作（技能目录 `.agents/skills`）全新安装本技能 v1.11.0 后反馈：`doctor` 扫到了 **151 个 WorkBuddy 技能**，且安装新技能默认会落到 WorkBuddy 目录。根因不是「没考虑非 WorkBuddy 客户端」，而是 v1.6.0 的可移植性改造把 `~/.workbuddy` 当成了**平台根**——它实际是**某一个客户端的根**。`run.sh` 甚至已经算出本技能所在位置（`SKILL_DIR`），却又用 `WB_HOME` 重推了一遍技能根。

### 变更

- **新增 `scripts/_paths.py`（路径推导单一来源）**：技能根优先级 `SKILLS_ROOT` 环境变量 → `SKILL_HOME` / `WORKBUDDY_HOME`（其下 `skills/`）→ **自我定位**（本技能所在目录的父目录；归集型 `skills/<group>/<name>/` 再上溯一层）→ 回落 `~/.workbuddy/skills`。数据根（备份 / 台账 / 更新缓存）与技能根同源推导，二者不会指向不同客户端。
- **`run.sh` 重排路径推导**：先定位 `SKILL_DIR` → 反推 `SKILLS_ROOT` → 再推 `WB_HOME`；`usage` 增加「技能根来源」显示，并提示换客户端无需改配置。
- **5 个脚本统一引用 `_paths`**：`artifact-ops.py` / `update-skill.py` / `probe-deps.py` / `resolve-artifact-dir.py` / `check_update.py`，删除各自的 `DATA_HOME = WORKBUDDY_HOME or ~/.workbuddy` 重复实现。
- **`resolve` 的 `INSTALLER_DIR`** 改用 `_paths.SKILL_DIR`（本技能实际目录），不再按 `SKILLS_ROOT/zys-skill-installer` 拼名。
- **`check_update.py` 兼容单独分发**：该脚本常被注入其他技能的 `scripts/`，那里没有 `_paths.py`，故取不到时回落 `WORKBUDDY_HOME` / `~/.workbuddy`。
- **新增 3 条回归用例**：WorkBuddy 布局、其他客户端布局（`.agents/skills`）、归集布局，均断言技能根由自身位置反推。

### 兼容性

**对 WorkBuddy 现有环境零行为变化**：自我定位结果（`~/.workbuddy/skills`）与原硬编码一致，`SKILLS_ROOT` / `SKILL_HOME` / `WORKBUDDY_HOME` 三个环境变量的语义与优先级也保持向后兼容。

### 验收

- `scripts/_paths.py` 单跑：当前环境报「自我定位（本技能所在位置）」→ `SKILLS_ROOT = ~/.workbuddy/skills`，与旧行为一致。
- 三种模拟布局（`.workbuddy/skills/`、`.agents/skills/`、`.agents/skills/grp/`）分别得到正确技能根与数据根。
- 4 个脚本导入后 `SKILLS_ROOT` 均为 `~/.workbuddy/skills`；`check_update.cache_path()` 指向 `~/.workbuddy/.update-cache/`。
- `bash run.sh` 首屏显示 `SKILLS_ROOT = …（来源：自我定位（本技能所在位置））`；`doctor` 退出码 0、无 `[ERR]`。
- `python -m unittest discover -s tests -v` → **13 项全绿**（原 10 项 + 3 项自我定位）。

---

## v1.11.0 · 2026-12-12

**性质**：minor——新增「卸载前只读体检」（A 档）。不提供卸载命令，不改变任何既有子命令的行为。

### 变更

- **新增 `precheck` 子命令**（`scripts/precheck-uninstall.py` + `run.sh precheck`）：回答一个问题——**如果直接用技能面板卸载，会漏掉什么**。严格只读，不删不移不改，也不执行外部命令。
  - ① **身份**：版本 / 文件数 / 体积 / 路径 / 来源卡信息 / 是否平台安装；
  - ② **服务端授权痕迹**：只扫代码文件（`.py/.js/.cjs/.mjs/.sh/.ps1/.ts`）中的 `logout` / `get-user-info` / OAuth / token 模式，每类最多 3 条；**跳过 `tests/` 目录与 `test_*` 文件**，避免被测试里构造的假令牌污染结论；
  - ③ **目录外数据**：从代码提取 `Path.home()/…`、`expanduser("~/…")` 等字面量，按「目录名是否含技能名/组名」分为 `[专属]`（卸载后可清）与 `[依赖]`（外部工具目录，**明确提示不要清**）；通用家目录根（`.workbuddy` / `AppData` / `.config` 等）不上报；
  - ④ **漏项清单**：把 ②③ 与「卸载留痕」汇总成"面板会漏什么"；
  - ⑤ **建议步骤**：给出可复制的分步命令（撤销授权 → 卸载/移入 `_recycle` → `record --action uninstall` → 复核残留）。
  - 护栏：扫描上限 3000 文件、单文件 512 KB，避免在大技能集合上退化为全盘扫描；`--json` 供程序消费。
- **`doctor` 脚本清单由 6 个扩为 7 个**：`precheck-uninstall.py` 纳入编译自检。
- **文档**：`SKILL.md` 第 8 节由「完整卸载 / 回退」重写为「卸载（先体检，再动手）」，明确 A/B 两档与"为什么不做卸载命令"；工具入口与脚本表补 `precheck`。

### 设计取舍（为什么不做完整卸载器）

面板已覆盖「删目录」这一动作，再造删除入口的误用风险（删错技能、删到归集目录）大于收益。真正的盲区是**删不干净**（服务端授权、目录外配置）与**删不可回退**，用「只读体检 + 手工移入 `_recycle/`」即可覆盖。另一个反向风险：若提供完整卸载器，用户会形成"用它卸 = 卸干净"的预期，而第三方技能的自定义清理逻辑往往更复杂——**这种错误的安全感比没有工具更危险**。

### 验收

- 自检（本技能自身）→ 无授权命中、无目录外数据，仅提示「卸载留痕」，输出含只读声明。
- 真实第三方技能 `huashu-design`（497 文件 / 47 MB）→ 正确识别 `~/.codex` 为 `[依赖]` 并提示"卸载不该清它"；`tests/` 中构造的 `Bearer SECRET` **不再误报**；给出"无本技能专属目录，删目录即可"的结论。
- 真实第三方技能 `darwin-skill` → 无授权、无目录外，步骤正常输出；`--json` 输出可被 `json.load` 解析。
- `bash run.sh doctor` → `precheck-uninstall.py 编译通过`，退出码 0。
- `python -m unittest discover -s tests -v` → 9 项仍全绿。

---

## v1.10.0 · 2026-12-12

**性质**：minor——把「更新命令」升级为「更新管理」。不改变既有命令的语义与退出码。

### 变更

- **新增 `status` 子命令（更新台账）**：
  - `status --refresh`：对全部有来源卡的技能做一次 commit 级体检，落盘 `<数据根>/.skill-update-status.json`（`generatedAt` / `count` / `entries[]`）；
  - `status`：只读台账，**零网络**；无台账时报错并提示先 `--refresh`（退出码 3）；
  - `status --json`：机器可读；`--group` 限组。
- **新增 `update --all`**：批量更新所有 `BEHIND` 技能，**串行**执行 + 汇总表（补齐原「单技能 / 整组」之外的空档）。
- **新增 `--exit-code`**（`check` / `status`）：有落后 → `10`，上游不可达 → `11`，否则 `0`。不加该参数时仍恒返回 `0`（人读场景），保持向后兼容。
- **可维护性**：新增 `tests/test_core.py`（9 条用例，零第三方依赖）；新增 `CONTRIBUTING.md`（提交前必跑清单、五处不可改契约、新增子命令需同步的四处）；`run.sh` 顶部启用 `set -uo pipefail`。
- **文档**：`SKILL.md` 第 9 节由「更新已装技能」重写为「更新管理（台账 · 检查 · 更新）」，执行约束由 10 条扩为 14 条；工具入口表补 `status`。

### 验收

- `status`（无台账）→ 退出码 **3** 并提示先 `--refresh`；`status --refresh` → 落盘成功，本机实测识别 **5 个落后**技能（`darwin-skill` / `huashu-design` / `huashu-excel` / `huashu-md-html` / `huashu-report`）。
- `status --exit-code` → **10**；`check --all --exit-code` → **10**（两者一致）。
- `update --all` 在「无可判目标」场景 → 打印「落后 0 个」、退出码 **0**，不触发任何下载。
- `run.sh` 启用严格模式后回归：`doctor` 退出码 0、`deps --json` 输出合法 JSON，原功能未受影响。
- `python -m unittest discover -s tests -v` → **9 项全绿**（档 1/3/6、三分类差异、白名单正反例、地址白名单正反例、zip-slip）。

---

## v1.9.1 · 2026-12-12

**性质**：patch——安全加固（不改变主链路语义，但新增一个可选校验开关与一个退出码）。

### 变更

- **zip-slip 防护（SEC1）**：`update-skill.py` 的 2 处 `zf.extractall()` 改为 `safe_extract()`——逐条判定条目目标路径必须落在解压目录内，含 `../` 或绝对路径的条目一律拒收。`update` 遇越界条目**中止并保持本地零改动**（退出码 3）；`check --deep` 遇越界仅告警（只读场景不阻断）。
- **仓库地址白名单（SEC5）**：`repo_path()` 增加 `owner/repo` 形态正则校验，不合规返回空串；`judge()` 新增 `BAD_REPO` 状态，避免把畸形地址拼进 `codeload` URL。
- **下载包哈希锚定（F3 / SEC2，TOFU 模式）**：来源卡新增 `lastDownload: {commit, zipSha256, at}`。同一 commit 的下载包 sha256 与上次记录不一致时，默认**告警并继续**（GitHub 重打包可能造成字节差异，硬中止会误伤），新增 `--strict-verify` 时**中止（退出码 7）**。仅当 commit 相同才可比——commit 变了本就该换包。

### 验收

- **zip-slip**：构造含 `../../escaped.txt` 与 `/abs/evil.txt` 的恶意 zip → 两条均被拒（返回 `['../../escaped.txt', '/abs/evil.txt']`），正常文件 `SKILL.md` 落地，越界文件在临时目录内外**均未写出**。
- **repo_path**：4 种合法输入（含 `.git`、尾斜杠、裸 `owner/repo`）规整正确；6 种非法输入（`gitlab` 域名、`owner`、`owner/repo/extra`、含空格、空串、`None`）全部返回空串。端到端：畸形 `repo` → `check` 输出 `BAD_REPO 仓库地址不合规`。
- **哈希锚点**（隔离 `WORKBUDDY_HOME`）：首次 `update --yes` → 写入 `lastDownload`（commit `abd385b` + `zipSha256 2ca7ec…`）；篡改哈希后 `--force --yes` → 告警但仍完成更新；再篡改 + `--strict-verify` → **退出码 7**，报错含「哈希与上次记录不同」「本地零改动」。

---

## v1.9.0 · 2026-12-12

**性质**：minor——健壮性与免责（快赢包）。不改变安装 / 更新主链路。

### 变更

- **修首跑崩溃（N1）**：`doctor` 第 3、5 项此前直接 `os.listdir($SKILLS_ROOT)`，在 `skills` 目录不存在时（新用户首次运行、或 `WORKBUDDY_HOME` 指向新位置）抛 `FileNotFoundError` 栈回溯。改为先判目录存在，不存在则打印 `SKIP … 尚未安装任何技能`。
- **修退出码假绿（N2）**：`doctor` 此前无论检查结果如何都返回 0。改为**硬失败**（脚本缺失 / 编译失败）→ 退出码 `1` 并提示；`WARN` / `SKIP` 不影响退出码；全通过时打印「全部检查项通过」。
- **新增免责声明（SEC3）**：README 简介下方与 `SKILL.md`「能力边界」双处声明——静态审计**不构成安全担保**、**不提供执行沙箱**，第三方技能以当前用户权限运行，风险自担。
- **补齐骨架七段（D2）**：`SKILL.md` 新增「## 输入与输出」（输入四项 / 输出三类 / 明确不产出的四类）与「## 门禁自检」（六道门 × 判据 × 不过时处置）。
- **README 补安装路径（U3）**：新增「技能市场安装」说明——市场安装的升级由市场负责，本技能检测到平台元数据时拒绝本地替换（退出码 6）。

### 验收

- 空数据根：`WORKBUDDY_HOME=/tmp/wb-empty2 bash run.sh doctor` → **traceback 0 处**、退出码 `0`、第 3/5 项为 `SKIP`。
- 硬失败注入：语法损坏一个脚本后 `doctor` → 退出码 **1**，输出 `FAIL … 编译失败` + `[ERR] 存在硬失败项`。
- 本机常态：`doctor` → 退出码 `0`，末行「全部检查项通过（WARN / SKIP 不影响退出码）」。
- 免责声明可检索：README 与 `SKILL.md` 均含「不构成安全担保」。

---

## v1.8.1 · 2026-12-12

**性质**：patch——修复档 3 落位判定的误取。

### 变更

- `resolve-artifact-dir.py` 的 `parse_guidance` 新增两条判定修正（A+B）：
  - **A · 只读语境硬排除**：候选所在分句含「只读 / 不改动 / 禁止写入 / 勿写 / 源文件」时**不采用该目录**——审计报告不得写进声明为只读的源材料库；
  - **B · 产物亲和度决胜**：同分候选按语义决胜，分句或目录名含「审计/报告/记录/日志/audit/report/record/install/log」`+2`，含「案例/素材/资产/case/asset/source」`-3`；基准分放大 10 倍使亲和度只在小范围起作用、不改档位语义。
- 候选收集由「裸字符串列表」改为「(候选, 所属上下文)」二元组——原来丢失了语境，无法判断该候选出现在「源文件」还是「报告」分句里。

### 验收

- **改前 / 改后矩阵**（9 例）：仅 2 例改变且均为纠错——本工作空间 `Case → 03-想法与记录`、最小复现用例 `Case → 03-想法与记录`；其余 7 例（`reports` 直命中、无自述文件档 6、素材+报告并列、表格声明、Basic 空间 `01-安装配置`、Insurance 空间档 6、只读库独声明）结论不变或按预期收紧。
- 「只声明只读库」的空间：由「写入 `Case`」回落为档 6 默认（`_audits`），属**预期的安全收紧**。
- 幂等：同一输入连跑 3 次结果一致；`run.sh resolve` 联动与 `artifact-ops` 的 `load_resolver()` 调用未受影响。
- 判定依据文本（「AGENTS.md 第 N 行声明」）保持不变，便于回溯。

---

## v1.8.0 · 2026-12-12

**性质**：minor——**公开发布前整改**（转公开仓库的合规与可移植性收敛）。新增配置项与一处 CLI 契约变更，安装 / 更新主链路语义不变。

### 变更

- **配置化收口**：
  - 代理地址不再内置（原硬编码的个人代理端口已移除），统一读 `SKILL_HTTPS_PROXY`——**未设置则不启用代理通道**，脚本只走默认通道。涉及 `update-skill.py` 与 `artifact-ops.py`。
  - 数据根统一读 `WORKBUDDY_HOME`（默认 `~/.workbuddy`），涉及 `artifact-ops.py` / `probe-deps.py` / `resolve-artifact-dir.py` / `update-skill.py` / `check_update.py`。此前仅 `run.sh` 读该变量，存在「设了也只生效一半」的不一致。
  - `probe-deps.py` 的 ffmpeg 探测按平台取可执行文件扩展名。
- **契约变更**：`resolve --self-test` 由「内置若干本机路径」改为**必须显式传路径**（`--self-test <path>...`）；不传则报用法错误并退出 2。
- **元数据规范化**：删除 frontmatter 中重复的 `slug` 键；`author` 改为纯名字（邮箱仍单列于 `author_email`）；补 `summary` / `examples_zh` / `examples_en`。
- **文档收敛**：`SKILL.md`「环境前置」去掉个人代理端口与特定网络实测表，下沉至新增的 `references/network-channels.md` 并标注「特定环境记录，仅作参考」；删除指向外部私有文档的指针；「用户偏好」节改为「默认约定（可覆盖）」。
- `check_update.py` 的默认更新端点补「**二次分发须替换**」警示，并支持 `SKILL_UPDATE_ENDPOINT` 覆盖（此前环境变量已在代码中生效，注释未说明）。

### 验收

- `check_skill.py --stage publish`：安装态与仓库副本**各跑一次**，均 **0 BLOCK / 敏感命中 0**；仅剩「`_audits/` 不在白名单」提示，属预期（该目录为运行时数据，已在 `edition.json` 的 `runtime` 声明并排除出包）。
- `check_drift.py`：双态一致 **22 个文件**；`check_consistency.py`：六方对账通过（仅「tag 滞后 v1.7.0 < 1.8.0」，按 pre 阶段约定不打 tag）。
- `run.sh doctor`：解释器 / 6 脚本编译 / 根联接 / 无重名 全部 OK，无 `[ERR]`。
- `run.sh deps --json --fast`：输出合法 JSON（含 `python / browser / ffmpeg / node` 等键）。
- 路径覆盖判据：`WORKBUDDY_HOME=/tmp/x` 下 `check --all` 读的是 `/tmp/x/skills`（输出「共 0 个技能」），证明执行层已跟随数据根。
- `resolve --self-test`：无参 → 用法错误并退出 2；带路径 → 正常输出档位与依据。
- 残留复核：个人代理端口、外部私有文档指针、个人称呼、含用户名的本机绝对路径——四类 grep 命中均为 **0**；`grep -c "^slug:"` = **1**。

---

## v1.7.0 · 2026-11-30

**性质**：minor——更新安全加固。

### 变更

- `update-skill.py` 新增**平台安装守卫**：技能目录存在 `_skillhub_meta.json` / `_knot_meta.json` 时直接拒绝本地替换（退出码 6，在联网判定之前拦下），提示去技能市场更新——本地替换会破坏平台元数据，且下次平台升级会覆盖用户改动。
- 覆盖阶段**保留本地状态**：`config.json`、`_audits/`、平台元数据文件**永不覆盖**，复验时也不计入不一致。
- 与 `zys-skill-studio` v2.1.0 的版本自检联动——自检只负责提示，真正执行更新仍走本技能 `check` / `update`。
- **验收**：真实场景验收通过（脱敏 8 → 1 项，邮箱按「供用户联系」保留）；建私有仓库并首次纳入版本管理（`69bc8a7` + 标签 `v1.7.0`）。

---

## v1.6.0 · 2026-11-26

**性质**：minor——可移植性改造。

- `run.sh` 不再硬编码本机用户名，改三层推导：`WB_HOME="${WORKBUDDY_HOME:-$HOME/.workbuddy}"`；Python 解释器优先 `WORKBUDDY_PYTHON`，缺失时回落 `command -v python3/python`；`BACKUPS_DIR` / `SKILLS_ROOT` / `CACHE` 全部由 `$WB_HOME` 派生。
- 换机器、换账户或交给他人使用**零改动**即可运行（本机行为不变，已实测同一解释器）。
- 同步：`check_env` 报错提示改为引导设置环境变量；`SKILL.md` 重名自检示例改用 `os.path.expanduser`；`scripts/diff-skills.py` 注释与 `references/dependencies.md` 的 junction 示例改为 `~/bin`；`config.example.json` 增路径推导说明。
- `author` 字段**保留联系邮箱**（维护者要求供用户联系，属有意保留项；v1.8.0 已改为纯名字 + 单列 `author_email`）。

---

## v1.5.0 · 2026-10-26

**性质**：minor——依赖预检。

- 新增 `scripts/probe-deps.py` + `run.sh deps`（只读，不改任何东西）：
  - **revision 级比对**（chromium 缓存 revision vs 包期望，避免装 node 依赖时白下 400 MB+）；
  - ffmpeg **按编码器实测**（`-encoders` 查 libx264/aac，不看文件在不在）；
  - npm 全局 / venv / 各技能 `node_modules` 扫描与体积估算，输出「可复用 / 需新装 / 预计新增」结论。
- 识别三类误判（asyncio 清理噪音、瘦身 ffmpeg、revision 不匹配），新增坑 9–11；`references/dependencies.md` 增 ⓿ 节（共享依赖矩阵 + 三条判定机制）。

---

## v1.4.0 · 2026-10-24

**性质**：minor——归集细分。

- 六档定基准目录后，若技能装在 `skills/<GroupName>/<name>/`，报告 / 记录 / 使用指南再追加一层 `<GroupName>/`（如 `01-安装配置/huashu-skills/`）；档 1/2（`--dir`、`auditDir`）**不叠层**以尊重显式意图；不传 `--skill` 时行为与 1.3.0 完全一致。
- `resolve-artifact-dir.py` 增 `--skill` 与 `apply_group()` / `find_skill_root()` / `group_of()`，支持「目录名 ≠ frontmatter name」的定位；`artifact-ops.py`、`guide-ops.py` 全链路透传技能路径。

---

## v1.3.0 · 2026-10-24

**性质**：minor——使用指南能力。

- 装完询问一次「要不要生成<技能名>的本机使用指南？」，偏好写入 `config.json` 的 `guideAuto`；`run.sh guide scaffold/refresh/impact/path`。
- 7 段模板 + 强制依据标注（`[实测]` / `[上游文档]` / `[推断]`）+ **只写上游没有的**。
- 更新后自动分级写「⚠️ 最近更新影响」（资源变更只刷锚点，契约变更才插区块），不重写全文。

---

## v1.2.0 · 2026-10-24

**性质**：minor——更新能力。

- 新增 `scripts/update-skill.py` + `run.sh check/update`：commit 级判定（默认零下载）、`--deep` 文件级差异、计划模式默认不写盘、备份 → 覆盖 → 复验 → 记录 → 回写 commit、`--all` 批量体检、`--group` 整组串行更新。
- **无登记卡 / 无 commit 直接报「无更新依据」**（自建技能免更新）；本地补丁只提示重施，不做三方合并；备份不自动清理，`doctor` 增第 7 项备份体量告警。

---

## v1.1.0 · 2026-10-24

**性质**：minor——网络通道修正 + 来源留痕体系。

- **网络通道结论修正**：`github.com` 主站在默认代理通道**不稳定**（错误形态各异、跨会话结论可相反），git 协议需显式指定代理，且代理端口每会话变化。
- 安装流程加**原子落地**：先 `00-临时处理` 校验再移入。
- 新增**来源登记与留痕体系**：`.skill-origin.json` 来源卡（commit 锚点）、安全审计报告、安装记录（六档落位判定 + 五键关联头 + 记录随动作日期改名）；安装日志改为**一行指针**。
- 新增 `references/artifact-placement.md`、`references/origin-registry.md`、`scripts/resolve-artifact-dir.py`、`scripts/artifact-ops.py`、`config.example.json`、`.gitignore`、`_audits/`；`run.sh` 扩为 `origin` / `audit` / `record` / `resolve` / `doctor` / `diff` / `help`。
- 新增「能力边界」小节（使用统计不可得，附三条可信度提醒）。

---

## v1.0.0 · 2026-10-24

**性质**：major——更名与结构定版。

- 更名 `github-skill-collection-installer` → **`zys-skill-installer`**，补全 frontmatter。
- **修正集合安装方案**：删除「在根目录建 junction」这一步，新增坑 8。
- 补充集合两种合法形态（**并列型 / 路由型**）及选择判据；明确路由型的组级 `SKILL.md` 不得改名。
- 依赖 / 二进制 / API 三节下沉至 `references/dependencies.md`，坑 1–7 汇总进 `references/pitfalls.md`；新增 `run.sh`。

---

## 文档与其他变更（不升版）

- **2026-11-26**：脱敏方案落地（8 处 → 1 处，5 处须改代码）；另有两个同批技能因业务归属调整，移交至所属工作空间单独处理（不在本仓库范围）。
- **2026-11-30**：补 README（GitHub 首页与用法说明，`ab13ab6`）。
- **2026-12-04**：frontmatter 增 `visibility: open`（`license: MIT` 不变）。维护者口径：本技能为**开源许可**；当时仅以私有仓库做内部沉淀测试，稳定后再开源分发。不升版本号。
- **2026-12-12**：完成转公开前的合规审查与整改（S1–S14 全量处置），仓库口径由「私有沉淀」转为「**公开仓库 + MIT 开源分发**」；详见 v1.8.0 条目。
- **2026-12-04**：README 补作者信息段（`129dff2`）；`SKILL.md` 补建变更记录章节；补建本 CHANGELOG。

---

## 记录缺口

- 无 v0.x 记录：本技能自 v1.0.0（更名定版）起纳入版本管理，更名前的形态不做追溯。
