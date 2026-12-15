# 来源登记卡与 commit 锚点

> 解决一个具体问题：**装完就说不清"装的是哪一份"**。
> 平台侧几乎没有来源记录（实测覆盖率：`installedAt` 10.6%、`skillId` 6%、`author` 21%、`license` 15%），
> 而 `version` 是作者手写、常自相矛盾（实测某技能 `plugin.json` 写 3.0.0、frontmatter 写 3.0.1）。
> 所以来源必须**自己登记**，并且锚定到 **commit** 而不是日期或版本号。

## 〇、适用范围：只登记"外来"技能

`.skill-origin.json` 只对**第三方来源**（GitHub 仓库 / 市场 / 他人分享）的技能有意义。

| 技能性质 | 是否需要登记卡 | 判据 |
| --- | --- | --- |
| 第三方安装 | ✅ 必需 | 有 `repo`，能取到 `commit` |
| SkillHub / 市场安装 | ✅ 必需（可用 `_skillhub_meta.json` 的 `skillId` 作补充锚点） | 有 `skillId` / `marketplaceSource` |
| **本机自建原生技能** | ❌ **不需要** | 无外来安装源、无 `repo`；"装的是哪一份"这个问题不存在——它从来只有本机这一份 |

对自建技能：
- `origin` 子命令**不应调用**；
- `update`（v1.2）遇到无登记卡的技能，直接回「无更新依据（自建技能 / 未登记来源）」并停止，不要尝试猜仓库。


## 一、登记卡放在哪

`<技能根>/<target>/.skill-origin.json`（与**目标**技能的 `SKILL.md` 同级）。

理由：随技能走 → 迁移/拷贝自带血缘；更新时 `cp -r …/.` 不会删它；`diff-skills.py` 会把它列为
`local_only`，语义上正好是"本机自定义项，不要覆盖"。

> 集合型目标技能：`<技能根>/<Group>/<target>/.skill-origin.json`。

## 二、字段表

| 字段 | 取值 | 必需 | 说明 |
| --- | --- | --- | --- |
| `skill` | `foo-skill` | ✅ | 目标技能 `name` |
| `skillPath` | 绝对路径 | ✅ | 冗余存一份，便于报告反查 |
| `repo` | `https://github.com/<owner>/<repo>` | ✅ | 来源仓库 |
| `branch` | `main` / `master` | ✅ | 抓取分支 |
| `commit` | 40 位 hash | ✅ | **基线锚点**，见 §三 |
| `commitDate` | ISO 时间 | ○ | 上游该 commit 的日期（能取则取） |
| `commitSource` | `ls-remote` / `proxy` / `api` / `manual` / `unknown` / `unreachable` | ○ | commit 来源。`origin` 失败时**串行重试 3 次 + GitHub API 兜底**；仍失败写 `unreachable`（`commit` 留空、`judge` 判 `NO_COMMIT`）——**重跑 `run.sh origin` 可补齐**，不补则不进更新台账 |
| `method` | `zip` / `clone` / `junction` / `copy` | ✅ | 落地方式；`zip` 为默认 |
| `installedAt` | ISO 时间 | ✅ | **本次动作**的发生时间，非市场安装时间 |
| `fileCount` / `bytes` | 整数 | ✅ | 排除 `.git` `node_modules` `__pycache__` |
| `skillMdSha256` | hex | ✅ | 用于与上游同 commit 逐字节比对 |
| `auditVerdict` | `P0` / `P1` / `P2` | ✅ | 审计结论 |
| `artifactDir` | 绝对路径 | ○ | 报告/记录所在目录（首次判定的结果，后续沿用） |
| `auditReport` | 绝对路径 | ○ | 最新一份审计报告 |
| `recordPath` | 绝对路径 | ○ | 安装记录文件当前路径（**文件名会随日期改名，以此字段为准**） |
| `localPatches` | 字符串数组 | ○ | 本地补丁清单，逐条写「哪一处、为什么、上游更新后须重施」 |
| `lastDownload` | `{commit, zipSha256, at}` | ○ | **下载包哈希锚点**（v1.9.1 起）：用于检出「同一 commit 内容被替换」。仅 commit 相同时可比；哈希不一致默认告警，`--strict-verify` 下中止（退出码 7） |
| `workspace` | 绝对路径 | ○ | 发起安装的工作空间 |

生成与更新：

```bash
bash run.sh origin --skill foo-skill --repo https://github.com/<owner>/<repo> \
  --branch main --method zip --verdict P2
```

`--commit` 缺省时会自动用 `git ls-remote` 取（代理仅在设置了 `SKILL_HTTPS_PROXY` 时启用，见 §三）；
取不到则留空并在安装记录里标注「commit 未知」，**不要编造**。

## 三、commit 锚点怎么取（实测可用法）

`github.com` 主站在默认代理通道可能不稳定（多次复测失败形态各异：`CONNECT tunnel failed 502` /
`schannel: server closed abruptly` / 超时），而包域名（`codeload` / `raw` / `api`）通常正常。
**是否需要代理必须当场探测**：

```bash
git ls-remote https://github.com/<owner>/<repo> refs/heads/<branch>
# 默认通道失败时，显式指定你自己的代理（不内置任何地址）：
HTTPS_PROXY=http://<host>:<port> HTTP_PROXY=http://<host>:<port> \
  git ls-remote https://github.com/<owner>/<repo> refs/heads/<branch>
# 技能脚本内统一入口：
export SKILL_HTTPS_PROXY="http://<host>:<port>"
```

输出第一列即 commit hash。可加 `refs/tags/*` 一并看 tag。

### 校验"本地这份就是那个 commit"

不必有 `.git`：取上游该 commit 下的单个文件，比哈希。

```bash
curl -sL "https://raw.githubusercontent.com/<owner>/<repo>/<commit>/README.md" \
  -o /tmp/up-readme.md
sha256sum /tmp/up-readme.md
sha256sum "<本地技能目录>/README.md"      # 一致即锚定成功
```

`raw.githubusercontent.com` 在默认通道通常即可用（实测 200 / 1.25s），一般无需代理。

> 局限：只能逐文件抽验，无法整目录比对（GitHub 无"目录哈希"接口）。
> 抽验优先级：`SKILL.md` > `README.md` > LICENSE。

## 四、三种落地路线（按技能性质选）

| 路线 | 做法 | 适用 | 代价 |
| --- | --- | --- | --- |
| **A 全 git** | `git clone --depth 1` 到临时目录 → 整体移入 | 需长期跟上游、且会有本地补丁 | 多 `.git`；上游变动会触发客户端重复扫描；更新撞上本地补丁需 `stash/rebase` |
| **B zip + 补记 commit**（默认） | zip 落地，装完跑一次 `git ls-remote` 把 hash 写进登记卡 | 不打算二次开发，只需来源可证 | 零体积成本；仍无本地历史，更新靠重下 |
| **C 混合登记** | B + 技能目录写 `.skill-origin.json` | **本技能默认即 C** | 多一个自有文件需在更新时保留 |

选择判据：**"以后还要不要改它"**——要改走 A（补丁以 commit 形式留痕），不改走 C。

## 五、更新时怎么用（v1.2 已实现）

```bash
R=<技能根>/zys-skill-installer/run.sh
bash $R check  --skill <名>        # 只读：commit 级判定，零下载
bash $R check  --all               # 只读：批量体检（仅对有登记卡的技能发起请求，串行）
bash $R update --skill <名>        # 计划模式：打印覆盖/新增/本地独有，不写盘
bash $R update --skill <名> --yes  # 执行
```

执行链（`scripts/update-skill.py`）：

| 步骤 | 依据字段 | 实际动作 | 失败时 |
| --- | --- | --- | --- |
| 1 判落后 | `repo` + `branch` + `commit` | `git ls-remote`（默认通道；设了 `SKILL_HTTPS_PROXY` 才追加代理） | `UNREACHABLE`，零改动 |
| 2 下载 | `branch` | `codeload` ZIP → 解压到系统临时目录 | 中止，零改动 |
| 3 比对 | — | 相对路径 + md5：`changed / repo_added / local_only`（忽略 `.skill-origin.json`） | — |
| 4 计划 | — | 打印张数与变更示例；`localPatches` / `local_only` 单独列 | 未 `--yes` 即止 |
| 5 备份 | — | `<数据根>/backups/<repo>-<时间戳>/` 全量副本 | **备份失败即中止** |
| 6 覆盖 | — | 逐文件 `copy2`，**保留** `local_only` | — |
| 7 复验 | — | 重跑比对，`changed + repo_added` 必须为 0 | 报错并指向备份 |
| 8 回写 | `commit` / `installedAt` / `updatedAt` / `previousCommit` / `skillMdSha256` / `fileCount` / `bytes` | 就地更新登记卡 | — |
| 9 记录 | `recordPath` | `record --action update --note "旧→新；覆盖 N/新增 M/保留 K；备份 X"` | — |

**明确不做**：三方合并、自动重施补丁、自动改 `version`、自动清理备份。
"落后多少 commit"需要 `api.github.com/.../compare`，脚本**暂不依赖**它——取不到也不影响主流程。

## 六、三条可信度提醒（实测踩过的）

1. **`installedAt` ≠ 当前副本落地时间**：市场安装时间可能远早于文件 mtime（实测差近一个月），
   中间经历过覆盖/重装。判断"这份文件何时进来"看 mtime，判断"何时开始装"看 `installedAt`。
2. **`version` 不可信**：作者手写，且常与 `plugin.json` 不一致。**能拿到 commit 时以 commit 为准**。
3. **`installedContentHash` 不可复算**：它是目录级规范化哈希，单文件 sha256 对不上，别拿它做逐文件校验。
