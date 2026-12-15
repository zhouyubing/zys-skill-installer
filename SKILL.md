---
name: zys-skill-installer
description: |
  从 GitHub 安装 Agent Skills 到当前客户端技能目录（WorkBuddy 为 ~/.workbuddy/skills）的标准化工作流。
  覆盖：仓库侦察、codeload 下载、静态安全审计（P0/P1/P2）、运行时依赖核查、
  外部二进制与外部 API 兼容性判定、单一技能直装、多子技能集合的「归集目录」安装、
  已装技能的上游同步更新、完整卸载回退。
  触发词：安装技能 / 安装 skill / install skill / 安装这个技能 / 安装这组技能 /
  install github skill / 从 github 装技能 / 归集技能文件夹 / 装某个外部命令行工具 / 更新已装技能。
  当用户给出 github.com 的 skill 仓库链接并要求安装时使用。
display_name: 技能安装助手
displayName: 技能安装助手
description_zh: 技能安装助手：从GitHub安装、审计、更新与卸载Agent Skills的全流程助手：仓库侦察、codeload下载、安全审计分级、依赖核查、集合归集安装、上游同步与完整回退。
description_en: Install, audit, update and cleanly uninstall Agent Skills from GitHub into the current client's skills directory (e.g. ~/.workbuddy/skills on WorkBuddy), including collection grouping, dependency verification and rollback.
display_name_en: ZYS Skill Installer
slug: zys-skill-installer
version: 1.12.1
author: 周永三
author_email: izhouyongsan@agent.qq.com
author_url: https://zhouyongsan.cn
category: 开发工具
tags: [skill-install, github, security-audit, provenance, junction, windows, uninstall]
license: MIT
visibility: open            # 开源许可（MIT）+ 公开仓库分发
summary: 把 GitHub 上的 Agent Skill 装进 skills 目录的标准化流程工具：仓库侦察、codeload 下载、P0/P1/P2 静态审计、依赖预检、单技能与集合归位、来源留痕、commit 级更新与完整卸载。
examples_zh:
  - 帮我装一下 github.com/owner/repo 这个技能，先审一下安不安全
  - 我装的技能哪些落后上游了，只检查不要动
  - 这组技能一起装，装到一个归集文件夹里
examples_en:
  - Install the skill from github.com/owner/repo, but audit it first
  - Which of my installed skills are behind upstream? Check only.
  - Install this whole skill collection into one grouped folder
agent_created: true
---

# 技能安装助手（ZYS Skill Installer）

把 GitHub 上的 Agent Skills（单技能或含多个子技能的集合）安全装进
当前客户端的**技能根**（WorkBuddy 即 `~/.workbuddy/skills/`；实值用 `bash run.sh paths` 打印）。核心原则：**先审计、后安装；集合归集，但不在根目录建联接**。

> **路径占位约定**：本文与 `references/` 里的 `<技能根>`、`<数据根>` 均为占位符——**以 `bash run.sh paths` 输出的
> `SKILLS_ROOT` / `WB_HOME` 为准**。不要手写 `~/.workbuddy/…`（非 WorkBuddy 宿主上那是另一个客户端的目录树）。

## 何时使用

- 用户给出 `https://github.com/<owner>/<repo>` 并要求「安装 / 安装这个技能 / 安装这组技能」。
- 仓库可能含 1 个或多个子技能（每个子技能是一个含 `SKILL.md` 的目录）。
- 已装技能的上游更新、完整卸载回退、外部 CLI 工具落位、外部 API 能否复用本机 Key。

## 环境前置（通用约束）

> 域名 × 通道的实测表、代理端口漂移现象、safe-delete 行为等**特定环境记录**见
> `@references/network-channels.md`——那是某次实测的快照，**仅作参考，不可当作当前事实**。

1. **GitHub 要分域名看通道，不存在「整体通 / 不通」**：主站（`github.com`）与包域名
   （`codeload` / `raw` / `api`）的可用性经常不一致——「下得了包」和「clone 得动」是两件事。
   故**装技能一律走 `codeload` ZIP，不用 `git clone`**。
2. **代理只在显式配置时启用**：本技能不做隐式代理切换。需要走代理时设
   `SKILL_HTTPS_PROXY=http://<host>:<port>`——脚本在默认通道失败后才会追加一次代理尝试；
   未设置则只走默认通道。手工命令同理：`HTTPS_PROXY=<你的代理> git ls-remote <repo> refs/heads/<branch>`。
3. **结论有时效**：同一台机相隔 20 分钟，两个会话对 `git ls-remote` 的结论可以相反。
   **git 能不能用必须当场探测，禁止引用他人或上一轮的结论**；通道判定**串行 + 单目标 + 重复 3–5 次**，
   **禁止并发批量测**（并发会成批失败并彻底误导判断）。
4. **`Read` 与 Git Bash 的路径语义不同**（`/tmp` 不是 Windows 临时目录）→ 用 `pwd -W`
   取 Windows 路径再 Read。
5. **删除受平台 safe-delete 约束**：`rm -rf` / `Remove-Item` 对非空目录与目录联接会被拦 →
   用 Python `shutil.move` 移入回收目录，或 `os.rmdir` 只删联接本身（不动被指向的真实目录）。
6. **解释器按 `WORKBUDDY_PYTHON` → 托管 venv → `python3` → `python` 逐级回落**。
   `python` 命令通常**能解析**、只是缺依赖，故表述为「须指定解释器」，不要说成「没有 python」。
7. **技能根与数据根：自我定位优先，不绑死任何客户端**。本技能可能被装进不同 Agent 客户端的技能目录
   （WorkBuddy 的 `~/.workbuddy/skills`、其他客户端的 `.agents/skills` 等）。`scripts/_paths.py` 是唯一推导来源，
   优先级为：`SKILLS_ROOT` 环境变量 → `SKILL_HOME` / `WORKBUDDY_HOME`（其下 `skills/`）→
   **自我定位**（本技能所在目录的父目录；归集型 `skills/<group>/<name>/` 再上溯一层）→ 回落 `~/.workbuddy/skills`。
   数据根（备份 / 台账 / 更新缓存）与技能根同源，两者不会指向不同客户端。
   **不要**在脚本里写死 `~/.workbuddy`——那会让工具在其他客户端上管理错目录。

> 懒人入口：本技能的 `run.sh` 已封装解释器与自检，见文末。

## 标准流程

### 1. 侦察仓库

`WebFetch` 仓库主页，确认：默认分支（main/master）、顶层结构、子技能数量、
是否含 `scripts/` 等可执行代码、是否需要 API Key。

**结构清点铁律（来自真实事故，详见 `references/pitfalls.md` 坑 4）**

```bash
ls -la                                   # 先看顶层全貌（含所有根级文件）
find . -type f | sed 's|^\./||' | sort   # 以 . 为根，绝不漏
```

- **禁止用 `ls -d */` 推断包根目录**（它只匹配目录，会漏掉根级 `SKILL.md`）。
- 命令报「文件不存在」时，**先怀疑自己路径写错**；凡以「某文件不存在」为前提的关键结论，必须二次确认。
- **禁止用自建文件覆盖上游同名文件**；确需本机适配只能追加，`name` 须与上游一致。

### 2. 下载并解压（codeload）

```bash
AUD="<当前工作空间>/00-临时处理/skill-audit-<repo>-$(date +%Y%m%d-%H%M)"
mkdir -p "$AUD" && cd "$AUD"
curl -sL -o skill.zip "https://codeload.github.com/<owner>/<repo>/zip/refs/heads/<branch>"
wc -c skill.zip
python -c "import zipfile; z=zipfile.ZipFile('skill.zip'); z.extractall('.'); print('entries', len(z.namelist()))"
```

临时区必须在**当前工作空间的 `00-临时处理/`**（不是 `/tmp`）：既符合空间落盘规则，
也让第 5 步「校验后整体移入」的路径关系清晰、可回查。

大文件（>30MB）走 `curl -C -` 断点续传，**不要用 `--retry -o`**（会截断已下进度，见坑 7）。

### 3. 静态安全审计（外部仓库必做）

对全部文件（重点 `.md`，以及任何 `.js/.py/.sh/.html/.css`）grep 四类，逐项判误报：

| 类别 | 关键词（节选） |
| --- | --- |
| 命令执行 | `curl`/`wget` 管道 `bash`、`eval(`、`exec(`、`system(`、`subprocess`、`os.system`、`popen`、`rm -rf`、`chmod +x`、`sudo` |
| 网络外送 | `fetch(`、`XMLHttpRequest`、`sendBeacon`、`axios`、`requests.(get\|post)`、`urllib`、`httpx`、`node-fetch` |
| 凭据/密钥 | `api_key`、`secret`、`token`、`password`、`.env`、`private_key`、`sk-[A-Za-z0-9]`、`Bearer ` |
| 破坏/提权/隐藏 | `rm -rf`、`unlink`、`shutil.rmtree`、`.ssh`、`.aws`、`nohup`、`2>/dev/null`、`base64 -d`、`atob(` |

**评级口径**：**P0** 高危 → 强烈劝阻、停止安装；**P1** 需确认 → 列明影响面、等用户拍板；
**P2** 安全 → 直接装。

> 局限：grep 只覆盖已知形态。**含真实 JS/HTML 时必须逐文件 Read**，确认无外送、无 eval、无隐藏行为。

### 4. 依赖与兼容性核查（含脚本的技能必做）

**第一步先跑只读预检**（不改任何东西，20 秒内出结论）：

```bash
bash run.sh deps --skill <目标技能>     # 加 --fast 跳过浏览器真实启动；--json 供程序读
```

它回答四个问题：**哪些依赖能复用 / 哪些要新装 / 预计新增多少体积 / 有没有版本打架风险**。
核心是 **revision 级比对**——不看「浏览器装没装」，看缓存里的 chromium revision 是否等于包期望值；
不一致会在装 node 依赖时白下 400MB+。三条易错点见 `pitfalls.md` 坑 9–11
（asyncio 清理噪音误判能力不可用 / 瘦身 ffmpeg 冒充通用 / revision 不匹配）。

审计通过 ≠ 能跑。四类核查、外部二进制落位、外部 API 密钥复用判定，
全部见 **`references/dependencies.md`**，其中三条硬要求先记住：

- 依赖缺口写进**依赖状态表**（逐项 ✅/❌ + 影响面），不许只说「已安装完成」。
- 冒烟测试 ≠ 端到端：必须用**真实样本**跑通上游主链路（只 `-v` 必漏）。
- 外部 API 用**零成本端点探测**判定兼容性，不要先真调一次。

### 5. 安装策略

**原子落地（两种策略都适用）**：先在 `<当前工作空间>/00-临时处理/skill-audit-<repo>-<时间戳>/`
完成下载、解压、审计、校验，**通过后再整体移入** `<技能根>/`。
不要直接往目标目录里写——目录监听会看到「目录已存在但 `SKILL.md` 未就位」的中间态，技能面板闪现空条目。

**单一独立技能** → 直接复制到 `<技能根>/<skill-name>/`。

**多子技能集合** → **归集目录方案**：

1. 建归集文件夹：`<技能根>/<GroupName>/`（如 `baoyu-skills`、`Career-Skills-Factory`）。
2. 用 Python `shutil.copytree` 把每个子技能目录（含 `SKILL.md`）复制进去。
   - 根级 `SKILL.md`（工厂/总控类）需「包一层」：`GroupName/<name>/SKILL.md` + 其 `references/`。
   - 跳过重复子集（如 `examples/` 是某套件的子集）。
3. **到此为止——绝不在 skills 根目录为子技能建 junction / 符号链接。**

**先定形态：集合有两种合法结构，二选一，不要混用**

| 形态 | 结构特征 | 注册结果 | 适用判据 |
| --- | --- | --- | --- |
| **并列型** | 归集目录**无**组级 `SKILL.md` | 每个子技能各自注册，用户按名点名 | 子技能彼此独立、名字自带辨识度、用户会直接点 `/技能名` |
| **路由型** | 归集目录**有**组级 `SKILL.md`（含模块决策表），子模块**无 frontmatter** | **只注册一个入口**，子模块作为文档按需 `Read` | 子模块同属一个产品/品牌，用户不该关心内部路由 |

判据一句话：**用户需要「点菜」用并列型，只需要「报需求」用路由型。**

路由型实例（`ima-skills/`，来自 SkillHub）：对外名「腾讯ima」，组级 `SKILL.md` 用模块决策表
把意图路由到 `notes/SKILL.md` 或 `knowledge-base/SKILL.md`；两个子模块**没有 frontmatter**，
是纯模块文档，本就**不该**被注册成技能。

⚠️ **不要把路由型误当缺陷去「修」**：把组级 `SKILL.md` 改名成 `README.md` 会让路由失效，
并把两个无 frontmatter 的模块文档暴露成技能（面板多出 `notes`、`knowledge-base` 两条噪音）。
路由型的固有代价——子模块不能单独启停、不能被 `/子模块名` 直调——**正是它换取「用户只需记一个名字」的代价**，属设计取舍。

> **为什么不能建联接（坑 8，2026-10-24 实证）**：客户端 `scanSkillsDirectory` 会**递归最多 5 层**，
> 并把 junction 当目录跟随。根目录建了 junction 后，同一技能被两条路径各发现一次
> （`skills\<name>\SKILL.md` 与 `skills\<group>\<name>\SKILL.md`），且去重只按 `filePath`、
> 按 name 去重时对同批次放行 → **面板出现重复卡片**。
> 归集目录本身就能被递归发现，`name` 取自 frontmatter，与目录名无关，联接毫无必要。
> 曾为 49 个联接付出 49 张重复卡片的代价，全部删除后恢复单条。

**归集目录命名（坑 1）**：Windows 路径大小写不敏感，归集名不得与任一子技能名
「大小写不敏感相等」（如 `career-skill-factory` vs `Career-Skills-Factory` 会被视为同一路径）。

### 6. 校验

```bash
# a) 结构可达：每个子技能经归集目录可读到 SKILL.md
for d in <技能根>/<GroupName>/*/; do [ -f "$d/SKILL.md" ] && echo "OK $(basename $d)" || echo "FAIL $d"; done

# b) 无重复注册：同一 name 只应有一条
python -c "import json,collections,os;d=json.load(open(os.path.expanduser('<数据根>/.skill-list-cache.json'),encoding='utf-8'));c=collections.Counter(r['name'] for r in d['results']);print([k for k,v in c.items() if v>1] or '无重名')"
```

### 7. 留痕与清理（装完必做，缺一即视为未完成）

**同一件事只写一处，别处放指针。** 四份产物分工：

| 产物 | 位置 | 写什么 | 命令 |
| --- | --- | --- | --- |
| **来源登记卡** | `<目标技能>/.skill-origin.json`（与目标 `SKILL.md` 同级） | 仓库 / 分支 / **commit** / 安装时刻 / 文件数 / SHA256 | `run.sh origin --skill <名> --repo <url>` |
| **安全审计报告** | 按 1–6 档判定（见 `references/artifact-placement.md`） | P0/P1/P2、四类命中、依赖状态表 | `run.sh audit --skill <名> --verdict P2` |
| **安装记录** | **与审计报告同目录**，同名不同缀 | 每次 install / update / uninstall 追加一条 | `run.sh record --skill <名> --action install` |
| **时间线指针** | `<数据根>/memory/YYYY-MM-DD.md` | **一行**：动作 + commit + 报告路径 | 手写 |

> **归集型技能会多一层组名子目录**：技能位于 `skills/<Group>/<name>` 时，报告与记录落到
> `<基准目录>/<Group>/`（如 `01-安装配置/huashu-skills/`）；单一技能不建这一层。
> 档 1（`--dir`）/ 档 2（`config.json auditDir`）**不叠层**——显式意图优先。

- **归集细分（v1.4.0）**：技能装在 `skills/<GroupName>/<name>/` 时，报告与记录自动落到
  `<基准目录>/<GroupName>/`（如 `01-安装配置/huashu-skills/`）——**镜像磁盘的归集结构**。
  单一技能（`skills/<name>/`）不受影响；`--dir` 与 `config.json auditDir` 显式指定时不叠层。
  实现见 `resolve-artifact-dir.py` 的 `apply_group()`，`--skill` 传技能名或绝对路径均可。

- **日志只写一行指针，不抄正文**：日志 30 天后要蒸馏进 `MEMORY.md` 并删旧文件，
  机器字段（commit / SHA256）放进去会被压掉；真实数据在登记卡与报告里。
- 报告与记录首行固定写**五个关联键**（目标技能 / 路径 / commit / 落位依据 / 发起空间）——
  报告与目标技能分处两地，没有这行就无法互查。
- 档 3 读自述文件时严格按客户端优先级：**`CODEBUDDY.md` > `.codebuddy/CODEBUDDY.md` > `AGENTS.md` > `README.md`**，
  **互斥、只读命中的第一份**（前者存在则后者被完全遮蔽，跨文件合并会落进用户没在遵循的目录）。
- `_audits/` 属本机产物：开源 / 上架时的**脱敏与排除统一由 `zys-skill-studio` 承担**，
  本技能不重复把关（`.gitignore` 仅作兜底）。
- 清理临时区：`shutil.rmtree('<工作空间>/00-临时处理/skill-audit-…')`，**确认已整体移入 skills 之后**再删。

#### 7.1 使用指南（需求「装完会用」）

安装收尾时**询问一次**：**「要不要生成<技能名>的本机使用指南？」**

- 用户回答后把偏好写入 `config.json` 的 `guideAuto`（`true` 自动生成 / `false` 从不 / `null` 每次问），**之后不再重复问**；
- 生成：`run.sh guide scaffold --skill <名>` → `<skill>-使用指南-<YYYYMMDD>.md`，与审计报告同目录；
- 结构与依据标注见 `references/usage-guide.md`（7 段、≤120 行、每条标 `[实测]/[上游文档]/[推断]`）；
- **只写上游没有的**（本机依赖现状、如何触发、已知坑、平台限制），上游已有的一律给指针；
- 集合型/路由型只给**面板可见的入口**生成，不给子模块逐个生成。

## 运维流程

### 8. 卸载（先体检，再动手）

**删文件 ≠ 撤销授权**：涉及云账号授权（OAuth / access_token）的技能，本地删文件不会让服务端授权失效。

**分两档，默认只做第一档：**

| 档 | 动作 | 说明 |
| --- | --- | --- |
| **A · 卸载前体检（默认）** | `bash $R precheck --skill <名>` | **只读**：列出「面板卸载会漏掉什么」，给出可复制步骤；不删、不移、不改 |
| B · 执行卸载 | 技能面板「卸载」，或手工移入 `_recycle/` | 删除入口**交给面板**——本技能只负责告诉你漏了什么 |

```bash
bash $R precheck --skill <名>          # 只读体检（先跑这个）
bash $R precheck --skill <名> --json   # 程序可读，便于归档
```

**为什么本技能不提供卸载命令**：面板已覆盖「删目录」这一动作，再造一个删除入口，误删与删错归集目录的风险大于收益。
真正的盲区在两处——**删不干净**（服务端授权、目录外配置）与**删不可回退**——这两点用「只读体检 + 手工移入 `_recycle/`」即可覆盖，无需一条能删文件的命令。

**体检报告怎么读**：

| 段 | 含义 | 处置 |
| --- | --- | --- |
| ② 服务端授权 | 代码里有 `logout` / OAuth / token 痕迹 | **先撤销授权再卸载**，并用 `get-user-info` 复核应返回未登录 |
| ③ `[专属]` | 与本技能同名或同组的家目录数据 | 卸载后可一并清理 |
| ③ `[依赖]` | 该技能依赖的**外部工具**目录（如 `~/.codex`） | **不要清**，此处仅提示依赖关系 |
| ④ 留痕 | 卸载记录 | 补一条 `record --action uninstall` |

**B 档执行步骤（体检给出后，人工确认再动手）**

1. **先列清单给用户确认**（涉授权撤销，属对外动作）；
2. **优先走技能自带 `uninstall.sh`**（内部调 `logout` 撤销服务端授权，是官方路径）；
3. **独立复核**，不要只信脚本自报：`node <cli> logout` / `get-user-info` 应返回 `code:-103` 未登录；
4. 技能目录与配置目录一并 `shutil.move` 到 `<数据根>/_recycle/<name>_<时间戳>/`；
5. 残留核查：技能库、`~/.<name>` 旧版目录、旧版全局命令、工作区临时产物。

> 审计报告与安装记录**不随技能移动**（留痕应留存）；只需把它们的路径登记进 `_recycle` 清单。
> 卸载动作本身用 `run.sh record --action uninstall` 追加一条，保证时间线完整。

坑 5（脚本误报撤销失败）与坑 6（清理自动生成目录误删 `config.json` 导致授权失效）见 `references/pitfalls.md`。

### 9. 更新管理（台账 · 检查 · 更新）

**铁律：只更已装的、绝不覆盖用户自定义配置。**

分三层：**看全局（status）→ 判单个（check）→ 改文件（update）**。

```bash
R=<技能根>/zys-skill-installer/run.sh

# ① 台账：全量版本状态一屏看完
bash $R status --refresh                    # 联网体检并落盘（首次必须先跑）
bash $R status                              # 读上次台账，零网络、秒出
bash $R status --json --exit-code           # 机器可读；有落后→10，上游不可达→11

# ② 检查：只读，零写盘
bash $R check  --skill <名>                 # 单技能：commit 级，零下载
bash $R check  --all [--exit-code]          # 批量体检：只报告哪些落后
bash $R check  --skill <名> --deep          # 深度：下载后给文件级差异

# ③ 更新：默认计划模式，加 --yes 才落盘
bash $R update --skill <名>                 # 打印覆盖/新增/本地独有，不写盘
bash $R update --skill <名> --yes           # 备份 → 覆盖 → 复验 → 记录 → 回写 commit
bash $R update --all --yes                  # 批量更新所有落后（串行 + 汇总）
bash $R update --group <GroupName> --yes    # 整组逐个更新 + 汇总表
```

**台账（status）说明**：落盘于 `<数据根>/.skill-update-status.json`，记录每个可判技能的
本地 commit / 上游 commit / 状态 / 检查时刻。`--refresh` 才联网，其余时候零请求——
这是"管理"与"逐条敲命令"的差别：**先看全局，再决定动谁**。

**十四条执行约束（已固化进脚本，不必每次人工重复判断）**

| # | 约束 |
| --- | --- |
| 1 | 默认 **commit 级**判定；`--deep` 才下载做文件级比对 |
| 2 | 无登记卡 / 无 commit / 上游不可达 → **报「无更新依据」并停止**，绝不猜仓库（自建技能即属此类） |
| 3 | 本地有补丁或 `local_only` → **覆盖 + 打印补丁清单要求重施**，不做三方合并 |
| 4 | 备份到 `<数据根>/backups/<repo>-<时间戳>/`，**不自动清理**；`doctor` 超 10 份告警 |
| 5 | `--force` 允许 commit 相同也重下（怀疑本地被改坏时） |
| 6 | 批量更新（`--all` / `--group`）**串行**逐个 + 汇总表（已更新 / 已最新 / 无来源 / 失败） |
| 7 | **不改 `version`**（尊重上游），只记「旧 commit → 新 commit」 |
| 8 | 下载 / 解压失败 **零改动**；备份不成功即中止 |
| 9 | 下载先走默认通道；仅当设置了 `SKILL_HTTPS_PROXY` 才追加一次代理尝试，均失败即停 |
| 10 | `check` / `status` 无 `--refresh` 时只读；`update` 未加 `--yes` 只出计划 |
| 11 | **下载包哈希锚定**（TOFU）：同一 commit 的 zip sha256 与上次记录不同 → 默认**告警并继续**，`--strict-verify` 下**中止（退出码 7）**；仅当 commit 相同时才可比 |
| 12 | **zip-slip 防护**：解压逐条校验目标路径必须落在临时目录内，越界条目一律拒绝（`update` 遇越界直接中止，`check --deep` 仅告警） |
| 13 | **退出码可供脚本判定**：`check` / `status` 加 `--exit-code` → 有落后 `10`、上游不可达 `11`；不加则恒 `0`（人读场景） |
| 14 | **台账只落数据根、不进仓库**：`status` 写入 `<数据根>/.skill-update-status.json`，无台账时读档报错并提示先 `--refresh`（退出码 3） |

**脚本未覆盖、必须人工核查的三件事**

1. **技能目录外的配置**（`~/.baoyu-skills/<skill>/EXTEND.md`、`~/.baoyu-skills/.env`、
   各技能 `_user_meta.json`）：更新前后取 `md5sum` 对比，确认零改动；
2. **配置路径是否被上游改掉**：`grep` 新版脚本里的配置目录字面量，与备份版比对——
   上游改路径会让用户配置**静默失效**，这是最隐蔽的坑；
3. **集合差集**：列出「仓库有但本机未安装」的技能，供用户决定是否补装。

**更新后自动写影响摘要**：若已存在使用指南，`update --yes` 会调用
`guide impact` —— 仅资源/文档变更时只刷锚点 + 一行「用法不变」；含 `SKILL.md` / `scripts/` 时
在指南正文插入「⚠️ 最近更新影响」（≤5 条）。**不重写全文**，需要重建时用 `guide refresh --rewrite`。

**要不要跟的判断**：`BEHIND` 不等于必须更新。上游大改、或本地补丁较多时，先 `--deep` 看差异再决定。
逐文件比对也可单独跑 `bash $R diff --local <本地> --repo <上游>`。
锚点取法与三种落地路线的取舍见 `references/origin-registry.md`。

## 输入与输出

| 类型 | 内容 |
| --- | --- |
| **输入** | ① GitHub 仓库地址（`https://github.com/<owner>/<repo>` 或 `owner/repo`）；② 技能名（可选，集合内定位用）；③ 分支（默认 `main`）；④ 审计判定级别（`P0` / `P1` / `P2`）；⑤ 当前工作空间路径（决定报告落位，见 `resolve`） |
| **输出 · 安装** | 技能落到 `skills/<name>/` 或 `skills/<Group>/<name>/`；来源登记卡 `.skill-origin.json`（commit 锚点 + 文件数 + sha256）；安全审计报告；安装记录（三者路径由六档判定决定） |
| **输出 · 运维** | 检查结果（状态 + 本地/上游 commit 对比）；更新计划或更新结果 + 备份路径；使用指南；卸载清单 |
| **不产出** | 使用次数、调用历史、成功率、触发方式——客户端无技能级埋点（见「能力边界」），任何此类需求当场否掉 |

## 门禁自检（每步不过不进下一步）

| 门 | 判据 | 不过时的处置 |
| --- | --- | --- |
| 结构清点 | `find . -type f` 全量、包根确定 | 重做清点；**禁止**用 `ls -d */` 推断 |
| 安全审计 | 四类扫描完成，给出 P0 / P1 / P2 | P0 → 停止安装；P1 → 列影响面等拍板 |
| 依赖核查 | 依赖状态表逐项 ✅/❌ + 影响面 | 缺口未说明 → 不进安装 |
| 原子落地 | 临时区完成校验后才整体移入 | 边下边写视为未完成 |
| 留痕 | 来源卡 + 审计报告 + 安装记录三件齐备 | 缺一即视为未完成 |
| 更新 | 备份成功 → 覆盖 → 复验一致 | 任一步失败即中止，**本地零改动** |

## 能力边界（先说清能查到什么、查不到什么）

**可获取**：身份（`name` / `display_name` / `slug` / `skillId` / `type` / `category`）、
来源（`source` / `marketplaceSource` / `installedAt`，覆盖率低）、内容契约（`description` / `version` /
`allowed-tools` / `examples`）、启停（`disable` / `disableModelInvocation` / `userInvocable` / `overrideKey`）、
磁盘（文件数与体积、mtime、`installedContentHash`）。

**不可获取（不要再试探）**：使用次数、调用历史、最近使用时间、成功率、触发方式（模型自调用 vs 用户显式）。
原因：客户端不做技能级埋点；`audit-log/*.jsonl` 只有 `toolCallId`，无 skill 字段；
`workbuddy.db` 11 张表无技能维度。**任何"统计某技能被用了多少次"的需求都必须当场否掉。**

**三条可信度提醒**：`installedAt` 是"市场安装动作时间"，不等于当前副本落地时间（看 mtime）；
`version` 是作者手写、常与 `plugin.json` 打架，**能拿 commit 时以 commit 为准**；
`installedContentHash` 是目录级规范化哈希，单文件 sha256 无法复算。

> ⚠️ **免责声明**：本技能的安全审计是**静态文本扫描 + 人工复核**，**不构成安全担保**，也**不提供执行沙箱**。
> 第三方技能被调用时以当前用户权限运行，安装决策与风险由用户承担。grep 只覆盖已知形态，
> 含真实 JS/HTML 时必须逐文件 `Read` 通读。

## 工具入口

```bash
R=<技能根>/zys-skill-installer/run.sh

bash $R origin  --skill <名> --repo <url> --branch main --verdict P2   # 来源登记卡（自动取 commit）
bash $R audit   --skill <名> --repo <url> --commit <hash> --verdict P2 # 安全审计报告
bash $R record  --skill <名> --action install --commit <hash>          # 安装记录
bash $R resolve --workspace "<cwd>" [--skill <名>]                  # 只判定落位（1–6 档；给 --skill 时叠加归集细分）
bash $R check   --skill <名> | --all [--exit-code]                     # 检查更新（只读）
bash $R status  [--refresh] [--json] [--exit-code]                     # 更新台账（全量总览）
bash $R update  --skill <名> [--yes]                                   # 执行更新（默认计划模式）
bash $R guide   scaffold|refresh|impact|path --skill <名>               # 使用指南（生成/刷锚点/影响/路径）
bash $R deps    --skill <名> [--fast] [--json]                         # 只读依赖预检（安装前跑）
bash $R precheck --skill <名> [--json]                                 # 卸载前只读体检：面板会漏什么
bash $R paths   [--json]                                               # 打印 技能根/数据根/回收区/时间线 实测路径
bash $R doctor                                                         # 七项自检
bash $R diff    --local <本地> --repo <上游>                             # 逐文件 md5 比对
bash $R help origin                                                    # 透传 --help
```

`run.sh` 顶部集中声明解释器与数据根（`WB_HOME` 推导 + `WORKBUDDY_PYTHON` / `WORKBUDDY_HOME` 可覆盖），
迁移到其他机器通常**无需改代码**；未匹配子命令时兜底走主能力。
三个写入子命令都支持 `--dry-run`（预演不落盘）与 `--dir`（强制落位）。
要固定报告落位而不依赖探测，复制 `config.example.json` 为 `config.json` 并填 `auditDir` 绝对路径。

## 默认约定（可覆盖）

以下是本技能开箱默认的执行口径；用户或空间规则另有要求时，以用户要求为准。

- 集合统一归集到 `skills/<GroupName>/`，**不建根联接**；单一技能直接装根目录。
- 安装前必须做安全审计并给 P0/P1/P2 结论；外部技能先出审计报告再装。
- **审计报告与安装记录同目录、分文件**（`<skill>-安全审计报告-<日期>.md` / `<skill>-安装记录-<日期>.md`），
  落位按 1–6 档判定；**来源登记卡 `.skill-origin.json` 随目标技能走**，不跟报告同处。
- 更新时**只更已装的**，输出「仓库有但未安装」清单；禁止因更新导致已配置的 Key / 变量失效。
- 破坏性操作先列清单、走 `_recycle/`，不做不可逆删除。

## 参考与脚本

| 文件 | 内容 |
| --- | --- |
| `references/pitfalls.md` | 坑 1–11 全量案例（每个都有症状 / 根因 / 铁律） |
| `references/dependencies.md` | ⓿ 共享依赖预检（矩阵 + 三机制）／依赖核查／外部二进制落位／外部 API 探测 |
| `references/artifact-placement.md` | 审计报告/安装记录放哪：1–6 档判定 + 归集细分、命名、首行关联键、固定政策 |
| `references/origin-registry.md` | 来源登记卡字段、commit 锚点取法与校验、三种落地路线、可信度提醒 |
| `references/usage-guide.md` | 使用指南：只写上游没有的、7 段模板、依据标注、生成门禁、更新影响分级 |
| `references/network-channels.md` | 域名 × 通道实测快照、代理配置方式、端口漂移现象、safe-delete 行为（**特定环境记录，仅作参考**） |
| `scripts/resolve-artifact-dir.py` | 六档落位判定 + 归集细分（`--skill`），可单跑、可单测 |
| `scripts/artifact-ops.py` | `origin` / `audit` / `record` 三个写入子命令 |
| `scripts/probe-deps.py` | 只读依赖预检：revision 级比对、ffmpeg 编码器实测、npm/venv 扫描、体积估算 |
| `scripts/precheck-uninstall.py` | 卸载前只读体检：授权痕迹 / 专属与依赖目录 / 漏项清单 / 建议步骤 |
| `scripts/update-skill.py` | 检查更新 / 执行更新（commit 级判定、备份、覆盖、复验、记录） |
| `scripts/guide-ops.py` | 使用指南 `scaffold` / `refresh` / `impact` / `path` |
| `scripts/diff-skills.py` | 本地与上游逐文件 md5 比对（可单独使用） |
| `run.sh` | venv 封装 + 子命令分发 + 六项自检 |
| `config.example.json` | 落位覆盖示例（复制为 `config.json` 生效） |
| `_audits/` | 本机产物默认落位（**已被 `.gitignore` 排除，禁止随包分发**） |

## 变更记录

- **1.12.1（2026-12-15）**：**文档去宿主硬编码 + `origin` 取 commit 加重试**（多客户端测试反馈处置）。
  ① **文档不再写死 `~/.workbuddy`**：`SKILL.md`（安装落位 / 时间线指针 / `_recycle` / 入口 `R=` / 重名自检命令）
  与 `references/` 5 个文件共 25 处改为 `<技能根>` / `<数据根>` 占位，顶部加“以 `run.sh paths` 为准”约定；
  description / description_en 改为“当前客户端技能目录（WorkBuddy 为 `~/.workbuddy/skills`）”。
  ② **新增 `run.sh paths [--json]`**：打印 `SKILLS_ROOT / WB_HOME / SKILL_DIR / RECYCLE_DIR / MEMORY_DIR /
  BACKUPS_DIR / CACHE / STATUS_FILE` 实值与来源，文档里的占位符以此为准。
  ③ `precheck` 的复核残留提示改用实测 `SKILLS_ROOT`。
  ④ **`ls_remote` 参数化**：`attempts / retry_gap / allow_api`；单次超时 45s → **20s**；`origin` 传
  `attempts=3, allow_api=True`（轮间 2s，串行）→ 仍失败走 GitHub API 兜底，仍失败写 `unreachable`
  （原为一次失败即 `unknown`）；`judge` 保持单轮不受影响。取不到 commit 时在 stderr 醒目提示
  「NO_COMMIT、重跑 `origin` 可补齐」。`origin-registry.md` 字段表补 `commitSource` 枚举。
  ⑤ **新增两条回归**：文档断言（运行时落位语境不得出现 `~/.workbuddy`，白名单放举例/警示/变更记录）、
  `origin` 重试与 API 兜底桩。

- **1.12.0（2026-12-12）**：**宿主无关化（self-locating）**——修复「技能根绑死 WorkBuddy」的缺陷。
  此前 `run.sh` 与 5 个脚本把技能根写成 `<WORKBUDDY_HOME 或 ~/.workbuddy>/skills`，导致本技能装进
  其他 Agent 客户端（如豆包工作的 `.agents/skills`）后，`doctor` 会扫到 WorkBuddy 那 151 个技能、
  安装新技能也会落到 WorkBuddy 目录。改法：新增 `scripts/_paths.py` 作**路径推导单一来源**，
  优先级 `SKILLS_ROOT` → `SKILL_HOME` / `WORKBUDDY_HOME` → **自我定位**（本技能所在目录的父目录，
  归集型再上溯一层）→ 回落 `~/.workbuddy`；数据根（备份 / 台账 / 缓存）与技能根同源。脚本永远知道
  自己在哪里，无需知道宿主叫什么。**对 WorkBuddy 现有环境零行为变化**（自我定位结果与原硬编码一致）。
  另：`resolve` 的 `INSTALLER_DIR` 改用本技能实际目录（不再按名拼接）；`check_update.py` 单独分发时
  取不到 `_paths` 会回落环境变量（它常被注入到别的技能 `scripts/`）。

- **1.11.0（2026-12-12）**：**新增卸载前只读体检**（A 档）——`run.sh precheck --skill <名> [--json]`，
  回答「如果直接用技能面板卸载，会漏掉什么」。三段判定：① **服务端授权痕迹**（只扫代码文件里的
  `logout` / OAuth / token，跳过 `tests/` 与 `test_*` 以免被构造的假令牌污染）；② **目录外数据**，
  按是否与技能名/组名相关分为 `[专属]`（卸载后可清）与 `[依赖]`（外部工具目录，**不该清**）；
  ③ 留痕缺项。输出末尾给可复制的分步命令。**本质是只读**：不删、不移、不改、不执行外部命令。
  **明确不做卸载命令**——删除入口交给面板，本技能只补「删不干净 / 删不可回退」这两处盲区。
  同时 `doctor` 的脚本清单扩为 7 个（precheck 纳入编译自检）。

- **1.10.0（2026-12-12）**：**从「更新命令」升级为「更新管理」**——① 新增 `status` 子命令：
  全量台账（技能 / 本地 commit / 上游 commit / 状态 / 检查时刻），`--refresh` 联网体检并落盘到
  `<数据根>/.skill-update-status.json`，不加参数则读上次结果、**零网络**；`--json` 供程序读。② 新增
  `update --all`：批量更新所有落后技能（串行 + 汇总），补齐原先只有单技能与整组两条路径的空档。
  ③ `check` / `status` 新增 `--exit-code`：有落后 → `10`、上游不可达 → `11`，使「是否有更新」
  可被定时任务判定（此前恒返回 0，只能人读）。④ **可维护性**：新增 `tests/`（9 条最小用例：档位解析 /
  三分类差异 / 状态保全白名单 / 地址白名单 / zip-slip）与 `CONTRIBUTING.md`；`run.sh` 启用
  `set -uo pipefail`（刻意不启用 `-e`，以保留 `doctor` 的逐项容错）。

- **1.9.1（2026-12-12）**：**安全加固**——① **zip-slip 防护**：`update-skill.py` 原用 `extractall`
  直解压，恶意包可借 `../` 或绝对路径写出临时目录；改为 `safe_extract()` 逐条校验目标路径必须落在解压目录内，
  越界条目拒收（`update` 遇越界**中止并零改动**，`check --deep` 仅告警）。② **仓库地址白名单**：`repo_path()`
  增加 `owner/repo` 形态校验，不合规返回空串，`judge()` 新增 `BAD_REPO` 状态，避免把畸形地址拼进
  `codeload` URL。③ **下载包哈希锚定（TOFU）**：来源卡新增 `lastDownload{commit,zipSha256,at}`；
  同一 commit 的包哈希变化时默认告警、`--strict-verify` 下中止（**退出码 7**）——用于检出「同 commit
  内容被替换」这类供应链攻击。

- **1.9.0（2026-12-12）**：**健壮性与免责（快赢包）**——① **修首跑崩溃**：`doctor` 第 3、5 项在 `skills`
  目录不存在（新用户首次运行 / `WORKBUDDY_HOME` 指向新位置）时直接 `os.listdir` 抛 `FileNotFoundError`
  栈回溯 → 改为先判目录存在，不存在则 `SKIP` 并说明「尚未安装任何技能」。② **修退出码假绿**：`doctor`
  此前无论结果恒返回 0；改为**硬失败（脚本编译失败等）→ 退出码 1**，WARN / SKIP 不影响退出码。③ 新增
  **免责声明**（README 与本文「能力边界」双处）：静态审计**不构成安全担保**、**不提供执行沙箱**。④ 新增
  「## 输入与输出」「## 门禁自检」两段，补齐骨架七段。⑤ README 补技能市场安装路径与「平台安装拒绝本地替换」
  说明。

- **1.8.1（2026-12-12）**：**修复档 3 落位判定误取只读目录**——`resolve` 解析自述文件的「落盘规则」句时，
  对「素材源文件 → `Case`；…；报告 → `03-想法与记录`」这类**多目标并列句**只取第一个反引号候选，
  且同分不比较语义，导致把审计报告判到只读的源材料库。修法为 A+B 两条：
  ① **只读语境硬排除**（同一分句含「只读 / 不改动 / 禁止写入 / 勿写 / 源文件」→ 该候选不采用）；
  ② **产物亲和度决胜**（同分时，分句或目录名含「审计/报告/记录/audit/report」+2，含「案例/素材/资产」-3）。
  真实空间回归：本工作空间由 `Case` 纠正为 `03-想法与记录`；另两个空间的判定结果**完全不变**。
  「只声明只读库」的空间由「写入 Case」回落为档 6 默认，属预期收紧。

- **1.8.0（2026-12-12）**：**公开发布前整改**——随「转公开仓库」审查做的一次一致性收敛，
  不改安装/更新主链路语义。① **配置化收口**：`update-skill.py` / `artifact-ops.py` 的
  个人代理地址改为读环境变量 `SKILL_HTTPS_PROXY`（**未设置则不启用代理通道**，不再隐式切换）；
  `artifact-ops` / `probe-deps` / `resolve-artifact-dir` / `update-skill` / `check_update`
  五个脚本的数据根统一读 `WORKBUDDY_HOME`（此前仅 `run.sh` 读，存在「设了也只生效一半」）；
  `probe-deps` 的 ffmpeg 探测改为按平台取扩展名。② **契约变更**：`resolve --self-test`
  由「内置作者本机路径」改为**必须传路径参数**（`--self-test <path>...`）。③ **元数据规范化**：
  删除重复的 `slug` 键、`author` 去邮箱（改纯名字，邮箱留 `author_email`）、补
  `summary` / `examples_zh` / `examples_en`。④ **文档收敛**：环境前置去掉个人代理端口与
  特定网络实测表（下沉 `references/network-channels.md` 并标注「仅作参考」）、删除指向外部私有
  文档的指针、「用户偏好」改「默认约定（可覆盖）」。⑤ `check_update.py` 端点补「二次分发须替换」警示。

- **1.7.0（2026-11-28）**：**更新安全加固**——① `update-skill.py` 新增**平台安装守卫**：
  若技能目录存在 `_skillhub_meta.json` / `_knot_meta.json`，直接拒绝本地替换（退出码 6，
  在联网判定之前拦下），并提示去技能市场更新——本地替换会破坏平台元数据、且下次平台升级
  会覆盖用户改动；② 覆盖阶段**保留本地状态**：`config.json`、`_audits/`、平台元数据文件
  永不覆盖，复验时也不计入不一致；③ 与 `zys-skill-studio` v2.1.0 的版本自检联动——
  自检只负责提示，真正执行更新仍走本技能的 `check` / `update`。

- **1.6.0（2026-11-26）**：**可移植性改造**——`run.sh` 不再硬编码本机用户名，改为三层推导：
  `WB_HOME="${WORKBUDDY_HOME:-$HOME/.workbuddy}"`，Python 解释器优先 `WORKBUDDY_PYTHON`，
  缺失时回落 `command -v python3/python`；`BACKUPS_DIR` / `SKILLS_ROOT` / `CACHE` 全部改为
  `$WB_HOME` 派生。换机器、换账户或交给他人使用时**零改动**即可运行（本机行为不变，已实测同一解释器）。
  同步：`check_env` 报错提示改为引导设置环境变量；`SKILL.md` 的重名自检示例改用
  `os.path.expanduser('~/.workbuddy/…')`；`scripts/diff-skills.py` 注释与
  `references/dependencies.md` 的 junction 示例改为 `~/bin`（即 `%USERPROFILE%\bin`）；
  `config.example.json` 增加路径推导说明。**`author` 字段曾保留联系邮箱**（供用户联系，属有意保留项；
  v1.8.0 已改为 `author: 周永三`，邮箱单列于 `author_email`）。

- **1.5.0（2026-10-26）**：新增**依赖预检**——`scripts/probe-deps.py` + `run.sh deps`（只读，不改任何东西）：
  **revision 级比对**（chromium 缓存 revision vs 包期望，避免装 node 依赖时白下 400MB+）、
  ffmpeg **按编码器实测**（`-encoders` 查 libx264/aac，不看文件在不在）、npm 全局 / venv / 各技能
  `node_modules` 扫描与体积估算，输出「可复用 / 需新装 / 预计新增」结论；识别三类误判
  （asyncio 清理噪音、瘦身 ffmpeg、revision 不匹配）并新增坑 9–11；
  `references/dependencies.md` 增 ⓿ 节（共享依赖矩阵 + 三条判定机制）。
- **1.4.0（2026-10-24）**：新增**归集细分**——六档定基准目录后，若技能装在 `skills/<GroupName>/<name>/`，
  报告/记录/使用指南再追加一层 `<GroupName>/`（如 `01-安装配置/huashu-skills/`）；档 1/2（`--dir`、
  `auditDir`）不叠层以尊重显式意图；不传 `--skill` 时行为与 1.3.0 完全一致。
  `resolve-artifact-dir.py` 增 `--skill` 与 `apply_group()` / `find_skill_root()` / `group_of()`，
  支持「目录名 ≠ frontmatter name」的定位；`artifact-ops.py`、`guide-ops.py` 全链路透传技能路径。
  同步更新 `references/artifact-placement.md`。
- **1.3.0（2026-10-24）**：新增**使用指南能力**——装完询问一次「要不要生成<技能名>的本机使用指南？」，
  偏好写入 `config.json` 的 `guideAuto`；`run.sh guide scaffold/refresh/impact/path`；
  7 段模板 + 强制依据标注（`[实测]/[上游文档]/[推断]`）+ **只写上游没有的**；
  更新后自动分级写「⚠️ 最近更新影响」（资源变更只刷锚点，契约变更才插区块），不重写全文。
- **1.2.0（2026-10-24）**：新增**更新能力**——`scripts/update-skill.py` + `run.sh check/update`：
  commit 级判定（默认零下载）、`--deep` 文件级差异、计划模式默认不写盘、备份→覆盖→复验→记录→回写 commit、
  `--all` 批量体检、`--group` 整组串行更新；**无登记卡 / 无 commit 直接报「无更新依据」**（自建技能免更新）；
  本地补丁只提示重施不做三方合并；备份不自动清理，`doctor` 增第 7 项备份体量告警。
- **1.1.0（2026-10-24）**：
  **网络通道结论修正**——`github.com` 主站在默认代理通道**不稳定**（错误形态各异、跨会话结论可相反），
  git 协议需显式指定代理，且代理端口每会话变化；**安装流程加「原子落地」**（先 `00-临时处理` 校验再移入）；
  **新增来源登记与留痕体系**——`.skill-origin.json` 来源卡（commit 锚点）、安全审计报告、安装记录
  （六档落位判定 + 五键关联头 + 记录随动作日期改名），安装日志改为**一行指针**；
  新增 `references/artifact-placement.md`、`references/origin-registry.md`、
  `scripts/resolve-artifact-dir.py`、`scripts/artifact-ops.py`、`config.example.json`、`.gitignore`、`_audits/`；
  `run.sh` 扩为 `origin` / `audit` / `record` / `resolve` / `doctor` / `diff` / `help`；
  **新增「能力边界」小节**（使用统计不可得，附三条可信度提醒）。
- **1.0.0（2026-10-24）**：更名 `zys-skill-installer`（原名 `github-skill-collection-installer`），
  补全 frontmatter；**修正集合安装方案：删除「在根目录建 junction」这一步**，新增坑 8；
  **补充集合两种合法形态（并列型 / 路由型）及选择判据**，明确路由型的组级 `SKILL.md` 不得改名；
  依赖/二进制/API 三节下沉至 `references/dependencies.md`，坑 1–7 汇总进 `references/pitfalls.md`；
  新增 `run.sh`。
