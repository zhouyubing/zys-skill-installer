# 踩坑全量案例（坑 1–8）

> 本文件是 `SKILL.md` 的细节下沉位。每条都来自**真实事故**，格式统一为「症状 / 根因 / 铁律」。
> 触发场景：安装、更新、卸载、清理任意环节出现异常时先读这里，再动手。

## 速查表

| # | 坑 | 触发环节 | 一句话解法 |
| --- | --- | --- | --- |
| 1 | Windows 大小写不敏感 → 归集名与技能名冲突 | 安装 | 归集名加 s / 改写法 |
| 2 | safe-delete 拒绝删除目录联接 | 安装 | Python `is_junction` + `os.rmdir` |
| 3 | 子进程混编码 → `stdout` 静默变 None | 依赖核查 | 加 `errors="replace"`（先确认读取行为纯 ASCII） |
| 4 | 误把「命令没找到」当「文件不存在」→ 覆盖上游 | 侦察 | 禁 `ls -d */`；关键结论二次确认 |
| 5 | 卸载脚本只看退出码 → 误报撤销失败 | 卸载 | 直调底层命令看真实返回码 |
| 6 | 凭体积推断目录性质 → 误删授权配置 | 卸载清理 | 先逐文件列出；授权类文件一律不删 |
| 7 | `curl --retry -o` 重试截断已下进度 | 下载 | `curl -C -` 断点续传 / 请用户代下 |
| 8 | 集合目录 + 根联接 → 同一技能注册两次 | 安装 | **不建根联接**，只保留归集目录 |
| 9 | asyncio 清理噪音 → 误判「能力不可用」 | 依赖核查 | 能力探测独立实测，不看退出码/尾行 |
| 10 | 瘦身 ffmpeg 冒充通用 ffmpeg | 依赖核查 | 查 `-encoders` 有无 H.264/AAC，别看文件在不在 |
| 11 | chromium revision 不匹配 → 重复下载 400MB+ | 依赖核查 | 比 revision，不比「装没装」 |

---

## 坑 1 · Windows 大小写不敏感命名冲突

**症状**：某子技能建不出同名联接，或归集目录创建时报路径已存在。

**根因**：Windows 路径大小写不敏感。`career-skill-factory`（技能名）与
`Career-Skill-Factory`（归集文件夹）被视为**同一路径**。

**铁律**：归集文件夹名不得与任一子技能名「大小写不敏感相等」——加 s / 改写法避开，
如 `Career-Skills-Factory`。建目录前先做一次大小写折叠比对。

---

## 坑 2 · safe-delete 拦截删除目录联接

**症状**：重建或清理旧联接时，`Remove-Item` 被以「非空目录」为由拒绝。

**根因**：safe-delete 把目录联接当作非空目录拦截。

**铁律**：用 Python 仅移除 reparse point（只删联接，不碰目标）：

```python
import os, ctypes
RAF = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT
def is_junction(p):
    return bool(ctypes.windll.kernel32.GetFileAttributesW(p) & RAF)
if is_junction(link):
    os.rmdir(link)
```

两点必须遵守：① 删除前**必须** `is_junction` 判定，绝不对真实目录调 `os.rmdir`；
② 注意 Python 的 `os.path.islink()` 对 **junction 返回 False**（junction 不是 symlink tag），
判定一定要用 `GetFileAttributesW` 的 reparse 位，否则会误判为真实目录而不敢删或误删。

---

## 坑 3 · 中文 Windows 上子进程输出混编码

**症状**：`UnicodeDecodeError`（发生在线程内，不一定打印到主输出）→ 随后是
**指错方向**的 `AttributeError: 'NoneType' object has no attribute 'split'`。

**根因**：`subprocess.run(..., text=True)` 按 UTF-8 严格解码，而部分 Windows 程序会**混编输出**——
实测 `pdfinfo` 的 `Title:` 是 UTF-8，但 `CreationDate:` / `ModDate:` 里
本地化时区名（「中国标准时间」）是 **GBK 字节**（来自 Windows 时区 API）。
任一字节非法 → 读取线程抛异常 → `stdout` **静默变 None** → 下游落空。

**铁律**：给该子进程调用加 `errors="replace"`。前提是先 `grep` 确认**上游真正读取的行是否纯 ASCII**——
若是，则替换字符零损失，属正确修补而非防御性冗余。修补须写进技能文档并标注「**上游更新后须重施**」。

> 教训外延：报错点 ≠ 病因点。`AttributeError: NoneType` 的真凶在上游线程里。

---

## 坑 4 · 把「我的命令没找到」误当成「文件不存在」

**症状**：断言「该包没有 SKILL.md」并据此自建替代品，覆盖了上游完整文件（33KB → 5.5KB）。

**根因**：两步都错——
1. `D=$(ls -d */ | head -1)` **只匹配目录**，返回的是子目录（如 `references/`）而非包根目录；
   随后 `find "$D" -type f` 自然只列出该子目录下的文件，**漏掉根目录的 SKILL.md**。
2. `head -8 "$D/SKILL.md"` 因路径错误返回空，**把空输出当成「文件不存在」**，
   而没有回查根目录——尽管同一条命令里 `ls -la` 的输出已明确显示 `SKILL.md 33783 bytes`。

**铁律**：
- **禁止用 `ls -d */` 推断包根目录**。结构清点固定两条命令，先看全貌再遍历：
  ```bash
  ls -la
  find . -type f | sed 's|^\./||' | sort
  ```
- **命令报「文件不存在」时先怀疑自己的路径写错**。判定客观事实前必须交叉验证：
  同批输出 / `--help` / 手动 `ls` 真实路径。凡基于「某文件不存在」的关键结论，必须二次确认才可写入。
- **绝对禁止用自建文件覆盖上游同名文件**；确需适配只能追加到原文件末尾，`name` 字段与上游保持一致。

---

## 坑 5 · 上游卸载脚本误报「撤销失败」

**症状**：执行 `uninstall.sh` 后打印 `[warn] 撤销本机授权失败`，但服务端其实已登出。

**根因**：脚本判定逻辑是 `node cli logout >/dev/null 2>&1`，**只看退出码**；
而 `logout` 在「已登出」状态返回 `{"code":-103,"msg":"未登录…"}` 且**退出码为 0**，故被误判为失败。

**铁律**：脚本打印「失败」时，先直接调底层命令看真实返回。若返回的是
「未登录 / 未授权」类错误码，**说明撤销实际已成功**，只是脚本没认出来——
不要因此重复调用，也不要误报给用户。

---

## 坑 6 · 清理「自动生成的目录」时误删授权配置

**症状**：看到技能目录体积异常（872K → 2.3M），判断 `workbuddy/` 是「搜索临时产物」便
`rm -rf` 整个目录 → 其中 `config.json` 正是存放 access_token 的授权配置，授权立即失效。
因授权码一次性，重登返回 `code:-102 授权码已过期`，需用户另给新码。

**根因**：该目录是**混合体**——可再生的结果文件（`search/`、`*.jsonl`）与
**不可再生的状态数据（`config.json`）同放一处**。凭「体积异常」推断目录性质不可靠。

**铁律**：
- **不得凭目录名或体积删除技能目录内的自动生成目录**，先逐文件列出再判断：
  ```bash
  find <该目录> -type f | sed 's|.*/||' | sort
  ```
- 凡含 `config.json` / `*.token` / `credentials` / `*_auth*` 的文件，一律视为**授权或状态数据，不删**；
  只清 `search/`、`*.jsonl`、日志等**可再生的结果文件**。
- 清理后**立即探活复核**（如 `get-user-info`），已失效须主动报告，不能等用户下次调用才发现。
- 破坏性清理优先 `shutil.move` 到 `_recycle/`，不要直接 `rm -rf`。

---

## 坑 7 · 大文件下载失败会白费已下进度

**症状**：GitHub release 直链下 pandoc（约 42MB），下到 9.6MB 后报
`curl: (52) Empty reply from server`，随后**文件变回 0 字节**，已下部分全丢。

**根因**：`curl --retry N -o file` 的组合在「空回复」这类错误上，
**每次重试都会先用 `-o` 把目标文件截断为 0**，再重新开始下载。
`--retry` 保护的是「连接失败」，不是「已传输的字节」。

**先判 502 的成因**（2026-10-24 补）——两种情形，解法不同：

| 报错 | 成因 | 处置 |
| --- | --- | --- |
| `CONNECT tunnel failed, response 502` | **代理对目标域名的隧道失败**（通道问题） | 串行 3 次全失败即确诊 → 设 `SKILL_HTTPS_PROXY` 后重试（或 `curl -x <你的代理>`） |
| 传输中途 `curl: (52) Empty reply from server` | GitHub 侧**间歇性限流** | 断点续传重试，或换通道 |

判据：**串行重复 3–5 次**——全失败＝通道问题，偶发＝限流。禁止用并发批量测来判定（并发会让全部请求显示失败）。
代理配置与错误形态对照见 `network-channels.md`。

**铁律**（按优先级）：

1. `curl -C -` 断点续传 + 循环比对大小：
   ```bash
   for i in $(seq 1 8); do
     curl -L -C - -m 600 -o file.zip "$URL"
     [ "$(stat -c %s file.zip)" = "$TOTAL" ] && break
     sleep 3
   done
   ```
2. **先让用户代下**——若已知该域名不稳，直接问用户能否代下并给出确切路径，往往比反复重试省数分钟。
3. 退化方案：`winget install` 装 MSI（先实测 `winget install --help` 确认支持 `--download`）。

---

## 坑 8 · 集合目录 + 根联接 → 同一技能注册两次（2026-10-24 实证）

**症状**：已安装技能面板中，`baoyu-*` 的 21 个技能每张卡片出现两次；
搜索 `baoyu` 命中 42 条而实际只有 21 个技能。缓存 `.skill-list-cache.json`
中同名两条记录**除 `filePath` 外完全相同**（同 name / description / version / overrideKey）。

**根因**（客户端 `scanSkillsDirectory` 的实现细节）：
1. 扫描器**递归最多 5 层**（`if (depth > 5) return`），归集目录在第 1 层，远在范围内；
2. **junction 被当目录跟随**（`if (!isDir && entry.isSymbolicLink()) isDir = (await stat(...)).isDirectory()`）；
3. 归集目录没有 `SKILL.md` → 被视为「纯容器」继续下钻，子技能全部被采集；
4. `nested` 标记**只在「父级本身是技能」时置位**，归集目录不是技能 → 子技能不被标记为嵌套，
   而客户端正是靠该标记做「只展示一层」的过滤；
5. 合并子目录结果时，去重条件 `(!seenNames.has(name) || batchNames.has(name))`
   **允许同批次同名再入**，于是两条经不同 `filePath` 发现的同名记录都被保留。

即：**归集目录 + 根联接构成了两条合法发现路径，而客户端的去重挡不住第二条。**

**实测规模**：全库 49 组重名 = 49 个根联接（baoyu 21 / Career-Skills-Factory 15 /
remotion-skills 11 / jinchenma-ip 2）。反证：`ima-skills` 内含子技能但**没有建根联接** → 零重复。

**铁律**：
- **集合只建归集目录，绝不在 skills 根目录建 junction / 符号链接。**
  归集目录本身可被递归发现，`name` 取自 frontmatter，与目录名无关，联接没有存在价值。
- 已存在联接的，按以下顺序处置：先盘点（`link → target` 全量清单）、
  再逐条校验（`is_junction` + 目标确有 `SKILL.md`）、再删除联接（`os.rmdir` 只删链接）、
  最后核对缓存无重名。清单与回退命令落 `~/.workbuddy/_recycle/<主题>_<日期>/`。
- 排查同类问题的最快判据：查缓存里 `name` 的重复计数，与 `skills` 根下的 junction 数是否相等。

### 附：组级 `SKILL.md` 不属于本坑，是另一种设计

同一个「集合目录」表象下有两种合法结构，**别把第二种当成第一种的变体去修**：

| 形态 | 结构 | 扫描结果 | 意图 |
| --- | --- | --- | --- |
| 并列型 | 无组级 `SKILL.md` | 子技能逐个注册（各占一张卡片） | 用户按名点菜 |
| 路由型 | 有组级 `SKILL.md`，子模块无 frontmatter | 只注册路由那一个，子模块不进注册表 | 用户只报需求，内部自动分流 |

实例：`ima-skills/` 的 `SKILL.md` 里有一张「模块决策表」，把意图分派到
`notes/SKILL.md` 与 `knowledge-base/SKILL.md`；这两个子文件**没有 frontmatter**（不是技能，是模块文档），
`_skillhub_meta.json` 的对外名是「腾讯ima」。

因此「组级 `SKILL.md` 导致子技能不被发现」**不是缺陷**——正是路由型的工作方式。
把它改名成 `README.md` 会破坏路由，并把两个无 frontmatter 的文档暴露成 `notes` / `knowledge-base`
两条噪音卡片。**遇到路由型，保持原样。**

**已知代价**：不要把归集目录搬出 `skills/` 来"躲开扫描"——客户端
`managementRoot` 会用 realpath 校验「是否在 skills 内」，junction 指向外部即判越界，
**启用/关闭开关会失效**。留在原处、删联接才是正解。

---

## 坑 9 · asyncio 清理噪音被当成「能力不可用」

**症状**：脚本末尾抛 `Task was destroyed` / `TargetClosedError`，据此判定「playwright 不可用 / 截图不能做」。

**根因**：那两条异常是 **asyncio 事件循环关闭时的清理噪音**，发生在脚本已经输出
`playwright(py) ✓` **之后**。只看退出码或 stderr 尾部，必然把"已经成功的探测"读成"失败"。

**铁律**：
- **能力探测必须独立实测一次**（如真 `launch()` 一次并取回一个值），不能靠退出码、日志尾部或退出阶段的报错；
- 判定前先看**成功信号出现在异常之前还是之后**——顺序决定因果；
- 探针应把「实测结果」与「进程退出状态」分开记录，退出状态单独报告、不参与能力判定。

---

## 坑 10 · 把瘦身版 ffmpeg 当成通用 ffmpeg

**症状**：`ms-playwright/ffmpeg-1011/ffmpeg-win64.exe` 存在，于是认为「ffmpeg 有了」，结果导出 MP4/GIF 失败。

**根因**：该二进制是 playwright 自用构建，编译参数 `--disable-everything`，只启用
mjpeg 解码、webm/vp8 编码、png、scale/crop/pad——**没有 H.264、没有 AAC、没有 MP4**。

**铁律**：判断「ffmpeg 能不能用」的唯一标准是**目标编码器在不在**：
`ffmpeg -hide_banner -encoders | grep -E "libx264|aac"`。文件存在 ≠ 能用。
探针（`probe-deps.py`）已内置该检查，并在发现瘦身版时显式提示。

---

## 坑 11 · chromium revision 不匹配导致重复下载

**症状**：`ms-playwright` 里明明有 chromium，装 node 依赖时又下了一份 400MB+。

**根因**：playwright 的**包**与**浏览器**分离——包按项目各装，浏览器全局共享，**但共享以 revision 一致为前提**。
python 侧 `playwright 1.62.0` 绑 `chromium revision=1234`；若 node 侧 `package.json` 写 `^1.59.1`，
npm 解析到的版本可能期望别的 revision，于是重新下载。

**铁律**：
- 判定用 **revision 比对**，不用「目录是否存在」；
- 装 node 依赖前：把 `playwright` **锁到与 python 侧同版本**，或设 `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1` 复用现有内核；
- 装完复核 `ms-playwright` 总体积有无增长（零增长才算真复用）。

> 实测：本机按此处理后 node 依赖 30 包 / 70MB，浏览器总体积 **703MB → 703MB（零增长）**，省下约 400MB。
