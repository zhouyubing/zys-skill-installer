<h1 align="center">技能安装助手（ZYS Skill Installer）</h1>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-green.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/Python-3.8%2B-blue.svg" alt="Python 3.8+">
  <img src="https://img.shields.io/badge/Platform-WorkBuddy-lightgrey.svg" alt="Platform: WorkBuddy">
</p>

把 GitHub 上的 Agent Skill 装进 `~/.workbuddy/skills/` 的标准流程：**侦察 → 下载 → 安全审计分级 → 依赖核查 → 安装落位 → 校验 → 留痕**，并覆盖更新与完整卸载。

> ⚠️ **免责声明**：本工具的「安全审计」是**静态文本扫描 + 人工复核**，**不构成安全担保**，也**不提供执行沙箱**。任何第三方技能被调用时都以你的权限运行；安装前请自行评估来源可信度，风险自担。

> **仓库性质**：**开源项目（MIT）**，公开分发。可直接 clone 使用，也可通过 WorkBuddy 技能市场安装；欢迎 issue 与 PR。

---

## 作者

周永三 · <izhouyongsan@agent.qq.com> · https://zhouyongsan.cn

## 一句话适用场景

给出一个 `github.com` 的 skill 仓库链接，需要判断「能不能装、装到哪、安不安全、装完怎么留痕」时使用；也包括「更新已装技能」「完整卸载回退」这两类运维动作。

**不适用**：统计某技能被调用了多少次——客户端不做技能级埋点，这类数据不存在（详见「能力边界」）。

---

## 核心流程（七步，每步有可验收产出）

| 步 | 做什么 | 产出 |
| --- | --- | --- |
| 1 · 侦察 | 读仓库结构、识别是单技能还是技能集合 | 仓库画像 |
| 2 · 下载 | `codeload` 取 ZIP（避开 `git clone` 的通道不稳定） | 解压后的源码目录 |
| 3 · 安全审计 | 静态扫描分级 **P0 / P1 / P2**，外部仓库必做 | 审计报告（`_audits/`） |
| 4 · 依赖核查 | 脚本依赖、外部二进制、外部 API 兼容性 | 依赖预检结果 |
| 5 · 安装落位 | 单技能直装；集合型按「归集目录」安装（1–6 档判定） | 落位路径 |
| 6 · 校验 | 文件完整性、frontmatter、可加载性 | 校验结论 |
| 7 · 留痕清理 | 来源登记卡 + 审计报告 + 安装记录，清理临时目录 | `_audits/` 下的三类留痕 |

**运维流程**：完整卸载 / 回退；已装技能的上游同步更新（保留本地 `config.json` 与 `_audits/`，平台安装版拒绝本地替换）。

---

## 安装本技能

```bash
git clone https://github.com/zhouyubing/zys-skill-installer.git \
  ~/.workbuddy/skills/zys-skill-installer
# 或下载 ZIP 解压到 ~/.workbuddy/skills/（目录名须与技能 ID 一致）
```

> **技能市场安装**：若从 WorkBuddy 技能市场安装，升级由市场负责。本技能检测到平台元数据（`_skillhub_meta.json` / `_knot_meta.json`）时会**拒绝本地替换**（退出码 6），以免破坏市场安装与后续升级。手动 clone 仅用于开发态或无市场环境。

**通常无需任何配置**：解释器按 `WORKBUDDY_PYTHON` → 托管 venv → `python3` → `python` 自动回落；
数据根默认 `~/.workbuddy`，可用 `WORKBUDDY_HOME` 覆盖。装完先跑一次：

```bash
bash ~/.workbuddy/skills/zys-skill-installer/run.sh doctor
```

### 平台支持

| 平台 | 状态 |
| --- | --- |
| Windows + Git Bash | ✅ 已验证 |
| macOS / Linux | ⚠️ 未验证——`deps` 依赖预检为 Windows 专属实现，其结论不可信；欢迎 PR |

> **需要代理时**：设 `SKILL_HTTPS_PROXY=http://<host>:<port>`，脚本才会在默认通道失败后追加一次代理尝试。
> **不设置则只走默认通道**——本技能不做隐式代理切换。

### 装在其他 Agent 客户端

本技能**不绑死 WorkBuddy 的目录**：它按**自身所在位置**反推技能根——装在 `~/.workbuddy/skills/` 就管 WorkBuddy，装在 `.agents/skills/` 就管该客户端，两端无需改配置。

需要显式指定时：

| 变量 | 作用 |
| --- | --- |
| `SKILLS_ROOT` | 直接指定技能根目录（最高优先） |
| `SKILL_HOME` | 指定数据根，其下 `skills/` 即技能根 |
| `WORKBUDDY_HOME` | 旧变量名，等价于 `SKILL_HOME`（保留兼容） |

数据根（备份 / 台账 / 更新缓存）与技能根同源推导，**不会指向另一个客户端**。

---

## 常用命令

```bash
R=~/.workbuddy/skills/zys-skill-installer/run.sh

bash $R resolve --workspace "<cwd>" [--skill <名>]   # 只判定落位（1–6 档）
bash $R deps    --skill <名> [--fast] [--json]       # 安装前只读依赖预检
bash $R audit   --skill <名> --repo <url> --commit <hash> --verdict P2   # 安全审计报告
bash $R origin  --skill <名> --repo <url> --branch main --verdict P2     # 来源登记卡
bash $R record  --skill <名> --action install --commit <hash>            # 安装记录
bash $R check   --skill <名> | --all [--exit-code]   # 检查更新（只读）；--exit-code：落后→10
bash $R status  [--refresh] [--json] [--exit-code]   # 更新台账：一屏看全部技能的版本状态
bash $R update  --skill <名> [--yes]                 # 执行更新（默认计划模式）
bash $R update  --all [--yes]                        # 批量更新所有落后技能
bash $R guide   scaffold|refresh|impact|path --skill <名>                # 使用指南
bash $R diff    --local <本地> --repo <上游>          # 逐文件 md5 比对
bash $R precheck --skill <名>                        # 卸载前只读体检：面板卸载会漏什么
bash $R doctor                                       # 七项自检
```

三个写入子命令均支持 `--dry-run`（预演不落盘）与 `--dir`（强制落位）。

---

## 环境前置（要点）

| 项 | 要求 |
| --- | --- |
| Python | 3.8+（仅标准库） |
| `git` | 可选；`ls-remote` 判定上游 commit 时使用 |
| `node` | 可选；校验 JS 脚本语法 |
| 网络 | **`codeload.github.com` 通常可直连**；`github.com` 主站在部分网络下不稳定，必要时设 `SKILL_HTTPS_PROXY` 显式指定代理 |

> 经验：不要把 GitHub 当成「整体通/不通」。主站与 codeload 的可用性经常不一致，按域名分别判断。

---

## 能力边界

**能查**：身份字段（`name` / `slug` / `skillId` / `category` 等）、来源（`source` / `installedAt`）、内容契约（`description` / `version`）、启停状态、磁盘占用与 mtime。

**查不到（不要再试探）**：使用次数、调用历史、最近使用时间、成功率、触发方式。原因：客户端无技能级埋点，`audit-log/*.jsonl` 与 `workbuddy.db` 均无技能维度。

**可信度提醒**：`installedAt` 是市场安装动作时间，不等于副本落地时间（看 mtime）；`version` 由作者手写，可能与其他元数据冲突，**能拿到 commit 时以 commit 为准**。

---

## 常见问题

| 现象 | 处置 |
| --- | --- |
| `[ERR] 未找到 Python 解释器` | 设 `WORKBUDDY_PYTHON` 指向可用 python，或设 `WORKBUDDY_HOME` 指向正确的数据根 |
| 下载失败（主站 502 / 连接中断） | 串行重试 3 次；仍失败则设 `SKILL_HTTPS_PROXY` 走代理重试 |
| 技能面板出现重复卡片 | 根目录存在指向归集内部的联接 → 跑 `run.sh doctor` 第 3 项定位，只删联接 |
| 更新被拒（退出码 6） | 该技能由技能市场安装 → 去市场更新；确需替换请先卸载再重装 |
| 报告落到了非预期目录 | `run.sh resolve --workspace <cwd> --json` 看档位与依据；用 `--dir` 或 `auditDir` 固定 |

---

## 目录结构

```
zys-skill-installer/
├── SKILL.md                    # 技能入口：流程、纪律、能力边界
├── run.sh                      # 命令分发入口
├── config.example.json         # 配置模板（复制为 config.json 后可固定报告落位）
├── CONTRIBUTING.md             # 参与贡献：提交前必跑、不可改契约
├── scripts/                    # 各子命令实现
├── references/                 # 流程细则、审计口径、落位规则
├── tests/                      # 最小回归集（python -m unittest discover -s tests）
└── _audits/                    # 审计报告与安装记录（运行时生成，随安装保留）
```

---

## 参与贡献

改动前请读 [CONTRIBUTING.md](CONTRIBUTING.md)：其中列了**提交前必跑的四条命令**、**五处不可随意改动的契约**（退出码、来源卡字段、六档优先级、覆写范围、`--yes` 门），以及新增子命令时需同步的四个位置。

最小校验：

```bash
bash run.sh doctor && python -m unittest discover -s tests -v
```

---

## 许可

MIT（见 [LICENSE](LICENSE)）。可自由使用、修改与再分发，请保留版权声明。
