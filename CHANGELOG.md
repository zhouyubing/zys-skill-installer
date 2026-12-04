# CHANGELOG · 技能安装助手（zys-skill-installer）

> 版本语义：**major** = 安装/更新流程或登记契约不兼容变更；**minor** = 新增子命令／能力；**patch** = 缺陷修复与文档校准。
> **补建说明**：本文件于 **2026-12-04** 按 `SKILL.md`「变更记录」章节（2026-12-04 已补建）与 git 提交回溯整理，内容与 `SKILL.md` 一致，仅作独立台账。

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
- `author` 字段**保留联系邮箱**（周老师要求供用户联系，属有意保留项，敏感扫描予以豁免）。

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

- **网络通道结论修正**：`github.com` 主站在默认代理通道**不稳定**（错误形态各异、跨会话结论可相反），git 协议需显式挂 VPN，且代理端口每会话变化。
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

- **2026-11-26**：脱敏方案落地（8 处 → 1 处，5 处须改代码），移交本空间单独处理（`claim-collator` / `policy-analyzer` 移交 Insurance 空间）。
- **2026-11-30**：补 README（GitHub 首页与用法说明，`ab13ab6`）。
- **2026-12-04**：frontmatter 增 `visibility: open`（`license: MIT` 不变）。周老师口径：本技能为**开源许可**，当前仅以私有仓库做内部沉淀测试，**稳定版计划开源分发**。不升版本号。
- **2026-12-04**：README 补作者信息段（`129dff2`）；`SKILL.md` 补建变更记录章节；补建本 CHANGELOG。

---

## 记录缺口

- 无 v0.x 记录：本技能自 v1.0.0（更名定版）起纳入版本管理，更名前的形态不做追溯。
