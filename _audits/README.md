# _audits · 本技能的本机产物

> **用途**：存放「用本技能安装其他技能」时产出的**安全审计报告**与**安装记录**（档 6 默认落位）。
> **命名**：`<skill>-安全审计报告-<YYYYMMDD>.md`、`<skill>-安装记录-<YYYYMMDD>.md`（后者文件名随最近动作日期改名）。
> **禁止分发**：本目录已被 `.gitignore` 排除；**开源同步与上架打包时必须一并排除**——报告含本机绝对路径与内部技能清单。
> **归属**：报告与记录属本技能（安装器）的产出，与被安装的目标技能分开存放；目标技能的来源卡在 `skills/<target>/.skill-origin.json`。
> **阈值**：`run.sh doctor` 在超过 50 份或 5MB 时提示归档。

落位判定规则见 `references/artifact-placement.md`；来源卡与 commit 锚点见 `references/origin-registry.md`。
