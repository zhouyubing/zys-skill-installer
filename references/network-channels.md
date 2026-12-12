# 网络通道与平台行为（特定环境实测快照）

> ⚠️ **本文件是某次实测的记录，不是产品承诺。** 网络可用性随地区、运营商、代理软件与时点变化，
> 结论**有时效**；执行前必须当场探测，**禁止引用本文件或他人结论当作当前事实**。
> 通用约束见 `SKILL.md`「环境前置」；本文只承接细节。

---

## 一、代理怎么配（唯一入口）

本技能**不做隐式代理切换**。需要走代理时，显式设一个环境变量：

```bash
export SKILL_HTTPS_PROXY="http://<host>:<port>"     # 例：http://127.0.0.1:7890
```

| 组件 | 行为 |
| --- | --- |
| `update-skill.py` 的 `curl_download` | 先走默认通道；**仅当该变量非空**才追加一次 `curl -x <proxy>` |
| `artifact-ops.py` 的 `ls_remote` | 先走默认 `git ls-remote`；仅当变量非空才追加一次带 `HTTPS_PROXY/HTTP_PROXY` 的尝试 |
| 手工 git 命令 | `HTTPS_PROXY=<你的代理> git ls-remote <repo> refs/heads/<branch>` |

未设置该变量时：只走默认通道，失败即停，报「已试默认通道」。**这是刻意的保守默认**——
避免在用户不知情时把流量导向本机某个端口。

---

## 二、域名 × 通道实测快照（2026-10-24，作者环境）

| 目标 | 默认通道 | 显式代理通道 |
| --- | --- | --- |
| `github.com`（主站 / `git clone` / `ls-remote`） | ⚠️ **不稳定，不可依赖**：串行 3 次可全失败，错误形态各异（`CONNECT tunnel failed 502` / `schannel: server closed abruptly` / 超时） | ✅ 200 / 0.5s；`ls-remote` 正常返回 |
| `codeload.github.com`（ZIP 包） | ✅ 200 / 1.4s | ✅ 200 / 0.93s |
| `raw.githubusercontent.com` | ✅ 200 / 1.25s | ✅ 200 / 0.16s |
| `api.github.com` / `objects.githubusercontent.com` | ✅ 200 / 404（404 属正常：无默认页） | ✅ |

**由此得出的唯一强结论**（与网络无关，属方法论）：

> 「下得了包」和「clone 得动」是两件事。**装技能一律走 `codeload` ZIP**，不依赖 `git clone`；
> 只有在需要 commit 锚点或逐文件比对时才用 git 协议。

---

## 三、端口漂移现象

同一台机器上，进程级代理端口**每个会话都可能不同**（本机观察值：55506 → 61583 → 63068）。

- 任何**写死端口**的规则都会随时失效 → 一律以 `env | grep -i proxy` 的实值为准；
- 代理软件换节点后端口也可能变 → 用前 `netstat` 复核一次；
- 正因如此，本技能把代理收敛成 `SKILL_HTTPS_PROXY` 一个入口，而不是内置某个固定端口。

---

## 四、平台 safe-delete 行为

部分客户端/环境会拦截 `rm -rf` 与 `Remove-Item`（尤其对非空目录与目录联接）。处置：

| 目标 | 正确做法 | 禁止 |
| --- | --- | --- |
| 非空目录 | Python `shutil.move` 移入 `_recycle/` | `rm -rf` |
| 目录联接（junction） | `os.rmdir`（只删联接本身） | `rm -rf` / 递归删除（会波及真实目录） |

判定联接：`os.path.islink()` 对 junction 可能为真也可能为假，稳妥用 `os.readlink()` 成功即视为联接
（Python 3.12+ 可直接用 `os.path.isjunction()`）。

---

## 五、通道判定的三条纪律

1. **串行、单目标、重复 3–5 次**：并发批量测会得出完全相反的结论
   （本机曾出现 12 线程并发经同一代理时 42 个请求全部 FAIL，串行重测几乎全 200）；
2. **结论有时效**：同一台机相隔 20 分钟，两个会话对 `git ls-remote` 的结论可以相反；
3. **不引用他人结论**：包括不引用本文件——它只说明「曾经是什么样」。

---

## 六、常见错误形态对照

| 报错 | 判读 | 处置 |
| --- | --- | --- |
| `CONNECT tunnel failed, response 502` | 代理对目标域的隧道失败 | 串行重试 3 次确认；仍失败则设 `SKILL_HTTPS_PROXY` 重试 |
| `schannel: server closed abruptly` | TLS 层被中断（多见于主站） | 同上；或改用 `codeload` |
| `curl: (52) Empty reply from server` | 上游间歇限流 | 断点续传重试（`curl -C -`）；**不要用 `--retry -o`**（会截断已下进度） |
| 下载成功但 `wc -c` 为 0 | 代理返回了空响应体 | 视为失败，换通道重试 |
