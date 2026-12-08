# tools/ · 长期保留的验收工具

这里只放**会被反复使用**的验收与诊断工具。一次性探针不要留在这里——
每加一个 `probe-xxx` 就是在给下一个读代码的人添一根拐杖。

| 工具 | 什么时候用 | 已在 CI |
|---|---|---|
| `core-parity.mjs` | `packages/core` 改了任何东西之后。它把同一批输入同时喂给 core 与 Web 现役实现，逐项比对输出——core 一旦与 Web 行为漂移就变红。已用人为改动验证过它真的会红。 | ✅ app.yml |
| `backup-roundtrip.mjs` | 改了 `app/storage.js` 或存储 adapter 之后。走真实的备份→重置→恢复闭环，并验恢复保护：**损坏的数据不得被静默覆盖**。 | ✅ app.yml |
| `check-test-registration.py` | 磁盘上的 `app/fusion/test_*.py` 集合必须等于 CI 登记集合。**漏登记不会报错，只会让人误以为「有测试 = 跑过」**——2026-10-01 就发现管道层的 6 条单测从未在 CI 执行过。已反向验证它会红。 | ✅ app.yml |
| `serve-local.py` | 在仓库根目录起本机融合服务（`--port` 默认 4178；桌面壳用的是 4199）。真实调用脚本需要一个在跑的服务。 | — |
| `check-workflows.py` | 所有 GitHub Actions 工作流必须是合法 YAML。2026-10-01 我用正则往步骤里插内容把 `app.yml` 缩进写坏，**而且提交了**，没跑真实 CI 所以没人发现；同一天在 `bundle-desktop.yml` 上又犯一次。这类错误不报错、只让 CI 莫名其妙地红，所以固化成守卫。 | ✅ app.yml |
| `check-source-encoding.py` | 源码与文档里不得有 `U+FFFD`。2026-10-02 抓到 **14 个文件**带着坏字入库，**全程不报错、测试全绿**——因为文件仍是合法 UTF-8，坏掉的只是注释、断言消息和**直接渲染给用户的厂商目录文案**。成因是 PowerShell 写 UTF-8 的老行为。`app/.fusion-runs/` **豁免**：那里是模型原始产出，坏字属于实验证据，改它就是篡改证据。已反向验证它会红。 | ✅ app.yml |
| `check-shell-bundle.py` | 确认构建出的壳**真的重新嵌入了当前 ui-dist**。2026-10-01 这一天踩了两次同一个坑：`cargo clean -p flashpoint-shell` 不加 `--release` 会移除 0 个文件、cargo 跳过重新嵌入，打出来的是上一次的前端代码。**它的边界要说清**：Tauri 2 把资源压缩后嵌入，所以它**不比对嵌入内容**，只能证明「资源表在位 + 壳比 ui-dist 新」。 | 手动（打包后） |
| `check-sidecar-contents.py` | 确认打出来的 sidecar **真的带着引擎延迟导入的依赖**。2026-12-08 查出：引擎对支付宝 SDK 与 `cryptography` 全是函数内导入，构建环境没装时 PyInstaller **不报错、只是静默不打包**——公开仓首次 CI 打出的 0.7.2 安装包，支付路由一调用就 `ModuleNotFoundError`，而 `sidecar-smoke` 照样全绿。**边界**：只证明模块在包里，不证明能跑通；清单是手写的，引擎新增延迟导入的第三方依赖时要跟着加。已用「只装 PyInstaller 的干净环境」反向验证它会红。 | ✅ bundle-desktop.yml |
| `real-model-batch.py` | **同一份材料重复采样 N 次**，把失败归类并给出「哪一类重复出现」的分布。判断某次失败是**新的契约边界**还是**偶发噪声**的唯一办法——一次样本分不清两者。key 走环境变量 `FLASHPOINT_API_KEY`；设 `FLASHPOINT_BATCH_OUT` 可把逐次结果写成 JSON 留档。 | 手动 |
| `e3-run.py` | **E3 五臂对照实验运行器**（机主 2026-10-01 裁定方向 A）。五个臂**只有方法材料不同**——任务说明、规则清单、输出格式、调用参数逐字相同，所以评分差异只能归因于「拿到的材料不同」。各臂产出**声明式检查规则**（`rule → 正则`），由 `evaluations/e3_arms.compile_checks` 编译，**全程不执行任何模型生成的代码**。key 走 `FLASHPOINT_API_KEY`。 | 手动（E3） |
| `e3-fusion-material.py` | 跑一次真实融合并渲染成 `fusion` 臂的「方法材料」。**会重试到成功为止**（单次生成是抽奖），但重试记录也如实留档——那些失败本身就是真实通路的样本。 | 手动（E3 前置） |
| `raw-field-probe.py` | **抓一份失败的原始输出**，逐字段列出所有 `path` 并标注是否在包清单内。2026-10-01 的教训：连续六批都在**没有原始输出**的情况下猜「模型在哪个字段出错」，方向从一开始就错了，而这工具一次请求就能给出答案。错误信息能定位到「哪一类失败」，定位不到「哪个字段」——后者只能看原始数据。 | 手动 |
| `probe-truncation.py` | 查「产出的文件名被写断」的真实机制：打印 finish_reason、content 长度与末尾、以及该路径在原始文本中的位置——用来区分「模型本来就写成这样」与「输出被截短」。**先看数据再下结论。** | 手动 |
| `real-probe.py` | 只用产品自己的 `probe_model()` 打一发连通检查，**不发技能材料**。排查「这个模型能不能用」最快的一枪。 | 手动 |
| `provider-ping.py` | 逐个探模型可用性。**模型可用性是易变外部状态**——2026-10-01 我拿一份三周前的记录当现状，说 `glm-4.7` 是最强可用模型，被机主当场纠正（`glm-5.3` 才是）。任何「最强模型」的说法都要先跑这个。 | 手动 |
| `real-model-smoke.py` | 想确认真实出网路径没断。跑连通检查与完整 `run`，全程如实报告。key 走环境变量 `FLASHPOINT_API_KEY`、推理设置走 `FLASHPOINT_THINKING`，**都不要当命令行参数传**（会进 shell 历史和进程列表）。 | 手动（需要服务商密钥） |
| `cdp-eval.js` | 在**真实桌面壳窗口**里求值。这是壳内验收的唯一可靠入口。 | 手动 |
| `cdp-shot.js` | 截取真实窗口画面。 | 手动 |
| `cdp-console.js` | 读窗口内的控制台与网络失败原因——排查壳内问题的第一站。 | 手动 |
| `cdp-net-watch.js` | 确认某个动作到底有没有发出请求（而不是「看起来调用了」）。 | 手动 |

桌面壳的本地验收入口在别处：`npm --prefix packages/shell run dev:verify`，
它从源码一路重建到「窗口可被 CDP 驱动」，并固化了三个会静默让你验到旧代码的坑
（`cargo build` 不重新嵌入 `ui-dist`、PyInstaller 复用分析缓存、service worker 盖住新代码）。

## 调试端口必须显式开启，且不进发布版

`9222` 的 CDP 口**只在本机验收时开**，且**绝不能进安装包**：
绑定在 `127.0.0.1` 的 CDP 没有来源校验，用户访问的任意网页都能连上去，
在应用上下文里执行代码——连 `store_get` / `store_set` 都能调，也就是用户的资料库。

两种开法（都只影响本地）：

```bash
# 方式一：构建期合并调试配置（可靠）
npx tauri dev  --config src-tauri/tauri.local-debug.json
npx tauri build --config src-tauri/tauri.local-debug.json

# 方式二：运行时环境变量（简单，但对已存在的 WebView2 进程无效）
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-port=9222'
```

`tauri.conf.json` 里**不得**出现 `additionalBrowserArgs`。
若 shell 没开调试口但 CDP 脚本要连：先结束残留的壳进程与 `msedgewebview2`（只杀本应用自己的，
别人的 WebView2 进程不要动），再按方式一重建。

## 重建 sidecar 前必须先杀掉残留进程

2026-10-01 重建时踩到：

```
PermissionError: [WinError 5] 拒绝访问：binaries\flashpoint-fusion.exe
```

PyInstaller 要覆盖旧二进制，但**端口关了不等于进程退了**——上一次实机验收留下的
`flashpoint-shell.exe` 与 `flashpoint-fusion.exe` 还挂着，句柄没释放。

```powershell
# 重建前先清干净：按名字杀本项目自己的进程
Get-CimInstance Win32_Process -Filter "Name like '%flashpoint%'" |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
```

注意：**别人的 WebView2 进程不要动**（爱奇艺等也在用），只按 `flashpoint` 名字匹配。

## 重建 sidecar 前必须先装齐引擎依赖

`app/fusion` 对支付宝 SDK（`alipay-sdk-python`）与 `cryptography` 是**函数内延迟导入**，
本机没装也不会在启动时报错。但 PyInstaller 只打包构建环境里**装得出来**的模块：
没装就不打，构建日志和装齐时长得一模一样（2026-12-08 公开仓首次 CI 打出的 0.7.2 包
就是这样缺件的）。

```powershell
python -m pip install pyinstaller==6.22.3 alipay-sdk-python==3.7.1411 cryptography
npm --prefix packages/shell run sidecar
python tools/check-sidecar-contents.py packages/shell/src-tauri/binaries/flashpoint-fusion.exe
```

## 两条会让壳内验收「验到旧东西」的坑

1. **`tauri dev` 服务的是 `ui-dist/`，不是 `app/`。** 改了 `app/*.js` 之后必须先
   `python packages/shell/assemble-web.py`，dev server 才会供新代码。
2. **`tauri dev` 下融合服务连不上，而且这是刻意如此。** dev server 的页面来源是
   `http://127.0.0.1:1430`，不在 sidecar 的来源白名单里。白名单只认
   `tauri://localhost` / `http://tauri.localhost` / `http://127.0.0.1:4199`——
   因为 `/api/session` 会把会话令牌交给任何被允许的来源，放开任意回环来源等于把资料库的钥匙递出去。
   **所以要验 sidecar 相关能力（材料清点、结构落点、连接检查、模型调用），请用打包后的应用**：
   `npx tauri build --config src-tauri/tauri.local-debug.json`，装上或直接跑
   `target/release/flashpoint-shell.exe`。纯前端交互用 `tauri dev` 验即可。

> **2026-10-02 起，调试构建的产物在 `../target-debug/`，不再与发布版共用路径。**
> 原先两者都写进 `target/release/`，于是 `tauri build --config tauri.local-debug.json`
> **把带 `--remote-debugging-port=9222` 的壳覆盖到了发布包上**——
> 交付目录里一度躺着一份带 CDP 调试口的「发布包」，任何人取包启动后 9222 可连。
> `tauri.local-debug.json` 现在显式声明 `build.outDir`，
> `tools/check-release-no-cdp.py` 会同时扫产物字节**和**这个配置，任一不对就红。

## 壳内验收的一条硬规矩

**不要从 WebView 外面打端口来证明壳内功能。** 那样只能证明服务端对，
证明不了 WebView 真的发得出请求——`index.html` 自带的那条 `connect-src 'self'`
的 CSP 就是这样潜伏了很久的：外部探针全绿，壳内全线失效。

用 `cdp-*.js` 在渲染上下文里验。`WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS` 只对**新建**的
WebView2 进程生效；若端口连不上，先确认没有旧的壳进程残留。

## 写新探针的规矩

场景性的验证脚本用完就删。要留下的是**能复跑的检查**——它要么进 CI，要么有明确的使用说明。

## 一次性探针的处理

2026-10-01 为反推 `glm-5.3` 的 `thinking` 参数形状写过 `provider-ping.py`。按本文件开头的纪律（“一次性探针不要留在这里”）它应当删除；但它同时也是**“逐个探模型可用性”这个动作的现成实现**，所以保留并在此登记用途与边界：只发最小 `max_tokens` 的探针请求，**不发技能材料**，key 只从环境变量读。

## E3 五臂实验：三个工具与两道不能省的关

| 工具 | 用途 | 花不花钱 |
|---|---|---|
| `e3-run.py` | 跑五臂（`model_only` / `a_only` / `b_only` / `concatenation` / `fusion`） | 花钱，每臂每次一次调用 |
| `e3-rescore.py` | 换更大的语料给**已落盘**的臂产出重新打分 | 零调用 |
| `e3-analyze.py` | 按**规则**分解各臂检出率（聚合检出率粒度太粗，会骗人） | 零调用 |

配置全走环境变量（`E3_DOMAIN` / `FLASHPOINT_TARGET` / `FLASHPOINT_OUT_SUFFIX` /
`FLASHPOINT_PAIR` / `FLASHPOINT_API_KEY`）。key 只从环境变量读，绝不进命令行。

### 关一：语料可测性必须**先离线判定**（`e3_bench.py`）

**跑任何真实调用之前**，先看一组「诚实正则」（写死规则知识、**不查 ground truth**）能在语料上
拿到多少检出、多少误报。基准达不到阈值 → 这个任务形态**不可测**，换臂、换次数都测不出东西。

判据写在 `test_e3_arms.py::MeasurabilityBenchmarkTests`，两道守卫：域3 必须过，
**域2 也必须过**（后者是防止这道关被我调成专门给某一个域放行的）。

> 这道关是域3 逼出来的：第一版跑完 15 次真实调用后几乎所有臂在 5/6 条规则上 0% 检出，
> 看着像「融合没用」，实际是**语料坏了**——`missing_required_field`（缺少必填字段）
> 不可正则化，正则能表达「存在」表达不了「缺少」。
> 我原来的守卫「每个变体有一行不在反例里」是**必要不充分**条件，给了假绿灯。

### 关二：续跑必须校验语料指纹

`e3-run.py` 在留档里记 `corpus_fingerprint`（规则集 + 语料正文 + ground truth 的 sha256）。
指纹不一致就**拒绝沿用旧样本**并大声告警。

> 2026-10-01 实测：域3 换语料、规则改名后重跑，运行器打印「每臂已有 3 次有效，沿用」，
> **15 次调用一次没发**，旧语料的样本原样留在留档里，而且从输出上看完全正常——
> 每臂 3 次、零失败，一切「符合预期」。**续跑机制自己把一次失效的实验固化成了结果。**

指纹算的是**实际生成的语料**，不是样本全集：超出 `per_rule` 的样本不进语料，指纹就不变
（这是正确行为，有守卫钉住）。

