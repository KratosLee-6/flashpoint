# Standards 轴审查报告

> **2026-09-25 处置**：本报告发现已逐条核验并处置，详见 [`2026-09-25-修复记录.md`](2026-09-25-修复记录.md)。
> 摘要：P0-1/2/3 ✅修复（先在审查基准实跑复现，再修，回归测试锁住）· P1-1~5 ✅修复 · P2-2/2-4/2-6/2-7/2-8/2-10/2-11/2-12 ✅处置 · P2-5/2-13 不修（理由见修复记录）。原文未改动，保留作审查证据。

> **方法论**：Matt Pocock code-review 的两条独立轴之一 —— **Standards 轴**（代码有没有按*这个仓库自己写的规范*来写）。
> 另一条轴（Spec / 是否做对了事）不在本报告范围内。
>
> **仓库**：`E:/工作/【汐构科技】/客户跟进/AI闪光点/` · 分支 `codex/fusion-audit-20260921`
> **日期**：2026-09-24
> **审查范围**：`lightpack/**/*.py`（含 tests/、tools/、scan/）、`app/*.js|*.cjs|*.py`、`app/fusion/*.py`
> （排除 `node_modules/`、`.fusion-runs/`、`__pycache__/`、`playwright-report/`、`test-results/`、`data/`）
>
> **判定顺序**：① 先读仓库自己的规范文件 → 代码违背它就是**违规**（硬引用）；
> ② 规范没覆盖的地方用 Refactoring ch.3 的 12 个 code smell 基线 → 标 **possible X**（判断题）；
> ③ 每条都必须带引用（规范条目原文 **或** 命名 smell + 文件:行号），没引用的发现已删除。

---

## 规范文件清单（读了哪些）

| 规范文件 | 规模 | 本轴把它当权威的部分 |
|---|---|---|
| `AGENTS.md` | 11 行 | 仓库归属、版本与验收分离、要跑哪些测试、历史文档「annotate current status rather than silently rewriting past evidence」、测试证据必须用合成内容 |
| `lightpack/README.md` | 857 行 | 封装标准五条硬要求、安装确认三条硬设计、坑 1–9（含坑 3 / 坑 6 / 坑 9）、沙箱两条硬纪律、排序两条硬约束与「去重人数」口径、上传必检九类检查与闸门、演示数据清理、换代重测的诚实边界 |
| `lightpack/docs/权限规范.md` | 144 行 | 权限六字段写法、`~` / `$INSTALL_DIR` 语义、越界/提醒/声明过宽三档、检测器纪律「宁可漏报、不误报」 |
| `app/fusion/README.md` | 151 行 | 四个命令的边界、材料与状态（只读、失败即拒绝不静默截断）、输出契约、schema v4 / 协议修订 5、证据审查接口与字段约束 |
| `app/fusion/DIRECTION-RULES.md` | 103 行 | `direction-rules-v1` 算法与计分、模型/程序分工、指纹与重算、CLI 用法 |
| `app/fusion/JEV-AGENT.md` | 67 行 | Jev 子代理职责边界、「始终保持」的五个标志位、凭据只存文件路径、两步调用与确认指纹 |

补充读取（不是规范，是判据来源）：`app/README.md`（App 与融合底座的对外声明）、`app/fusion/VERIFICATION.md`、`lightpack/sdk/manifest.schema.json`、各 `test_*.py` 的断言文本。

**本次实跑记录（用于核对「文档里的承诺还成立吗」）**

| 命令 | 结果 |
|---|---|
| `node --test app/runtime.test.cjs app/app.test.cjs app/storage.test.cjs`（AGENTS.md:9 指定） | **33/33 通过** |
| `python app/verify_build.py` | **PASS**，缓存指纹 `b09dc8586ba6c865`（与 JEV-AGENT.md:60 记载一致） |
| `python -m unittest app.fusion.test_fusion app.fusion.test_directions app.fusion.test_server` | 66 项：**1 项 `WinError 10053` 连接中断**（`test_package_upload_http_is_bounded_authenticated_and_separate_from_model_sending`）—— 正是 JEV-AGENT.md:62 已如实记录的既有 Windows 抖动，不算新违规 |
| `python lightpack/scan/selftest.py` | **夹具 3/3 · 引擎断言 6/6**（与 README:720 一致） |
| `lightpack/tests/test_*.py` 全跑 | devicekey 18/18 · consent 29/29 · signals 30/30 · ranking 27/27 · sandbox 20/20 · retest 40/40 · auth 12/12 · jobs 18/18（与 README:225/349/434 的记载一致） |

> 也就是说：**仓库现有的全部自测都是绿的**。下面三条 P0 都能在「全绿」的状态下原样存在 —— 它们全部落在测试没覆盖的接缝上（并发、跨模块口径、规范里推荐但没跑过的写法）。

---

## P0 发现

### P0-1 `scan/scanner.py` 用模块级全局 `findings` 承载一次扫描的全部结论 → 并发扫描互相串台，实测能把**恶意包判成 PASS（0 阻断项）**，也能把干净包**误判成 BLOCK**

**规范原文（违规对象）**

- `lightpack/README.md:617`：「`scan/scanner.py` —— 打包上台前的闸门。**未过检不许上台；有阻断项也不许上台。**」
- `lightpack/README.md:737-746`（平台侧闸门六步实测）：第 ⑄/⑅/⑹ 步明确要求「扫 evil-fixture → BLOCK（阻断项 22）→ 扫完再推 → 403（有阻断项，仍不许上台）」。
- `lightpack/README.md:713`：「| `packs/huayu-eval` | PASS | **不能误拦干净包**（提醒数还有上限，防噪音失控）|」
- `lightpack/README.md:709`：「安全扫描器最怕的不是漏报，是**「改了一版之后悄悄不灵了」**。」

**位置**

- `lightpack/scan/scanner.py:38` — `findings: list[dict] = []`（**模块级全局**，`add()`/`hit()` 都往里 append）
- `lightpack/scan/scanner.py:319` — `scan()` 第一行 `findings.clear()`
- `lightpack/scan/scanner.py:349-361` — `verdict` / `blocking_count` 由**这个共享列表**算出
- `lightpack/server.py:24` + `:1400` — `ThreadingHTTPServer`（**每个请求一个线程**）
- `lightpack/server.py:111` — `import scanner as secscan`（**全进程唯一模块实例**）
- `lightpack/server.py:510-517` — `run_scan()` → `secscan.scan(d, run_external=True)`
- `lightpack/server.py:1005-1011` — `POST /api/scan`（无鉴权，任何人可并发触发）；`server.py:1152` 每个包一个「扫一遍安全」按钮

**实跑证据（本次在本机复现，全部用只读夹具 + 临时目录）**

```
# ② 并发：恶意夹具 + 干净包同时扫（5 轮结果一致）
第 1 轮： evil=('BLOCK', 28, 37)   clean=('BLOCK', 28, 48)
串行对照： evil BLOCK 28 / clean PASS 0          ← 干净包被污染的 findings 误判成 28 个阻断项

# ③ 决定性：恶意夹具（去掉 manifest.json，阻断项全部来自内容扫描）串行 BLOCK 25
  并发清空 0.3× → verdict=BLOCK blocking_count=15
  并发清空 0.7× → verdict=PASS  blocking_count=0   ← ⚠️ 恶意包被判可通过
  并发清空 0.9× → verdict=BLOCK blocking_count=13

# ④ 结构合法的恶意包（manifest/permissions 六字段齐全）串行 BLOCK 7
  并发期间 blocking 从 7 掉到 2（隔离出的文件级阻断项被另一个请求的 clear() 抹掉）

# ⑤ 服务端缓存明细也会被抹掉：verdict=BLOCK / blocking_count=28 / findings=0
```

**后果**：`gate_check()`（`server.py:553-568`）只看 `scans.json` 里的 `verdict`；一次 `PASS` 之后 `publish_hashes()` 还会把这个包登记成「平台发布的版本」（`server.py:546-547`）——**闸门放行 + 防刷基准被污染**。反方向（干净包被 BLOCK）则直接违背 README:713 的回归断言。

**修法（不带抱怨）**：把一次扫描的状态做成**实例**而不是模块全局 —— `scan()` 内部持一个局部 `list`，`add()`/`hit()` 改成闭包或传入；或给 `scan()` 加 `threading.local()`。最省改动：`scan()` 里保存/恢复模块全局（`saved, findings[:] = findings, []` 不可靠），推荐直接改签名：

```python
def scan(root, run_external=True):
    findings = []                      # 每次调用自己的账本
    def add(check, sev, path, line, evidence, why, fix, root): ...
```
并顺带给 `test_*`/`selftest.py` 加一条并发回归：两个线程各扫夹具一次，断言两组结论与串行一致（现有 `selftest.py` 只做串行，测不到这一类）。

---

### P0-2 「哪些文件要分发」有两套实现，`server.pack_files()` 与 `signals.pack_hashes()` 口径不一致 → **诚实安装被静默降级为 UNVERIFIED**，理由还把锅甩给作者

**规范原文（违规对象）**

- `lightpack/README.md:80`（封装标准五条硬要求之 5）：「| 5 | **分发物必须干净** | 排除 `__pycache__` / `*.pyc` / `.git`（坑 3）|」
- `lightpack/README.md:446`：「地面真值：「安装并跑通」        ← 最难伪造，也是唯一真正在意的结果」
- `lightpack/README.md:579-585`（换代重测状态表同样的诚实口径）：数字必须能对上证据，「平台把假设当事实写进报告，就是在编数据」。

**位置**

- `lightpack/server.py:146-163` — `pack_files()`：`SKIP_DIRS = {__pycache__,.git,.venv,venv,node_modules,.idea}`、`SKIP_EXT = {.pyc,.pyo,.pyd,.log,.tmp}`、`SKIP_NAMES = {.DS_Store,Thumbs.db}` → 这就是 `manifest._payload_files`，**agent 只下载这些文件**（`agent.py:186-201`）
- `lightpack/server.py:757-766` — `publish_hashes()` → **改用** `signals.pack_hashes(d)`
- `lightpack/signals.py:61-72` — `pack_hashes()`：只跳过**目录** `{__pycache__,.git,.svn,node_modules,.venv,venv}`，**不跳任何扩展名/文件名**
- `lightpack/signals.py:116-124` — `missing = [k for k in published if k not in ph]` → `reasons.append("缺少平台发布的文件…")`
- `lightpack/signals.py:257` — `lvl = "VERIFIED" if chk["ok"] else "UNVERIFIED"`（0.6 → **0.3**，且 `can_bred=False`）

**实跑证据**

```
分发物 (server.pack_files):      ['SKILL.md', 'run.py']
发布基线 (signals.pack_hashes):  ['.idea/workspace.xml', 'SKILL.md', 'notes.tmp', 'run.log', 'run.py']
基线里有、却从不分发的文件:      ['.idea/workspace.xml', 'notes.tmp', 'run.log']

诚实安装被判定 ok = False | reasons = ["缺少平台发布的文件：[…]"]
```

**后果**：任何包含 `.log` / `.tmp` / `.DS_Store` / `.idea` / `.svn` 的包，只要它通过 `pack_files()` 被分发，它的**每一次诚实上报都会被扣到 UNVERIFIED**（权重 0.3、换不到繁殖权），而理由文本说的是「缺少平台发布的文件」——**它其实是被平台自己排除掉的**。作者无从自查，测试也测不到：`lightpack/tests/test_signals.py:35` 与 `:52` 两边都用同一个 `pack_hashes()`（发布的基线 = 上报的哈希），这个接缝在夹具里永远对不上。

**修法**：把「分发物清单」收敛成**一个**权威函数（建议 `signals` 里定义、`server.pack_files()` 复用它，或反过来），让 `publish_hashes()` 与 `manifest._payload_files` 用同一份 `rel` 列表；并把 `test_signals.py` 的 `published` 改成走 `server.pack_files()`-派生的哈希，加一条「含 `.log`/`.DS_Store` 的包上报后仍为 VERIFIED」的回归。

---

### P0-3 声明里的 `~` 和代码里的 `~` 不是同一个字符串 → **完全按 `docs/权限规范.md` 写的干净包被判 critical 越界**，同一份声明还被判「声明过宽」（自相矛盾）

**规范原文（违规对象）**

- `lightpack/docs/权限规范.md:44`：「| `fs:read` / `fs:write` | 路径 glob | `~` 展开为主目录；`$INSTALL_DIR` 指包自己的安装目录 |」——即**声明写 `~/Pictures/**` 是规范推荐写法**（`:27` 的例子、`:101` 的 overbroad 说明都建立在它之上）。
- `lightpack/docs/权限规范.md:95`：「它的纪律是**宁可漏报、不误报** —— 误报会让我们流失作者。」
- `lightpack/README.md:695`：「> **纪律：高精确度、低召回。** 误报会让包作者流失，那比漏报几个越界严重得多。」
- `lightpack/README.md:713`：「**不能误拦干净包**」。
- `lightpack/docs/权限规范.md:130`：「退出码 `0` = 通过，`1` = 有阻断项。**扫描不过，包上不了台。**」

**位置**

- `lightpack/scan/permissions.py:152-169` — `match_path()`：只把 **pattern** 的 `~` 展开成真实主目录（`:158-159`），**actual 一侧从不归一化**
- `lightpack/scan/pyast.py:197-198, 205-213` — AST 引擎产出的路径**恒为字面 `~` 形式**（`Path.home()` → `"~"`；`A / B` → `"~/…"`；`os.path.expanduser("x")` 直接返回 `x`）
- `lightpack/scan/permissions.py:404-413` — 判定 `ok = match_path(allowed, val)`，失败即 `permission-violation` = **critical**；`:425-435` 用**同一个原始 `val`** 判定 `used` → 于是同一份声明又进了 `permission-overbroad`
- 同样的非归一化逻辑在旧的正则引擎 `permissions.py:210-295` + `_path_from():143-148` 里也有一份 → 两个引擎**都**有这个问题

**实跑证据**（干净包：声明 `fs:read: ["~/Pictures/**"]`，代码用文档推荐的两种写法读图片目录）

```
① AST 引擎抽出：fs:read = '~/Pictures/a.txt'  resolvable = True
② permissions.check 的结论：
   [critical] permission-violation: ~/Pictures/a.txt (run.py:10)
              why=用了 fs:read = ~/Pictures/a.txt，但 manifest 只声明了 ['~/Pictures/**']
   [low]      permission-overbroad: ~/Pictures/**   why=声明了 fs:read=~/Pictures/** 但代码里没用到
③ 结论： BLOCK（1 个阻断项）
④ 声明模式被展开成 C:/Users/Admin/Pictures/**，而实际值仍然是 ~/Pictures/a.txt
```

**后果**：① 任何按规范写 `~/…` 声明的包**直接上不了台**（这是最容易立刻伤到真实作者的一条）；② 同一个包里同时出现「越界」与「声明过宽」两条互斥结论，报告自相矛盾，作者不知道信哪条；③ 夹具也失去了鉴别力 —— `scan/testdata/overreach-skill` 之所以「5 类全抓」，部分原因是 `~` 形式**本来就一律判越界**（`selftest.py:141` 的 `len(v2) == 5` 无法区分「声明内放行」与「声明外拦截」）。

**修法**：把归一化放在**入口**而不是 pattern 上 —— 在 `match_path()` 开头先把 `actual` 的 `~` 展开（`actual = str(Path(actual).expanduser())` 或 `str(Path.home()) + actual[1:]`），或在 `pyast.extract()` / `_extract_usages_regex()` 出口统一把 `~/…` 折成绝对路径；同时让 `used.add((cap, val))` 记归一化后的值，并补一条夹具：**声明 `~/Pictures/**` + 读 `Path.home()/"Pictures"/"x"` 必须 PASS**（现在没有任何一条测试覆盖这个方向）。

---

## P1 发现

### P1-1 安装确认的**负面板**在「有静态解析不出的读取」时，仍然给全量否定保证

- **规范原文**：`lightpack/README.md:290`：「**修法**：每条否定断言都必须由**静态检测结果**背书，而不是由声明背书。」；`lightpack/docs/权限规范.md:71-74`：「`open(image_path, "rb")` | 路径来自函数参数 | ⚠️ 提醒（**不拦**，见下）……**最后一行很重要**：如果你把路径当参数传进来，静态分析看不出来。这不拦，但会进「提醒」栏让人复核。」
- **位置**：`lightpack/agent.py:160` 只把 `permission-violation` 交给文案（`[f for f in findings if f["check"] == "permission-violation"]`）；`lightpack/consent.py:209-227` 的负面板**只看这份 violations**，只要它为空就断言「✗ 不会读你声明范围之外的任何文件」「✗ 不会读 SSH 密钥、云平台凭据、浏览器数据」。而 `permissions-unresolved`（medium/low，含义是「可能没问题，也可能越界」）**一条都进不来**。
- **后果**：一个把路径当参数传进去的包（规范明确说这种情况**看不出来**），在用户面前拿到的是「不会读你声明范围之外的任何文件」——正是 README:272-289「坑 9 · 负面板差点给用户假的安心」要根除的那种假安心，只是换了个入口。
- **修法**：`local_check()` 把 `permissions-unresolved` 一并带回；`describe()` 在这些条目存在时，把对应否定断言降级为「⚠️ 有 N 处读取的路径静态解析不出（file:line），无法排除」；测试里补一条「有 hard unresolved → 不许出现『不会读你声明范围之外的任何文件』」。

### P1-2 `install_job(consents=None)` 的**默认值是跳过整道安装确认**

- **规范原文**：`lightpack/README.md:265-269`（三条硬设计）：「| 2 | **无交互时默认拒绝** | 静默安装别人的代码是最糟的默认值。要装请在前台跑，或显式 `--yes` |」
- **位置**：`lightpack/agent.py:166-168`（`consents: "consent.Consents | None" = None`）、`:214`（`if consents is not None and consents.needs(...)` —— 传 None 时**整段授权逻辑被跳过**，直接进 install）
- **后果**：防线第③道（`README.md:229-233`：前两道是「机器对不对」，这一道回答「人知不知道」）在默认参数下不存在；任何将来复制这段签名的调用方都会默认拿到「不询问」。当前的 CLI 恰好总是传入，所以是**可绕**而非已破。
- **修法**：去掉默认值（必填参数），或 `consents is None` 时按「未取得同意」处理并 `return refused="no-consent"`；与 README 的「默认拒绝」对齐。

### P1-3 界面文案宣称「只有 `VERIFIED` 以上才计入独立性」，代码与测试恰恰相反

- **规范原文**：`lightpack/README.md:787-794`（坑 6）：「**「在线阈值比心跳间隔还短 → 界面长期撒谎」**……> 界面撒谎比不显示更糟——用户会去修一个根本没坏的东西。」（这是本仓自己定的「不许对用户说错话」条款）
- **位置**：`lightpack/server.py:1123`（界面标题）`④ 信号（防刷分级 · 只有 VERIFIED 以上才计入独立性）` ↔ `lightpack/signals.py:44-45`：`"UNVERIFIED": {"weight": 0.3, "distinct": True, …}`；`lightpack/tests/test_signals.py:183` 更是**把这件事写成断言**：「真实独立终端 4 个（bob/carol/dave/erin）」——carol（10ms verify）与 dave（哈希不符）都是 UNVERIFIED，却被算成独立终端。
- **判定**：以代码+测试为准，**错的是那句界面文案**（另外 `pack_stats()` 的 `score` 也把 0.3 计进去，界面同一行却写「真算数的独立终端」）。这是判断题，但方向明确。
- **修法**：文案改成「`UNVERIFIED` 及以上计入独立性（权重 0.3 / 0.6），只有 `AUDITED` 能换繁殖权」；或把 `UNVERIFIED` 的权重在界面单列出来，让「独立终端数」与「得分」不再被读成同一件事。

### P1-4 信号账本：非原子写 + 读取端静默吞异常 + 无锁，一旦写坏就**静默清空**（而本模块自己说这等于安全漏洞）

- **规范原文/自述**：`lightpack/signals.py:204-209`（模块自述）：「**这不只是显示问题** —— 规则②③靠读历史信号判断「这台终端装过没有」，记录一丢，同一个终端在重启后再装一次就又能算分（安全漏洞）。」
- **位置**：`lightpack/signals.py:192-195`（`self.path.write_text(...)`，**非原子、无锁**）；`:181-188`（`except Exception: pass` —— 文件损坏时静默当空账本继续跑）；对照 `lightpack/server.py:137-141` 的**原子写**（`tmp.replace(p)`）；触发路径 `lightpack/server.py:700-704`（`grade_signal_for` 在 `_LOCK` 之外）、`:1001-1003`（`POST /api/signals/social` → `record_social`，无任何防护，且 `ThreadingHTTPServer` 并发）
- **后果**：进程被杀在 `write_text` 中途、或两个请求同时保存 → `signals.json` 变半截 → 下次启动静默读成空 → **同一终端可以重新计分、SAME_OWNER/REPEAT 规则失效**，且界面不会说任何话。
- **修法**：把 server 的 `save()`（`tmp` + `replace`）提成共用工具给 `SignalBook._save()` / `Consents.save()` / `WeightStore.put()` 用；`_load()` 解析失败时**不要** `pass`，改成明确的启动告警（或把坏文件改名保留 + 退出），并给 `SIGNALS` 加与 `_LOCK` 同级的保护。

### P1-5 `tools/reset_demo.py` 的在线窗口 30s ≠ 平台的 45s，注释还写着「保持一致」

- **规范原文**：`lightpack/README.md:543`：「在线终端一律保留。（坑：`terminals.json` **没有** `online` 字段，它是服务端按 `last_seen` 实时算的——一开始这里读那个字段去判断「别删活着的」，永远读到 `None`，等于这个保护从没生效过。）」；`README.md:790-792`（坑 6 修法）：「**在线阈值必须 > 轮询间隔**（改成 **45s** 并做成 `SHINEHUB_ONLINE_WINDOW` 可配）。」
- **位置**：`lightpack/tools/reset_demo.py:75` `ONLINE_WINDOW = 30   # 与 server.py 的 ONLINE_WINDOW 保持一致` ↔ `lightpack/server.py:776` `os.environ.get("SHINEHUB_ONLINE_WINDOW", "45")`（`create_jobs` 同一默认值见 `:579`）
- **后果**：30–45 秒前刚心跳过的终端，在平台界面里是**在线**，但在清理脚本眼里是「长期离线/较旧」→ 会被删。README 明说「在线终端一律保留」，且这是同一个坑（保护看起来在、其实不按平台口径）。另外脚本完全忽略 `SHINEHUB_ONLINE_WINDOW`，两边永远无法真正同步。
- **修法**：`from server import ...`不值得（脚本要独立）→ 直接读同一个环境变量、默认值改 45，并把注释改成「默认与 server.py 的 `SHINEHUB_ONLINE_WINDOW` 同源」；再在 `--apply` 输出里打印实际使用的窗口秒数。

---

## P2 发现（可精简）

1. **possible Duplicated Code** —「哪些文件算分发物 / 该跳过」在库里写了 5 处、口径还各不相同：`server.py:152-154`（含 `.log/.tmp/.DS_Store/.idea`）、`signals.py:64`（只有目录）、`scan/scanner.py:130` `BAD_DIRS`、`scan/pyast.py:633`（多 `.tox`）、`scan/permissions.py:30`（只挑文本扩展名）。**与 P0-2 同源**，修 P0-2 时一并收敛成一份常量。
2. **possible Speculative Generality** — `lightpack/server.py:49` `WEIGHTS = ranking.WeightStore(DATA / "weights.json")` 创建后**全库无任何读取**（`feed()` 在 `:85` 现算；`ranking.WeightStore.put()` 只有 `tests/test_ranking.py:149` 在用）→ `data/weights.json` 永远不会被平台写出。要么接上落盘，要么删掉这个实例并注明「权重每次都现算、不落盘」。
3. **possible Duplicated Code** — `/api/state` 与 `/api/packs` 各拼一遍 `_scan` 摘要：`server.py:789-793` vs `:925-928`（字段还不一样：后者缺 `scanned_at`）。抽一个 `def scan_brief(pack_id)`。
4. **possible Mysterious Name** — `scan/permissions.py:200`：`if re.search(r"(PACK_DIR_VALUE|varmap\[)", rhs): continue` —— 这是在 RHS 源码文本里搜「PACK_DIR_VALUE」这个**字面字符串**，与上一行的 `p != PACK_DIR_VALUE` 语义重复，等于永假分支。删掉或改成明确意图。
5. **possible Duplicated Code（跨模块平行实现，逐个比对结果）** — 同一逻辑在两处各写一份：JS 的 blob 下载 ×3（`app/app.js:171-174`、`app/fusion-ui.js:15-18`、`:19-22`）；「拒绝覆盖的 JSON 写盘」×2（`app/fusion/__main__.py:12-18`、`app/fusion/jev_agent.py:199-204`）；「拒绝重复键的 JSON 解析」×2（`app/fusion/engine.py:63-80`、`app/fusion/deliverables.py:80-105`）；sha256 包装 ×2（`app/fusion/packages.py:34-35`、`deliverables.py:41-42`）；读环境变量的正则 ×2（`scan/permissions.py:184-185`、`scan/scanner.py:252-254`）；「安全保存 JSON」×4（见 P1-4）。要不要合并是判断题，但**同一个库内同名同义函数各写一遍**，改一处必然漏一处。
6. **可能误导用户的文案** — `lightpack/agent.py:496,499` 让用户「删掉 `base/state.json` 重新注册」，而状态文件名是 `terminal.json`（`agent.py:46` `STATE_FILE = "terminal.json"`，README:30 也写 `~/.shinehub/terminal.json`）。用户按提示删不到东西。改用 `STATE_FILE` 拼接。
7. **possible Mysterious Name / 明显笔误** — `lightpack/tools/reset_demo.py:137`：`min(a.keep_jobs, a.keep_jobs)`（应为 `min(a.keep_jobs, len(rows))`）→ 报告会说「保留 5 条」而实际只有 3 条。
8. **规范条目与实现的细小差距** — `app/fusion/JEV-AGENT.md:9` 要求「**始终保持** `requires_main_agent_review=true`、`preserve_all_materials=true`、`automatic_filtering=false`、`executed=false`、`value_verified=false`」，而失败回执 `app/fusion/jev_agent.py:270-273` 只写了后三个。补上前两个（或把规范条目改成「成功回执」）。
9. **规范文件之间/与代码的状态过期**（判断题，按 `AGENTS.md:5` 应「annotate current status rather than silently rewriting past evidence」）— `app/fusion/DIRECTION-RULES.md:3`「尚未接入工作台 UI」（但 `app/fusion/README.md:108-112` 与 `server.py` 的 `context` 路由已把 `rule_directions` 送进 App），`:75`「包快照升级为 schema v2」（现状是 `engine.py:135` `schema_version = 4`、`app/fusion/README.md:123` 已声明 v4）。建议就地加一行「2026-09-24：状态已变更，见 README」而不是改写正文。
10. **两套相反的纪律同库并存**（判断题）— `scan/scanner.py:8`「**宁可误报也不放过**：漏掉一个木马比多报十次更糟」 vs `lightpack/README.md:695` / `docs/权限规范.md:95`「**宁可漏报、不误报**」。两条都有道理（面向威胁 vs 面向作者），但读代码的人分不清哪条管哪层；建议在 `scanner.py` 顶部注明「本文件的取舍只适用于威胁类检查；权限越界部分按 `permissions.py` 的高精确度纪律」。
11. **判断题：`None` 被当成「退出码合格」** — `signals.py:154`：`if proof.get("verify_exit") not in (0, "0", None)`，与本模块自述 `:95`「**ok 只由强证据决定**：…verify 退没退 0」不一致（缺失即放行）。要么补齐「必须显式给 0」，要么在注释里说明这是为兼容旧版 agent。
12. **判断题：部分下载失败仍继续 install/verify** — `agent.py:189-205` 只在 `got == 0` 时判失败；缺 1 个文件也照样执行 `install.py`/`verify.py`（凭据在解析上会被 P0-2 降级，但代码已经跑过了）。与 README:768-772（坑 3）「install 是前置条件，非 0 立刻判 FAILED」是同一个原则：前置条件不满足不该继续。
13. **判断题：`app/seed.js` 里带真实本机路径**（`C:\Users\Admin\.claude\projects\…`）且已入库。`AGENTS.md:11` 的原文是「Fixtures and screenshots must use synthetic content; never upload user browser profiles or private seed in test evidence」——**它管的是测试证据与插件仓**，App 自己的 seed 是否算越界要 KX 判；若要收紧，`build.py:37-49` 读 7 个规划目录 `*.md` 全文进 seed 这条也一并决定。

---

## 本轴 worst issue

**`scan/scanner.py:38/319/349-361` 用模块级全局 `findings` 承载一次扫描的全部结论，而平台是 `ThreadingHTTPServer`** —— 两个扫描请求（界面里就是两次「扫一遍安全」点击）会共用同一个列表：`scan()` 开头的 `findings.clear()` 会把另一个请求已判定为 critical 的发现整批抹掉。本机实测：一个串行结论为 **BLOCK / 25 个阻断项**的恶意包，在并发期间被判成 **PASS / 0 阻断项**；同一个机制反向也让串行为 **PASS / 0** 的干净包（`huayu-eval`）被报成 **BLOCK / 28**。它直接推翻 `lightpack/README.md:617` 那条铁律「**未过检不许上台；有阻断项也不许上台**」，并且因为 `run_scan()` 在 `verdict == "PASS"` 时还会 `publish_hashes()` 登记发布哈希（`server.py:546-547`），放行一次就连防刷的比对基准一起污染。

> 次席（对诚实作者立刻见血，建议同批修）：**P0-3** —— 声明写 `~/Pictures/**`（`docs/权限规范.md:44` 的规范写法）的干净包，被静态检测判成 critical 越界 + 声明过宽，直接上不了台。
