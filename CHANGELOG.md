# 更新日志 / Changelog

> 版本单一源：`app/VERSION`（34 号文 M0-2）。历史版本摘要回填自 `app/RELEASE-*.md`；
> 自 0.5.0 起每个发布版本在本文件记录，RELEASE-*.md 保留作详细发布说明与启动手册。

## [0.7.2] · 2026-11-22 · 官方 Skill 自检收口：支付合规四接口 + A402 按量付费模块

- **官方自检双产品收口**：接入支付宝官方 alipay-aipay Skill（v1.8.7）的 integration/onboarding
  流程与 implementation audit。webpay 自检修 4 缺口（官方审计逐项确认后实装），aipay 新增
  A402 全协议模块。两产品官方收口均「部分通过」（仅沙箱通道待配，不阻塞产品开通）。
- **支付合规四接口**（server.py 新路由，官方审计驱动）：退款 alipay.trade.refund（幂等
  out_request_no）、退款查询 fastpay.refund.query、关闭交易 trade.close、异步通知入口
  /pay/notify（RSA2 验签→字段校验→主动查单复核→幂等解锁）+ 下单可选 notify_url + 
  /pay/return 本机回跳结果页（页面不信任回跳参数，仅服务端查单确认）。
- **A402 按量付费模块** fusion/aipay_metered.py：402 Payment-Needed 账单（商家签名
  protocol/method 两层）→ Payment-Proof 验付（active 校验）→ 幂等履约（订单仓库四端口，
  锁内只生成一次资源）→ fulfillment.confirm → Payment-Validation 回执；生产模式预下单
  出 amtPaymentLink；配置缺失整体惰性停用。
- **测试**：pay 路由 17/17（新增 9）、aipay_metered 10/10（402 形状/验付/幂等/订单仓库）、
  fusion 全量 740 通过、node 38 通过、verify_build PASS。
- **已知边界**：签约（AI 网页应用收款）被账号级风控拦截；11-24 官方客服答复「经综合评估，
  当前账户无法开通对应的产品」。（11-29 更正：此处原写「申诉进行中」，当时未经核实。）
  沙箱配置已于 11-23 走官方通道完成，AIPAY 代码开发校验「通过」。

> **2026-12-08 补记（完整项目公开当日，随 CI 修复入库，版本号未变）**
> - **安全修复**：`fusion/jail.check_no_reparse` 此前先 `resolve()` 再 `stat()`，会穿透符号链接 / junction，
>   对 reparse point 的拦截从未生效（公开仓 CI 的 Windows 特权构建机抓出；本机因无开发者模式，该用例一直跳过）。
>   现改为 `resolve()` 前对原始路径及各级父目录逐级 `lstat`。
> - **构建修复**：桌面打包的 sidecar 构建补装 `alipay-sdk-python` 与 `cryptography`——引擎为函数内延迟导入，
>   构建环境缺依赖时 PyInstaller 不报错、静默不打包，支付路由与 A402 模块随安装包缺件；
>   新增 `tools/check-sidecar-contents.py`，打包前断言这些依赖确实在包里。
> - **CI 补齐**：3 个测试模块（pay 路由 / A402 / 运行历史）登记进 `app.yml`——此前从未在 CI 执行过；
>   Windows 输出统一 UTF-8；`unittest -v` 参数位置修正。公开仓缺独立发售成品包时的测试口径见该仓 `AGENTS.md`。

## [0.7.1] · 2026-11-14 · 碰撞自动重试 + 漂移探针（实机验收对策版）

- **碰撞自动重试**（实机验收 installed-070-accept 确认的头号体验问题）：服务端
  `is_contract_failure` 把契约形状类失败标 `job.retry_contract`（特征串与
  contract.py 固定校验文案同源，额度/网络/配置类不标）；客户端自动重试 ≤2 次
  （复用原请求参数、密钥沿用本次会话、UI 明示进度）。系统性模型漂移救不了，
  但把手动点三次变成点一次。playwright 2 条新测试锁定语义。
- **模型推荐**（机主裁定：用户自选+推荐）：服务商选择处加实测推荐与漂移提示。
- **供应商漂移探针** `tools/provider-drift-probe.py`：连通 + 迷你契约形状遵循
  两级检测。首轮流档 drift-2026-11-14：v4-pro/flash/M3.1-Flash 浅层形状 9/9、
  glm 429——**漂移在长上下文多任务输出的深层，浅层探针测不出**（边界入档）。
- 实机验收发现一并入档：供应商侧漂移（v4-pro 独立形状 11-07 可用 → 11-14
  5/5 挂）、deepseek-flash 长 JSON 产物不完整、glm 周限额机制。

## [0.7.0] · 2026-11-14 · 效果验证结论版（48 号文 V1→V3 收口）

- **版本线**：VERSION 单一源八载体对齐，verify_build PASS
- **NSIS**：`flashpoint_0.7.0_x64-setup.exe`（10.94 MiB，sha256 `be878024…430f00`）——
  sidecar 源码重建（含 P1-D/P0-B 变更）、cargo 9 条、check-shell-bundle、sidecar
  三副本逐位一致（1884e9a6）全过；**静默安装验收：安装版 sidecar 与仓库构建
  逐位一致**；构建环境事件如实入档：`.cargo` 目录被外部删除，已恢复 shim +
  rsproxy 镜像 + 显式禁代理三步抢修（残值 ProxyServer=127.0.0.1:7890 被 libcurl
  拾取，ProxyEnable=0 亦然）

> 本版回答产品的核心问题：「碰撞出来的新 Skill 是否真的更好」。答案经四包对×五臂×n=5
> 五基线对照（deepseek-flash 执行，判分器 v4-pro 冻结生成）钉清——**融合材料优势=
> 条件性成立**，五前提全部由反例数据实证。诚实边界：没有「融合普遍更好」这回事。

### 效果验证结论（本版的核心资产）

- **成立面**：在「需要两个母包知识相乘」的任务上，融合材料形态显著优于一切
  对照形态——融合臂跨执行模型 10/10 满分（v4-pro 2/2 + flash 3/3 + 5/5），
  四个对照臂（单包 A/单包 B/拼接/裸模型）全程 0 分（60+ 次）。
- **边界面**（每条都有专设反例对）：单包自含任务上融合摘要劣于母包全文（④对）；
  可被常识猜中的规则不构成泄漏面（③对天花板污染作废）；材料规模超出执行模型
  产物完整性边界时五臂全灭（②对）；判分期望必须锚定证据引文原文、碰撞证据
  引文必须完整（V1 教训跨批复认）。
- 产品呈现：交付物页新增实测边界说明——`value_verified=false` 的准确含义是
  「没有对照数据证明比父包好」，不是「流程没走完」。

### 产品修复与增强（审计驱动，机制深检报告 mechanism-audit-20261114）

- **P1-D**：`plan_context` 把双方能力摘要与候选证据引文并入 plan——此前
  `file_prompt` 只序列化 plan、摘要在 ctx 顶层模型根本看不到，物化 derived
  候选拿不到母包知识（46 号文「+双方能力摘要」形同虚设）。物化 derived 候选
  的成功率由此直接受益。
- **P0-B**：碰撞完成附加 `evidence_stats`（引文条数/最短/中位/最长/总字数）——
  只记录不拦截（长度≠信息量），供审查碰撞质量与切片任务可用性。
- **实验链完整性闸**：`five_arm.run_once` 缺声明产物 → `incomplete`（对齐产品
  integrity 语义，不再静默 graded 0）；`--ceiling-probe` 天花板预检（46 号文
  阶段 0 落地，污染任务五臂零消耗）。
- **执行载体**：deepseek-flash（机主指示 V4.1-flash 1017）定型为跑批/物化执行臂；
  判分器生成用 v4-pro（flash 写长 JSON 不完整）。

### V1/V2 实验收口（证据全部入档，不改变结论的诚实性）

- V1 切片扩量：两项根因修复后 judgment A 实质复现 3/4 有效对（初版"未通过"
  被审计翻案，过程全留档）。
- V2 五基线四对全量：flash 115 次 + v4-pro 12 次（含 4 次契约如实拒绝），
  原始档案、判分器冻结件、参照包、预注册与判定文档全部入库。
- 机制深检：两条实验链与产品链的守卫差异、引文门槛边界、材料构成缺口全部
  定性并有处置记录。

## [0.6.1] · 2026-11-09 · 修复与实验收口版

- **版本线**：VERSION 单一源八载体对齐，verify_build PASS
- **NSIS**：`flashpoint_0.6.1_x64-setup.exe`（10.94 MiB，sha256 `09bce506…f1a8869`）——
  sidecar 源码重建（Python 源零变更、纯重编）、cargo 9 条、check-shell-bundle、
  sidecar 三副本逐位一致全过；**静默安装验收：安装版 sidecar 与仓库构建逐位一致**
  （c94e388f…）；sidecar 真实模型碰撞验收不重跑——算法源码较 0.6.0 零变更，
  可复用性已由 0.6.0 留档（installed-060-algo-reuse-proof.json）
- **回归**：Node 79/79 · 主 App 浏览器 38/38 · 融合浏览器 61/61 · fusion pytest
  711 passed/4 skipped（一次并行编译满载下的 4 条环回超时已复跑排除，非代码问题）

> 0.6.0 定稿（b23ba1e）之后 43 个提交的收口：两个主路径级缺陷修复、切片产品入口落地、
> 五臂 round-3 执行载体甄别定案。**诚实边界不变**：`value_verified` 仍为 False——
> 唯一交付出可运行 Skill 的仍是 v4-pro 那轮；五臂对照未完成（DeepSeek 402 额度终止、
> glm-5.3-flash 产物生成 5/5 超时判死、MiniMax 物化 checks 0/0）。

### 产品修复（本版主因）

- **候选方案区渲染即崩**：`materializeView` 里 `report.selftest?.stdout_tail` 漏判 report
  为 null（未物化时）——模型返回后页面永远停在「正在综合判断」，方案不显示。实机用户
  在 0.6.0 上必踩。融合浏览器 29 用例集体失败的主根因（471a9f6）。
- **保存失败被静默吞掉**：存储层异步化后「保存方案/审查意见」没 await——quota 失败时
  点保存无任何提示，用户以为存上了。现按 save() 契约 await 并把失败显式交回 UI：
  错误可见、按钮可重试（471a9f6）。
- **设置页版本卡**改为读页脚产品版本，不再与 VERSION 漂移（514e9de）。

### 产品功能（切片产品入口，全程零模型偷跑）

- **切片绑定 + 物化**：`slice/manifest` 绑定路由、CLI slice-bind、UI 切片物化
  （6a30a5e）；manifest 绑定物化 job（223bf83）；**受限执行层 + 行为判分器**进
  materialize 路由——selftest 过 ≠ 做到验收行为，判分单独成档（33a6ab9）；
  切片运行可登记为本地交付物（experimental_unverified · 版本门）（6ca3641）。
- **碰撞算法产品端到端**：来源关系提示词加固（三选一关系自报）、全量物化暂存、
  产品 e2e 驱动（f2c993b）。

### 实验（证据入档，不代表收益已验证）

- **判别性派生切片**（signal-delivery-audit）：derived_NE **2/2 vs model_only 0/2**
  （7dda77d）——派生切片判分通道首次表现出区分度。
- **v2 泄漏无关派生切片** + 预注册 n=5 双臂对照（judgment A 触发）（988ee14）；载体
  稳定批次登记（381efc5）；跨对复现 3 对——2× judgment A + 1× B，难度校准诊断
  （7b52436）；独立 C 切片管线与证据（c9c33e0 + 跨模型冒烟 302745a/5e0918b）。
- **执行载体终局判定**（round-3）：glm-5.3-flash 产物生成参数矩阵三格全灭（服务端
  间歇死区，非客户端参数）、5/5 超时判死；MiniMax-M3.1-Flash 国内端点验证通过
  （f229b99/903490d）但产物路径长尾 268s~1790s+；DeepSeek 402 额度终止如实入档。
  **结论：执行载体需要稳定长输出服务商，多服务商冗余是泛用性必由之路。**
- **e2e 工具链五项强化**：extra_guidance 通道（判分器接口契约透传）、第二档回喂形状
  修复、父包符号白名单（AST 顶层符号入契约回喂）、随机组合采样（--sample-k/--sample-seed，
  五臂共享同采样保可比）、judge/verifier 分离（判分后第二模型交叉核验失败项）、
  JSON 承载优先 + 哨兵回退（7ee1fc8）、TIMEOUT_MAX 900→1800（慢但能成的模型不再被错杀）。

### 工程与测试

- 工作区迁移 `01_业务` 路径后的硬编码路径全量跟进（0d7b3b8）；历史文档按「不改写
  过去证据」规则保留原路径。
- **四套测试回全绿基线**：Node 79/79 · 主 App 浏览器 38/38 · 融合浏览器 61/61 ·
  fusion pytest 711 passed/4 skipped · verify_build PASS（abe2b2e）——含探针 mock
  与产品 max_tokens 256 脱同步、slow 时序在分段模式（7 请求）下放大 7 倍泄漏、
  pytest prepend 导入造成 fusion.* 双模块实例把路由级 patch 打空（后台线程真实
  请求 api.skillhub.cn）三处测试地基修复，均附根因注释。

## [0.6.0] · 2026-10-24 · 正式版（对应公开仓库迭代 V1.1.0）

- **版本线**：VERSION 单一源八载体对齐（package/index/manifest/README/shell×3/lock×2），verify_build PASS
- **NSIS**：`flashpoint_0.6.0_x64-setup.exe`（10.90 MiB，sha256 `7dff0e7d…`）——公开种子构建、
  sidecar 源码重建、cargo 9 条、check-shell-bundle 全过；静默安装 sidecar 逐位一致
- **算法可复用验收**：安装版 sidecar 真实模型碰撞（glm-5.3-flash，auto 分段）accepted 留档
- **公开仓库 V1.1.0**：定位修正为发布出口（只发包+迭代说明），tag 重打于瘦身 commit b1b4520；
  安装包/离线包/SHA256SUMS 上 GitHub Release
- 本文件此前「未发布」段的全部内容（10-12~10-24）随 0.6.0 定稿

### [0.6.0] 开发过程记录（原未发布段）

> 桌面壳与 Web 版是同一套产品的两种形式，功能、设计、目标、结果、版本号保持一致；`0.6.0` 是整体在迭代的下一版。
> 原计划中「桌面壳独立起版 `desktop/0.6.0`」的写法作废，版本单一源始终是 `app/VERSION`。

**2026-10-12 晚 · 分段自适应（机主裁定「前置探测门控」）**：

- **依据**：M3 导航批（ast-static-scan-arch × device-key-attestation，n=4）——整份 **1/4 accepted**
  （M3 全链验收首次跑通），分段 **0/4**（引文非逐字 → 重锚定修不动 → 完整 schema 拒收，
  重试无效）。分段收益是**模型条件性的**：glm-4.5-air 分段 23/25 vs 整份 0/32；M3 反向。
- **实现**：`engine.segment_probe()`——只跑第一段（profiles:A）一轮生成 → 重锚定 →
  确定性校验，**一次调用、无重试**；server 默认 `FUSION_SPLIT` **on → auto**：
  探测过 → 分段，不过 → 整份并如实附探测读数（`job.split_probe` / `result.split_probe`）；
  `on/off` 仍可强制。探测不产出内容、不代替最终验收。
- **工具**：`ab-blocksplit.py --arms`（门控下单跑一臂）。
- **M3 探测实测**（`evaluations/m3-split-probe.json`）：未通过（第一段输出不完整，72s）——
  B 臂不放行，只补 A 臂 n=16 整份基线。探测预算与产品分段运行一致（8192）。
- **测试**：`SegmentProbeTests` ×2 + server auto 回退专属测试；受影响四套件 71 条全绿。

**2026-10-12 · 迁移B落地（39 号文 §3 / 45 号文批次 4c）**——Web 迁入 `packages/core`，esbuild 构建通道：

- **单一来源达成**：`app/core.js` / `app/skills.js` 变为 `packages/core/src/web-core.ts` /
  `web-skills.ts` 的 esbuild 生成产物（文件名不变，全部消费方零改动）；SkillChecker 按
  39 号文 §3.7 注入设计在装配层绑定；modelAccess（B3 内存契约）移植进 core。`window.Spark` /
  `window.SparkSkills` 表面逐键不变。
- **顺手挖出并修掉一个移植缺口**：core 的 `exportPayload`/`readBackup` 不带 skills 调
  `validateState`，会把合法的 `skill-declarations-v1` 碰撞记录误判为「来源版本不匹配」——
  已贯穿可选 `skills` 参数；照原样迁移会让「导出/恢复含碰撞记录的备份」直接拒绝合法数据。
- **守卫**：`verify_build` 断言两文件必须是生成物；CI（app.yml core job）新增
  `--core-only` 重新生成 + `git diff --exit-code` 漂移门；esbuild 锁定 0.25.0。
- **验收**：node 73 条 / core TS 20 条 / typecheck / parity 0 新增漂移 / 备份往返 12 条 /
  verify_build 全绿；浏览器回归 **38/38 首次全绿**。
- **顺手修掉 recovery.spec 8 条「既有失败」**：根因是测试夹具缺口——spark-fx.js 进 sw.js
  ASSETS 时 `tests/ui/server.cjs` 白名单没跟上，SW install 撞 404 永不完成、
  `serviceWorker.ready` 挂死。补一行白名单 + 新增 node 层守卫（sw.js 预缓存资产必须被
  测试服务器供应）。10-11 日志「既有环境问题」的定性已修正。
- **NSIS 重打（含迁移B）**：`flashpoint_0.5.0_x64-setup.exe`（sha256 `f678b1ee…d431d7`），
  cargo test 9 条 + sidecar 冒烟 + check-shell-bundle 全过。sidecar-smoke.py 顺带重写为
  `http.client` 直连字面量回环 IP（Mimosa L3 首次完整扫描拦截的 SSRF 高危——机制性误报，
  重构让常量性显式）；ui-dist 构建产物被当中危源码判罚一事如实留档。
- **诚实边界**：实机走通验收（设置页录密钥 → 快速碰撞 → 物化逐项）留待机主。

**2026-10-11 · 批次3产品化落地（45 号文）**——物化逐项展开 + SkillHub 在线包源（全程零模型调用）：

- **物化 selftest 逐项展开（批次 3c）**：selftest 生成指令要求逐项打印 `[CHECK] PASS/FAIL <名称> - <原因>`，
  `parse_selftest_checks` 解析进报告，GUI 按项渲染 ✓/✗、原始输出收进折叠区；旧包无协议行时
  **如实回退整体输出**，不把「没有逐项结果」画成「全部通过」。测试 `tools/test-materialize.py` 新增 4 条。
- **SkillHub 在线搜索 + 下载（批次 3d）**：新模块 `app/fusion/skillhub.py`——出网白名单
  `api.skillhub.cn`（HTTPS）+ 重定向守卫（只放行 api.skillhub.cn / *.myqcloud.com）；
  逐文件 sha256 对清单校验，不符整包拒、临时目录换名落盘不留半个包；路径 safe_path 校验、
  敏感文件拒收、文件数/单文件/总量三重上限、缺 SKILL.md 拒绝。server 新路由
  `skillhub/search` + `skillhub/download`（后台 job）；GUI 快速/专家模式搜索块，
  下载完成自动刷新包源并填入 A/B 输入。真实 API 冒烟：搜索 119 命中、
  anti-fraud 19 文件 183KB 逐文件校验落盘。测试 `app/fusion/test_skillhub.py` 17 条（零真实网络）。
- **五基线对照实验设计（批次 2a，[46 号文](05_建设规划/46-五基线对照实验设计方案.md)）**：
  success_criterion → 可执行可判分可证伪任务；五臂唯一变量=材料形态；E3 四条教训逐条落成约束。
- **五臂跑批器（2b 前置）**：`tools/five_arm.py`——stage 0 判分器生成 + 可证伪性硬门槛 +
  sha256 冻结留档；stage 1 五臂 × n 全量；泄漏守卫（非 fusion 臂禁机制字段）写进 `arm_plan`。
  离线测试 `tools/test-five-arm.py` 10 条。额度恢复即可跑。
- **NSIS 重打（批次 3b）**：公开种子构建 → 脱敏断言 → 壳装配 → sidecar 重建（含 skillhub 路由）+
  冒烟 → cargo test 9 条 → `npx tauri build` 产出 `flashpoint_0.5.0_x64-setup.exe`
  （sha256 `bf6017ea…87f2a9c`）→ check-shell-bundle 通过。实机走通验收留待机主。
- **回归**：fusion 套件 604 passed / 2 skipped；node 73 passed；verify_build PASS。
  浏览器回归 30/38——8 条 recovery 失败在 HEAD 干净 worktree 同样复现（`navigator.serviceWorker.ready`
  超时），判定为既有环境问题，与本批无关，另行排查。

**2026-10-07 · 合取结构改造落地（`split_segments`，默认关闭待 A/B）**——28 号文 §三 的实现：

- **背景**：65 项合取把 accepted 锁在 0（优先级 0 实测每项 0.985，坐实估值上限 26.9%）；
  10-06 那次分段实验（seg-retry，n=3）accepted 0/3，但失败收敛到两条形状——段缺必填字段、
  段数组长度不合法。根因是当时段级指令没写要求、段级判据只看「解析成功」。
- **新增 `app/fusion/segments.py`**：语义分段（profiles×2 / direction_reviews×1 / candidates×3）。
  段级指令**从 schema 与骨架自动生成**（必填字段、钉死取值、逐数组边界、可引用清单，契约改动自动同步）；
  段级确定性校验产出**全部**不合格项（形状、evidence 归位、认领锁、标题回声）；
  重试只针对失败的段，且把校验器的具体指控写进重试提示词（外部确定性反馈，非「回灌自查」）。
- **`engine.synthesize` 新增 `split_segments=False` / `segment_retries=1`**：默认路径一字未变；
  与 `carrier="tool"` 显式互斥；分段后仍走同一条 assemble → 填哈希 → 重锚定 → validate_result 链，
  **验收一道未放松**；结果新增 `segments` 诊断（块级首过率/重试数/调用数）。
- **`contract.wire_item_schema(key)`**：单项级 wire schema（与 `wire_schema` 同一份数据源）。
- **测试**：新增 `app/fusion/test_segments.py` 20 条（执行型 happy path 走真实 HTTP mock + 真实契约链、
  形状校验与 `check_shape` 的漂移守卫、坏段定点重试、重试耗尽不编造、默认路径单请求断言）；
  全量 fusion 套件 641 passed / 3 skipped 无回归。
- **A/B 工具**：`tools/ab-blocksplit.py`（两臂唯一变量 `split_segments`，写守卫防覆盖留档，
  四轴一起报：accepted / 失败分布 / 块级首过率 / 成本；留档 `blocksplit-*-n*.json`）。
  **跑出 accepted 0/N 之前，「分段有效」的说法不成立；默认值不变。**
- **外部依据**：新增[全球调研留档](00_调研/2026-10-07-结构化输出分块与技能融合全球调研.md)——
  OpenAI/Anthropic 官方指南支持拆块与「只隔离失败步骤重调」；Fano 上界（arXiv:2509.21199）
  「任务复杂度超单次容量则精度必然崩塌」；Guardrails REASK「重问必须带哪条判据失败」与本实现同构；
  PhantomFill（arXiv:2607.20492，经 arXiv API 核验真实存在）支持 28 号文 §五 逃逸出口、
  同时警示中小模型可能形同虚设（§五 维持待测量）。
- **顺带**：修正 `skeleton.py` 模块 docstring 的过时状态（「没接进 synthesize」→ 已接线，2026-10-03）。

**2026-10-07（晚）· 段级重锚定 + 真实融合 accepted 达成**——隔壁会话探针后的接续：

- **修段级校验真缺陷**：段级引文判据曾比验收链更严（在重锚定修转写误差之前判），
  现把重锚定与产物名推断都搬进段级循环（`engine._segment_reanchor` /
  `_segment_infer_artifacts`，先修后判，与最终链同一条机制，捏造照旧拒）；
  段级 shape 改用完整 schema。
- **修 reviews 块嵌套 bug**：`count>1` 的块被 append 成「列表套列表」，assemble 把
  2 条 review 数成 1 条——M3 时代的运行全死在更早的块，glm-4.5-air 把它踩出来
  （`segments.add_finalized`）。
- **补段级指令缺口**：无落点包对把 A/B 候选 `direction_id` 钉死 "independent"、
  profiles 点名已知缺口、evidence 五字段、≤7k 尺寸提示、artifacts 扩展名与
  disposition 锁重述、嵌套类型防护。
- **真实融合 accepted 达成**（`tools/fuse-pair.py` + `evaluations/fuse-*.json`）：
  outline-writer × device-key-attestation（完全不相干包对，本地碰撞落点 0、回落
  自由探索），**glm-4.5-air 上 65 项契约全过**——104s / 8 次调用 / 段级重锚定修
  16 处 / 终链 0 残余；产出「证据驱动提纲验证器」等 3 个候选（诚实认领
  needs_ai_fill，待产品既有补足闭环）。M3 上同管线 3/5 块、candidates 不收敛；
  glm-4.7/4.6 余额不足、4.7-flash 限流。凭据：机主指路后启用其 bigmodel key
  （仓库外 `api-key-bigmodel`，`FLASHPOINT_KEY_FILE` 读取，值不进仓库）；
  ZCode start-plan 网关对非 ZCode 客户端拦截，不绕。
- 测试 20 → 27 条，全量 **648 passed / 3 skipped**。`split_segments` 仍默认关闭：
  单样本通过 ≠ n≥16 的 A/B 证据；下一步在 glm-4.5-air 上跑样本量。

**2026-10-07（深夜）· n=16 A/B 决定性 + 「能跑得动」全线打通**——机主裁定「融合产物与父本不相干是正常的，能跑得动就正常」落地：

- **正式 A/B（glm-4.5-air，n=16 两臂）**：整份默认路径 **accepted 0/16**（14 shape＝漏抄 known gap + 2 json_syntax，中位 61s）vs 语义分段 **accepted 14/16**（仅 2 轮卡同一把 blockers↔hypothesis 锁，中位 114s；块级首过 37/70，定点重试后 68/70 定稿）。合取结构改造的机制预测完整兑现。`split_segments` 是否转默认留机主拍板（牵动测试基线）。
- **物化链路（`tools/materialize-skill.py` + 8 条测试）**：accepted 方案 → 逐文件生成（**哨兵裸文本传输**；JSON 运载代码被实测否决——glm-4.5-air 反复产出裸 `import` 行，M3 在哨兵下 5/5 零重试）→ 真实运行 `selftest.py` → 失败按**真实 traceback** 定点修补（`--from-dir` 可续修）。
- **端到端结果**：anti-cheat-scoring × outline-writer（不相干包对）→ accepted 方案 → 物化 5 文件 → 修复回路 3 轮收敛 → **selftest 11/11 全过（含 CLI 端到端），可运行=True**（`evaluations/materialize/materialize-m3-v2fix/`）。诚实边界：「可运行」≠「比父本好」，不冒充对照结论。
- 泛化与补足：第二对不相干包 accepted 2/2（锚定路径首次真实走通）；补足闭环首个真实数据（4 缺口恰好处理一次，复评 usable，verified=False 如实标注）。
- 工具与留档：`fuse-pair.py` / `fill-from-fuse.py` / `materialize-skill.py` / `test-materialize.py`；`evaluations/fuse-*`、`fill-*`、`materialize-*`、`glm45air-*-n16.json`、`ab-blocksplit.txt`。详细轨迹见[开发日志](06_开发日志/2026-10-07-段级重锚定与真实融合迭代.md)。

**2026-10-07（深夜）· 分段转正 + SkillHub 多技能实测 3/3 + 第三方融合包可运行**——机主批准转正并指定包源：

- **`split_segments` 产品入口转正**：`server._run` 打开分段（引擎默认仍关以保留受控对照；`FUSION_SPLIT=off` 可回退整份）。server 套件 27 passed 两连绿；两条整份模式专属测试按新语义改写（段请求以 preview wire 为底座逐字不变；丢确认恢复＝零新增模型流量）。
- **SkillHub 包源接入**：`api.skillhub.cn` 列表/文件 API，4 个高分 Skill 下载到仓库外 `%LOCALAPPDATA%\flashpoint\skillhub-packs\`（anti-fraud / libai / parenting-expert / dev-expert，**第三方上架包不入库**）；`fuse-pair` 支持外部包查找与**精简选择**（SKILL.md 必留 + 体积升序装满 50k 预算，走正式 `select_context` 重签——第三方大包默认全选超上下文预算）。
- **多技能实测（glm-4.5-air × 分段，3/3 accepted）**：libai×anti-cheat-scoring（六类信号分级映射文本质量门禁）、anti-fraud×evidence-collector（双阶段风险识别+来源验证）、parenting-expert×device-key-attestation（完全不相干，安全边界×签名防重放）。
- **第三方融合包「能跑得动」**：libai×anti-cheat 候选 C 物化——M3 哨兵传输 4/4 文件零重试，selftest **退出码 0 一次通过**（真实执行信号计分：等级分布、六维评分、防刷审计）。留档 `evaluations/materialize/materialize-skillhub-libai-v1/`。
- 全量 fusion 回归 **648 passed / 3 skipped**。轨迹见[开发日志](06_开发日志/2026-10-07-段级重锚定与真实融合迭代.md)。

**2026-10-07（深夜二）· select_context 真 bug 修复 + dev-expert 大包融合 + 物化库化**：

- **修产品真 bug**：`select_context` 重算了 capability 与 rule_directions，**唯独漏重算 collision**——2026-10-02 起碰撞候选是契约锚点唯一来源，任何「改上下文选择」流程只要落点变了就必报「Collision candidates changed」且无法绕过。dev-expert 精简选择实测踩出，对拍 spy（记录每次 collide 的入参与出参）定位，修复 + 守卫测试（删重算行当场红）。
- **dev-expert（84 文件大包）× consent-default-deny：accepted 2/2**——精简选择正文预算压至 10k 后过预算关。**4 个 SkillHub 包全部融合成功**（libai / anti-fraud / parenting-expert / dev-expert）。
- **物化库化**：新增产品级模块 `app/fusion/materialize.py`（generate_files 哨兵传输+截断路径钉死+带出错行原文的定点重试 / run_selftest 退出码判据 / repair_round 真实 traceback 修补 / materialize_candidate 端到端含「不冒充比父本好」价值注记）；`tools/materialize-skill.py` 改薄壳，`tools/test-materialize.py` 11 条测试改指模块（含端到端 mock）。
- 全量 fusion 回归 **649 passed / 3 skipped**；物化测试 11/11。下一批：server `/api/materialize` 路由 + GUI「物化并自测」按钮、GUI 包源选择。

**2026-10-07（深夜三）· 「物化并自测」接入产品**：

- **server 新增 `/api/materialize` 路由**（跟随 fill 的 job 模式）：从最近一次通过验收的结果里选候选（A/B/C）→ 调 `materialize_candidate` 生成真实包体 → 自动运行 selftest；包体落在 `.fusion-runs/materialize/<job>/`（已 gitignore）。前置校验与 run/fill 同级（packet 快照、端点/模型/密钥、朝向存在性、防重复发送）。
- **GUI「物化并自测」按钮**（候选卡片）：费用确认勾选 → 发起物化 → 独立轮询 → 卡片内展示「可运行：是/否 · selftest 退出码 · 包体目录 · 自测输出 · 修复轮数」+ 价值注记（可运行≠比父本好）。新融合请求自动清空上一份物化报告。
- **测试**：新增 `app/fusion/test_materialize_route.py` 4 条（无结果拒绝 / 非法朝向拒绝 / happy path 真实落盘+selftest 0 / 运行中防并发）；全量 fusion **653 passed / 3 skipped**，UI 测试 14/14。
- **泛化 A/B（第二对包，libai×anti-cheat-scoring，lean，n=16）**：整份 **0/16**（shape=16）vs 分段 **9/9 全过**（第 10 轮起 glm-4.5-air 额度耗尽 429 截断，如实入档）。**两对合计：整份 0/32，分段 23/25**——合取结构改造的结论跨包成立。`ab-blocksplit` 参数化（--a/--b/--goal/--lean，任意包对与大包精简选择）；分类器补 quota 单列 + 2 条测试（7 轮 429 曾被记成 other——分类口径错误会带偏结论）。
- **包源选择**：server 新增 `sources` 路由（curated 目录 + SkillHub 下载区，只读 SKILL.md frontmatter 名称与描述，不读正文不执行）；GUI A/B 路径输入挂 datalist 下拉（13 个包源直达）。
- **第四个包的「能跑得动」**：dev-expert×consent-default-deny 的候选 C 物化——M3 哨兵传输 4/4 文件零重试，selftest **14/14 全过（含权限声明的 CLI 演示）**，可运行=True（`evaluations/materialize/materialize-skillhub-devexpert-v1/`）。**四个 SkillHub 包的融合方案全部物化可运行。**
- **包源扩容**：multi-search-engine / mysteel-datasearch / ima-skills / tencent-docs 四个不同类目包已下载（仓库外），M3 sweep 四连跑完成：**0/4 accepted，验收链零放行**（M3 candidates 块 4 次重试不收敛——自造字段/证据纪律，全部被确定性校验挡下；profiles 层在 8 个包对上全部稳定通过）。模型矩阵：glm-4.5-air（23/25）＞ M3（candidates 不收敛，仅用于物化/修复回路）＞ glm-4.7/4.6（额度耗尽）。

**2026-10-07（深夜四）· 快速碰撞（简单模式）+ Spark 核心黑盒边界**——机主指示「流程太复杂要有简化版；算法做成核心黑盒，变现吃红利，强了再开源」：

- **快速碰撞（默认视图）**：选两个包（下拉直达 13 个包源）→ 一次费用/发送确认 → 自动精简上下文并融合。`context.auto_selection`（SKILL.md 必留 + 体积升序装满 30k 预算，走正式 `select_context` 重签，**逐文件 reason 照样留痕，校验一道未放宽**）→ server `inventory/prepare` 的 `auto_select`（选择定稿后 packet 直接留给 run）；专家逐步审查完整保留，一键切回。fuse-pair 的精简逻辑改为转发产品实现（消除双份漂移）。
- **Spark 核心黑盒边界**（[44 号文](05_建设规划/44-Spark核心黑盒与快速碰撞.md)）：Spark Core = `app/fusion/*`（无反向依赖，可抽取）；商业分发现状＝sidecar 二进制已是黑盒；诚实边界＝PyInstaller 可逆向，护城河排序＝测量资产+包源生态+可核验语义；开源路径＝`packages/spark-core` 抽取 + dual-license，开源前清点纪律已有。
- **测试**：`test_quick_mode.py` 3 条 + `AutoSelectionTests` 2 条；全量 fusion **657 passed / 3 skipped**；离线包重建并 verify --public 通过。

**2026-10-11 · 批 3 候选块二段化——M3 sweep 失败对 2/2 翻绿**：

- **candidates 块二段化**（`candidate_two_phase`，默认关）：叙述与证据分开生成——第一段只写叙述（evidence 留空数组，wire 放宽仅此一处、验收链不变），第二段拿定稿叙述专写证据（本地证据校验指控重试）。依据：sweep 残余失败中「创作类」（自造字段/锁）与「逐字保真类」（evidence 编造）互相干扰。
- **实测（M3，此前 sweep 全败的两对）**：tencent-docs×outline-writer 与 multi-search-engine×evidence-collector 均 **accepted**（前者含 independent_usable 候选）——**2/2 翻绿，M3 从「方案块弱」修订为「开二段化后可出方案」**。
- 实现：`segments.two_phase_wire_schema / narrative_directive / evidence_directive / take_evidence / merge_evidence` + 引擎开关；测试 3 条（编造证据重试指控断言）；fuse-pair 加 `--two-phase`。全量 fusion **660 passed / 3 skipped**。

**2026-10-11 · 设计地毯式排查（impeccable 机审 + shaders 特效对照）**：

- **机审**：`npx impeccable detect`（59 条反模式规则）命中 5 处同类 `side-tab`（左缘粗彩条——AI 生成 UI 的头号识别特征），全部整改为柔底/细框/状态点的含蓄强调；复检 **0 反模式**。
- **动感/效果**：新增 `app/spark-fx.js`（无依赖 WebGL1）——快速碰撞面板极光底纹 + 碰撞瞬间中心迸发粒子（确定性 LCG 布局，时长与 converge 对齐后自动移除画布）。三重门控（motion 设置 / reduced-motion / JS motionOk），WebGL 不可用静默降级；不占 Web Animations（design.spec `remainingAnimations==0` 守卫保持绿）。
- **互动**：按钮按压反馈、卡片 hover 上浮、`:focus-visible` 焦点环、卡片/候选入场错峰（60–140ms 阶梯，受全局门控）。
- **管线**：spark-fx.js 全链接入（index/build/server/verify_build/assemble-web），离线包重建 verify --public 通过。
- **基线诚实结论**：Playwright fusion 套件在本分支**本就是红的**——HEAD 25 failed 与当前 29 failed 的 fusion.spec 失败集经 worktree 对照**逐用例一致**（09-30 后融合 UI 大改期间积累的欠账，非本轮引入，净引入=0）；design.spec 13/13 通过。欠账修复列为独立下一批。详见[设计排查文档](07_代码审查/2026-10-11-设计排查-impeccable与shaders对照.md)。

批次 B2「碰撞台接融合工作区」此前只在端口层连通、界面层不可用，本轮打通壳内链路：

- **壳内 → sidecar 可用**：Rust 新增 `fusion_base_url`（端口单一源）；`fusion-ui.js` 按运行环境解析 API 基址（启动脚本浏览器同源、桌面壳指向 sidecar）；CSP `connect-src` 放行 `127.0.0.1:4199`
- **服务端放行桌面壳来源**：`tauri://localhost` / `http://tauri.localhost` 按第一方处理（真实 WebView 跨源必然带 `Sec-Fetch-Site: cross-site`），补 CORS 预检（此前 `OPTIONS` 返回 501，所有 POST 在发送前即被拦）；陌生来源与第三方 cross-site 仍拒绝，令牌闸门不变
- **退出回收**：sidecar 句柄此前被丢弃导致进程残留；改为 `RunEvent::Exit` 时 Windows 按进程树回收
- **打包链路**：`assemble-web.py` 修 GBK 控制台崩溃（此前会产出残缺 `ui-dist`）；`bundle-desktop.yml` 补前端组装与「从源码重建 sidecar + 冒烟」步骤
- **回归**：新增 `app/fusion-ui.test.cjs`、`packages/shell/sidecar-smoke.py`（按 WebView 真实请求形态验收产物）
- **修复 master 红灯**：`0c3dcca` 遗留的 3 条 `test_deliverables` 失败（run 36445995212 / 36446373383）
- **版本线统一**：`packages/shell/package.json` 曾是 0.6.0 而 `app/VERSION` / `tauri.conf.json` / `Cargo.toml` 是 0.5.0；已对齐，并把桌面三处纳入 `verify_build.py` 的版本单一源断言
- **验证**：node 50 条、fusion python 58 条、cargo 4 条全绿；实机跑通「启动→跨源 GET→预检→带令牌 POST→退出回收」
- **验证**（2026-09-30 全量，按 CI 原样命令）：node 65 条 · fusion python 266 条（4 条因 Windows 无符号链接权限 skip）· Playwright 38 条 · `packages/core` 20 条 · cargo 9 条 · `core-parity` exit 0 · `backup-roundtrip` exit 0 · `verify_build --public` exit 0
- **安装包重打（2026-10-01 21:30，E3 收口后的最终版）✅**
  `flashpoint_0.5.0_x64-setup.exe`
  - 11,282,719 字节，`sha256 aae5220dd203a8fc05aede3ce836ae4d412088b02d6710a631dbbf4bb98eadc0`
  - **产物与源码一致（已逐位核验）**：静默安装后 `flashpoint-fusion.exe` 与重建的
    sidecar 构建产物**逐位相同**
  - 装好后确认：**9222（调试口）未监听** · `check-shell-bundle` 守卫通过
    （壳的构建时间晚于 ui-dist 里每一个文件）
  - 更早每一批（`e5ecc195…` / `f96a6986…` / `c9fee242…` / `ac14fe93…` /
    `29104a68…` / `18adae1c…` / `02873368…` / `ea30473a…`）**全部作废，不要分发**
- **（已作废）安装包重打（2026-10-01 19:28）**：`flashpoint_0.5.0_x64-setup.exe`
  `flashpoint_0.5.0_x64-setup.exe`
  - 11,284,765 字节，`sha256 e5ecc195f86de05d6a294fed5154ea71d683b95b8732eeab19872afa44f35167`
  - **产物与源码一致（已逐位核验）**：静默安装后 `flashpoint-fusion.exe` 与当日重建的
    sidecar 构建产物**逐位相同**（`e5c1b2bd31d18b4f…`）
  - 装好后确认：**9222（调试口）未监听**
  - **本版包含全部内容**：第 3 类口径落地、不变量单一数据源、真实模型通路的
    三类阻塞修复、以及「五类认领是模型自认而非结论」的界面说明
  - 更早的每一批（`f96a6986…` / `c9fee242…` / `ac14fe93…` / `29104a68…` / `18adae1c…` /
    `02873368…` / `ea30473a…`）**全部作废，不要分发**
- **（已作废）安装包重打（2026-10-01 19:07）**：`flashpoint_0.5.0_x64-setup.exe`
  `flashpoint_0.5.0_x64-setup.exe`
  - 11,284,765 字节，`sha256 f96a6986f7cc1250451d506cacb3502ab38a614765f5c64bf1cd8cf389401548`
  - **产物与源码一致（已逐位核验）**：静默安装后 `flashpoint-fusion.exe` 的 sha256 与
    当日重建的 sidecar 构建产物**逐位相同**（`e5c1b2bd31d18b4f…`）
  - 装好后确认：**9222（调试口）未监听** · 4199 构建后已释放
  - **同日更早那一版（`c9fee242…`）作废**——它早于真实模型通路的三类修复
  - 其余更早批次（`ac14fe93…` / `29104a68…` / `18adae1c…` / `02873368…` / `ea30473a…`）全部作废
- **（已作废）安装包重打（2026-10-01 14:12）**：`flashpoint_0.5.0_x64-setup.exe`
  - 11,284,765 字节，`sha256 c9fee242e0cc0da6f8173c7cf4d46bd942681b29f0d7d237a9b9348aeb722a9c`
  - **产物与源码一致（已逐位核验）**：静默安装后 `flashpoint-fusion.exe` 的 sha256 与
    当日重建的 sidecar 构建产物**逐位相同**（`e5c1b2bd31d18b4fc20bcf043d079d8e13b3395b0768bbf44b02ca092d7eff54`）
  - 壳主程序：体积与构建产物完全相同（12,127,744 字节），**仅 3 个字节不同**，
    全部集中在 `0x976c07` 一处，是 tauri 「Patching with bundle type information: nsis」
    写入的类型标记（安装版 `NSTR` / 未打包版 `UNKT`）——**不是错版**
  - 装好后确认：**9222（调试口）未监听** · 4199（融合 sidecar）构建后已释放
  - sidecar 冒烟通过：对桌面壳跨源放行（含预检）、对陌生来源拒绝
  - **此前全部作废，不要分发**：`ac14fe93…` 及更早的 `29104a68…` / `18adae1c…` /
    `02873368…` / `ea30473a…`（均早于本轮源码）
- **旧：安装包实机验收（B4）**：`flashpoint_0.5.0_x64-setup.exe`
  - ~~已作废，见上条~~：
    11,239,400 字节，`sha256 ac14fe93fbd988926fee5023d94be131a4d4bbb3b2786df0fda0c8e5998b5ba6`
  - **产物与源码一致性**：静默安装后 `flashpoint-fusion.exe` 的 sha256 与构建产物逐位相同
  - 装好后启动确认：**9222（调试口）关闭 · 4199（融合 sidecar）正常**
  - 同一份代码（带调试口的同源构建）已实测跑通跨域碰撞全流程：
    连接本机服务 → 两个真实包 → 读取材料 → 确认上下文 → 「有跨域落点 · 共同结构轴 3 个 · 落点 3 处」，
    且旧规则层如预期为空
  - 更早的 `29104a68…` / `18adae1c…` / `02873368…` / `ea30473a…` 四批**全部作废，不要分发**
- **⚠ 发布版曾误带 CDP 调试口（已修复）**：为做壳内实机验收，曾把
  `--remote-debugging-port=9222` 写进 `tauri.conf.json` 的窗口配置并打进安装包。
  绑定在 `127.0.0.1` 的 CDP **没有来源校验**——用户访问的任意网页都可能连上去，
  在应用上下文里执行代码，连 `store_get` / `store_set`（资料库）都能调。
  已移出发布配置，改由 `tauri.local-debug.json` 在本地按需合并；
  `bundle-desktop.yml` 增加常驻守卫，人为把调试口加回会让 CI 变红（已反向验证）。
- **壳内验收工具链固化**：`tools/gui-check-create` / `gui-check-restore` / `gui-check-crossdomain`
  三个脚本把「真实点击」的验收做成了可复跑的；`tools/README.md` 写明调试口的正确开法与禁令
- **本地验收工具链**：`npm --prefix packages/shell run dev:verify` 一条命令从源码重建到
  「窗口可被 CDP 驱动」，并固化了本轮踩到的三个坑（cargo 不重新嵌入 ui-dist / PyInstaller
  复用缓存 / service worker 盖住新代码）

### 存储迁移 A1（机主裁定：SQLite 记录层与 `packages/core` 均为目标架构，先做 A、取 A1）

- **SQLite 作为整块状态的耐久存储**：`src-tauri/src/store.rs`（`kv` 表 + `store_get`/`store_set`，键名校验、8MB 上限）；`app/storage.js` 改为支持异步 adapter 并对写入**串行排队**（否则连点两次会各自拿同一个 `expected` 去 CAS，被误判为「另一窗口已更新」）
- **失败即回滚、失败可解释**：`save()` 成功 resolve(null)、失败 resolve(失败原因)，调用方（编辑器、Skill 导入）据此决定要不要关弹窗；回滚基线是 `workspace.snapshot().state`——workspace 只在写成功后才推进，天然是「最后一次落盘状态」
- **首次启动把 localStorage 存量搬进 SQLite**，原值保留不删（用户数据的退路）
- **实机验证**：建记录 → 重启仍在 → `localStorage` 为 null；`tools/backup-roundtrip.mjs` 12 项覆盖备份→重置→恢复，**损坏数据不被静默覆盖、恢复保护期拒绝写入**
- **顺手修掉自己造成的一个回归**：加「模型接入」设置时曾把密钥写成必填，堵死了产品本就支持的「本机模型免密钥」；现按端点判断

### 碰撞算法换原语（机主裁定：算法与算法架构是核心价值）

> 旧算法在**文本里找共同词**，因此跨域的一对（法律 × 汽车维修）**按构造就产不出方向**——
> 实测旧层 `needs_semantic_exploration`（空）。改为在**话语结构上做桥接**。

- **能力结构层**（`app/fusion/capability.py`，离线/确定性/可审计）：8 个与域无关的结构轴（步骤/条件/约束/校验/交付物/依据/边界/受众）。法律包与汽修包可以零共同词汇，但都有步骤和约束
- **实测对照**：真实包 `ast-static-scan-arch × device-key-attestation` 旧层空 / 新层「共同结构轴 3 个、落点 3 处」，并进入 `prepare` 的 packet（schema v4 → **v5**）与界面 `02b / STRUCTURAL SURFACES`
- **五类结果口径**（机主定义）：比 A 好 / 比 B 好 / 与 A、B 无关但可用 / 比双方都好 / 不可用有缺失需 AI 补足。36 号文旧门槛只计其中 1/2/4，**「三对全部未过门槛、应降级为辅助建议」的结论按新口径作废**（`m2_classify.py` 可复算）
- **禁止全量合并**：结果契约新增必填 `retention = {keep, discard, reason}`——不写取舍判不合格。依据是 M2 实测 `fusion_without_A=6.1 > fusion=5.8`，**全量合并在稀释**
- **火花核对器**（`app/fusion/spark.py`）：只**核对**不背书——新机制有多少已在父方贡献里（包含度，中文按二元组切分）、对照臂是否齐全、消融是否齐全、认领与缺口是否自相矛盾。**`verified` 恒为 false**
- **第 5 类的补足闭环**（`app/fusion/fill.py`）：带缺口清单再问一次，补完由**同一个核对器**复评；有缺口却声称可用直接拒绝；允许如实答 `not_recommended`
- **推理参数从「开关」改成「类型 + 强度」两段式**（`engine.thinking_option`）：第一版只产
  `{type: "enabled"|"disabled"}`，是拿 `glm-4.7` 能跑通倒推出来的设计。真实 API 直接否掉了它——
  `glm-5.3` **始终思考型**，传 `{type:"disabled"}` 和 `{type:"low"}` 都被 400 拒绝
  （`该模型始终思考，不支持关闭思考；请使用 low、high 或 max`），只有
  `{type:"enabled", effort:"low"}` / `{effort:"low"}` / 顶层 `reasoning_effort` 能过形状校验。
  **真值是「强度是另一个键，不在 type 的枚举里」。** 现取值域为
  `disabled/enabled/low/high/max`，界面下拉 5 档并写明始终思考型模型不能选「关闭推理」。
  不选则**不发送该字段**——不做自动探测，因为自动探测要先发一次计费请求，而连接检查必须先取得明确同意
- **不再把供应商的话扔掉**（`engine.provider_error`）：此前所有 4xx/5xx 都被压成一句
  `Model HTTP {code}`。原注释的理由成立（响应体可能含提示词或凭据，不整体回显），
  但**过度丢弃**——实测中智谱明确回了「请使用 low、high 或 max」，正是用户要的那句话。
  现改为**白名单提取** `error.message`：截断 200 字符，正则剔除 Bearer / key 赋值 / JWT /
  长 base64 / 邮箱，**命中任一疑似凭据则整条不给**（宁可少说不可泄露）；
  401/403/404/413/422/429/5xx 另有固定中文文案，永不包含供应商回显的请求体
- **服务端超时 90 → 300 秒**（`fill` 90 → 180）：最小合规结果约 4,177 token，90 秒跑不完，
  而 `request_model` 把超时、连接失败、编码失败**合并成同一句报错**——「模型慢」被说成了「连不上」
- **证据重锚定接进主链路**（`app/fusion/evidence_reanchor.py` 此前是**死代码**——全仓库只有它
  自己和它的测试引用它，而 36 号文 E1 记录里「最终配置 = glm-4.7 + evidence_reanchor」
  依赖的正是它）：在 `synthesize` / `synthesize_fill` 里于「解析 JSON」与「契约校验」之间调用。
  它只修**转写误差**（单字错别字、丢代码围栏、区间偏大），修不动的原样交回契约拒绝——
  **防幻觉校验零放宽**。结果新增 `reanchor = {applied, fixed, rejected[]}` 留痕，界面显示
  「引用重锚定：修正 N 处 / 未能重锚 M 处（未放宽任何校验）」
  - 守卫含**反例**：模型编一句文件里根本不存在的引文，重锚定必须修不动、契约必须照旧拒绝；
    且断言拒绝原因是引文无效而非碰巧在别处失败
  - 守卫含**指纹覆盖**与**区间只收紧不放大**两条不变式
- **补齐 CI 漏登记**：`test_contract_diag`、`test_evidence_reanchor`（管道层 6 条单测）
  两个模块**从未在 CI 跑过**。已登记，并新增常驻守卫
  `tools/check-test-registration.py`（磁盘上的 `test_*.py` 集合必须等于 CI 登记集合，已反向验证会红）
- **查清新层在真实包上的失效边界，并纠正一处错误结论**（`layer_contrast.py` 新增失效边界段）：36 对里新层有落点 33 对。**没有一对是「两边结构完全不相交」**——给不出落点的 3 对全部共享**恰好 1 个**结构轴（都是 `evidence_refs`），卡在 `min_shared_axes = 2` 这个门槛上，且三个案例的 A 都是结构指纹只有 2 个轴的 `outline-writer`。即：新层失效的原因是**门槛**与**材料本身写得薄**，不是原理不成立。**门槛是否降到 1 未改**——需要真实模型输出来标定（1 个共同轴可能是巧合，而这些落点是送给模型的对接指针，给错比不给代价高）。同时修掉脚本把「共享 1 轴」错标成「完全不相交」的分类错误：分类错了，结论会反过来而给不出落点的 3 对全部共享**恰好 1 个**结构轴（都是 `evidence_refs`），卡在 `min_shared_axes = 2` 这个门槛上，且三个案例的 A 都是结构指纹只有 2 个轴的 `outline-writer`。即：新层失效的原因是**门槛**与**材料本身写得薄**，不是原理不成立。**门槛是否降到 1 未改**——需要真实模型输出来标定（1 个共同轴可能是巧合，而这些落点是送给模型的对接指针，给错比不给代价高）。同时修掉脚本把「共享 1 轴」错标成「完全不相交」的分类错误：分类错了，结论会反过来
- **把契约的字段级不变量变成单一数据源，渲染进 SYSTEM，并由守卫双向校验**
  （`contract.PROMPT_INVARIANTS`，14 条；`test_invariants.py`，20 条）：
  真实 `glm-4.7` 五次被拒全是「契约判对、提示词缺边界」，而每条隐含约定都要靠一次真实调用
  去撞——那个代价太高。现在不变量集中声明在一处，由 `render_invariants()` 注入 SYSTEM，
  **手写的第二份已删除**（那正是漂移来源）。守卫同时验两件事：
  ① 每条不变量都真的出现在 SYSTEM 里；② **每条不变量都有一条契约强制测试证明它会拒绝结果**
  ——只验①的话，清单会慢慢退化成没人核对的文档。
  - 反向验证：从清单删掉一条 → 变红（`'no_extra_fields' 已不在清单里，ENFORCEMENT 条目应一并删除`）→ 还原后恢复绿
  - 这个闭环也是被**反向验证逼出来的**：第一版只验①，把条目删掉测试仍然 18 passed 不变
- **真实 `glm-4.7` 端到端连跑五次，逐条撞出提示词缺口**（2026-10-01，可追溯审计见 `app/fusion/evaluations/e2-glm47-audit.json`）：
  | 轮次 | 契约拒绝原因 | 根因 |
  |---|---|---|
  | 1 | `Evidence line range or exact quotation is invalid` | 引文转写误差——**这正是接上 `evidence_reanchor` 的理由**；接好后第二次跑显示「修正 5 处，未能重锚 0 处」 |
  | 2 | `Every supplied direction needs exactly one review` | 旧层 `suggestions` 为空数组，契约要求 `direction_reviews` 也为空，模型却造了一条。契约**是对的**，SYSTEM 只说「review every suggestion」而没说**空的情形**与**能力层落点不是可审方向** |
  | 3 | `Candidate must reference an adopted/adapted direction of its orientation or be independent` | 契约其实**可满足**（三个候选都可用 `direction_id='independent'`）；根因是 `independent` 有两个互不相干的含义——orientation `C` 与 direction_id `independent`——模型把 A/B 也去挂规则方向 |
  - 三次**契约都是对的，错的是提示词没把边界写出来**。每修一处都配两条守卫：一条锁提示词必须写明该边界，另一条锁**契约仍然拒绝编造的方向 ID / 空数组之外的乱写**——提示词补了不等于契约松了
  - 契约拒绝时**重锚定的统计被丢弃**，排查时只剩一句「引文无效」，看不出修了多少。已把痕迹附在报错上（只在确实修过/修不动时附加，干净结果不添噪声）
  - 顺带暴露一个**自我修正**：我给「转写误差被修复」写的测试断言是 `fixed >= 0`，**任何值都过，等于没断言**；换成真会触发修复的单字错别字才发现，重锚定的「本来就准」判据是**子串包含**，丢 `**` 那种误差压根走不到修复路径。现在断言 `fixed >= 1` 且校验夹具本身
- **修掉一处会伪装成产品缺陷的测试缺陷**：`test_server.py` 的 HTTP 客户端对**每一次**连接重置都伪造 413。那条兜底有正当理由（服务端对超限请求是「先回 413 再断开」，Windows 上客户端还在写大 body 就收到 10053/10054，读不到状态行），但套得太宽——任何与 body 大小无关的瞬时抖动都会被翻译成「服务端返回了 413」。实测表现为：某条「错误令牌必须 403」的断言偶发失败、换个顺序又绿，且**失败被报在错误的模块名下**。现在伪造 413 只保留给请求体本来就超限的情形，小请求被重置一律抛出，让基础设施抖动以本来的面目出现

- **补足测试不再重跑整套用例**：`FillRouteTests` 原本**继承** `AppIntegrationTests` 来复用真实 server 夹具，把父类 27 条用例原样又跑一遍（两个文件合计 85 条，一半是重复劳动，多花 30 秒，还让失败归错因）。夹具抽成 `LoopbackAppFixture`，改为组合而非继承——`test_server.py` 仍是 27 条（25 + 新增 2），**一条覆盖都没丢**，合计降到 31 条、耗时减半
- **能力层与借用类型接上了**（`spark.py`，读数 v1 → v2）：此前「借了做法」这个声明**谁也不核对**——`capability` 抽话语结构轴、`contribution.kind` 判借什么，两套字段各说各话。现在看模型为「借了做法」给出的证据行在能力层有没有留下结构指纹：命中就标出落在哪些轴、其中哪些是**双方共有**的轴（这才是「两边各自借了做法」的凭据），没命中记风险 `way_of_working_evidence_unattested_a/b`。**没提供能力层时整段跳过并如实标「未做借用类型核对」**，不产出假读数。风险文案里写明能力层的盲区（每轴最多留 6 条、跳过超长行与测试路径）——**没命中不等于说谎**。接在核对器而不是契约上，是因为在没有真实模型输出可标定时，往契约里加规则等于我替机主定产品规则且无法验证会不会误杀好结果
- **堵了一条没人守的界面漂移**：`fusion-ui.js` 手写的 `POLICY_AXIS` 必须与 `capability.POLICY['axes']` 一一对应。新守卫第一次跑就抓到界面写「条件」而服务端是「条件分支」（允许短名，不允许另起名字）。此前服务端一改轴，用户就会直接看到 `conditions` 这种内部键名
- **第 3 类在契约里落地**（2026-10-01）：「与 A、B 都无关但可用」容易退化成一句谁都能说的话，所以用结构而不是口头提示来定义它。`contribution` 新增必填 `kind = capability | way_of_working`——借**能力**（教/审/修这类领域职能）挪到第三域只是换话题，只有借**做法**（步骤/条件/约束/校验的结构）才谈得上「无关但可用」。因此**认领 `independent_usable` 时两边贡献都必须声明为 `way_of_working`**，否则结果不合格；界面同步标出「借了能力」还是「借了做法」。（机主此前已纠正：不能把「融合」等同于「比双方都好」，第 3 类必须是一等公民而非残余情况）

### 真实模型与验收（2026-09-30）

- **产品第一次真的把材料发给了模型**（本机 Ollama，零费用零密钥）。第一次就抓出：`probe_model` 的 `max_tokens=32` 让小模型连 `{"ok":true}` 都写不完就被截断，而它只报「探测失败」——把自己的原因掩盖了。已提到 256，并把四种失败原因分开报
- **补足路由的集成测试又抓出一个接线 bug**：`fill` 要求 `packet_sha256`，而界面请求根本没带这个字段，**真跑必然 400**。纯函数测试看不到「客户端发了什么」
- **CSP 根因**：`app/index.html` 自带 `connect-src 'self'`，与 Tauri 注入的 CSP **叠加**生效，壳内从来发不出对 sidecar 的请求。此前的「实机通过」全是从 WebView 外部打端口做的，证明不了 WebView
- **新守卫进 CI**：`tools/core-parity.mjs`（core 与 Web 行为漂移，28 项）、`tools/backup-roundtrip.mjs`（存储语义与恢复保护，12 项）；`packages/core` 改用 `npm test`（`compose.test.ts` 此前从未在 CI 跑过）；`app.yml` 补齐此前漏登记的测试模块
- **打包链路加固**：桌面 CI 改走公开构建通道 + 脱敏断言（此前安装包可能带上某次本地私有构建的 seed）
- **验证**（2026-10-01，接线与推理参数修正后按 CI 原样命令）：node 69 条 · fusion python 263 条（2 条因 Windows 无符号链接权限 skip）· `verify_build` exit 0（cache digest `6e188fd4…`）· `core-parity` 28 项 exit 0 · `backup-roundtrip` 12 项 0 失败 · `check-test-registration` exit 0（21 个模块与 CI 登记一致，已反向验证会红）· `layer_contrast` 36 对（14/19/1/2，**与改造前一致**）· `budget_check` 最激进口径 4,177 token / 上限 8192
- **真实 API 逐项验证**（智谱，key 走环境变量不入库）：`glm-4.7` + `thinking:disabled` 连通检查 3.6 秒通过；不带推理参数则 `finish=length` 且正文为空；`glm-5.3` 选「关闭推理」现在会收到**可执行**的报错（`该模型始终思考，不支持关闭思考；请使用 low、high 或 max`）而不是一句 `Model HTTP 400`；`glm-5.1` 余额不足也会明说

### 🎉 里程碑：真实模型第一次产出通过契约的完整方案（2026-10-01）

新增 `tools/real-model-batch.py`：对同一份材料**重复采样 N 次**取分布，而不是赌单点。
判据很硬——**只有重复出现的失败类别才算真实边界，只出现一次的就是噪声**。

`glm-4.7` + `thinking:disabled`，材料 `ast-static-scan-arch × device-key-attestation`，6 次采样：

| 次数 | 结果 | 重锚定 |
|---|---|---|
| #1 | **通过契约** · 132s | 修正 4 处 |
| #2 | 拒绝 `unsafe_path` | 修正 3 处 |
| #3 | 拒绝 `evidence_quote` | 修正 8 处 · 修不动 2 处 |
| #4 | 拒绝 `evidence_quote` | 修正 7 处 · 修不动 2 处 |
| #5 | 拒绝 `evidence_quote` | 修正 8 处 · 修不动 2 处 |
| #6 | **通过契约** · 136s | 修正 2 处 |

- **通过率 2/6**。两次成功的五类分布**完全一致**：`beats_A × 1`、`beats_B × 1`、
  `independent_usable × 1`——恰好覆盖三个方向，不是单一方向的偶然。
- **`value_verified` 与 `spark.verified` 仍然都是 `false`**——跑通不等于验证过，
  这个纪律没有因为终于跑通而放松。
- 第 6 次那个悬而未决的 `unsafe_path`：**6 次里只出现 1 次，按判据归为噪声**，
  它不是新边界。
- **卡点被定位到一个具体数字上**：失败样本里重锚定修不动的引文，相似度分别是
  **0.639 / 0.742 / 0.745 / 0.779 / 0.84**，全部低于 `evidence_reanchor` 的 **0.90 判据**；
  而两次成功的运行里没有任何引文落在这一区间。
  **`0.90` 是当初的猜测、从未被标定——它就是当前的卡点。**
- 契约拒绝时现在会**点名修不动的引文并带相似度**（原先只报个数，排查时无从下手）；
  拒绝原因里进一步带上**引文摘要**（截断 120 字符），因为只有相似度无法判断
  那是「抄错几个字」还是「凭空编造」。

**下一步且不得跳过**：先看清那些 0.64–0.84 的引文**到底是什么**。
若是转写误差，下调阈值是正当修复；若是捏造，下调阈值就是给幻觉开门。**在此之前不动 0.90。**

### 真实模型采样：四批 24 次，逐层定位到根因（2026-10-01 下午）

`tools/real-model-batch.py` 对同一份材料重复采样取分布。**每一批都改变了对上一批的结论**，
这正是取分布而非赌单点的价值：

| 批次 | 通过 | 主要发现 |
|---|---|---|
| 1 | 2/6 | 不变量系统性注入后**首次出现通过**；五类分布两次完全一致 |
| 2 | 3/6 | 拿到 `needs_ai_fill` 真实样本；**改判**第 1 批的 `unsafe_path`（1/6）是噪声 |
| 3 | 1/6 | **再次改判**：`unsafe_path` 出现 3/6，它是真边界且是头号阻塞 |
| 4 | 3/6 | 根因定位：模型在**凭空编造文件名** |

累计 **9/24 通过契约**。五类真实分布已出现 `beats_A` / `beats_B` / `independent_usable` /
`needs_ai_fill` 四类；**`beats_both` 至今未在真实输出中出现过**。

**根因**：`safe_path` 抓到的 offender 是 `auth_audit_rules.` 与 `auth_sinks.`，
而两个真实包**各只有 SKILL.md / icon.png / icon.svg**。模型把 SKILL.md 里的
章节标题（「### 4) 5 类越界规则」、「SINKS」）当成了文件名——那些文字**就在 SKILL.md 里面**。

**这是捏造，不是转写误差。因此绝不放宽 `safe_path`**——它正在正常干活。
改的是提示词：新增第 15 条不变量 `evidence_path_must_exist`
（`evidence.path` 必须逐字抄自包清单；清单就是可引文件的完整列表；**文档里的标题不是文件名**），
并配两条强制测试：包内不存在的路径必须被拒；**清单里真实存在的路径不得误伤**。

**同时把「修不动的引文」逐条打开做了定性**，结论同样是"不靠放宽"：

| 模式 | 定性 | 处理 |
|---|---|---|
| 丢了 ` ```python ` 围栏 | **转写假象**（指向内容真实存在） | 定向去噪，修复 |
| `...` 省略中间行 | **转写假象** | 定向去噪，修复 |
| 真实行 + 文件里没有的注释 | **部分捏造** | 维持拒绝 |
| 相似度 0.90 的判据 | **从未标定** | 不下调，提到签名上并加守卫锁住默认值 |

去噪（剥省略行 / 围栏行 / 围栏残留行）**效应未证实**：通过率 2/6 → 3/6 → 1/6 → 3/6，
方差大于效应。它确实修好了已确证的围栏丢失问题，但**不能据此说它提高了整体通过率**。

> **一句话总结这四批**：至今**没有任何一次是靠放宽校验通过的**——
> 每次都是查清性质、修提示词或做定向去噪，然后把守卫钉死。

### 🔴 产品缺陷：artifacts 路径被套用了「包内路径」规则（2026-10-01）

**这是产品的问题，不是模型的问题。** 前面六批我一直在改提示词，方向从一开始就错了。

新增 `tools/raw-field-probe.py`——直接抓一份失败的**原始输出**，逐字段列出所有 `path`：

```
evidence[].path  × 14 处   全部是 'SKILL.md'    ← 一个都没编造，完全正确
artifacts[].path × 3 处   graded_degradation_report.py
                            soft_evidence_prover.py
                            policy_compliance_checker.py
```

而 `artifacts[].path` 指的是**新 Skill 要造出来的文件**，本来就不在包里——
契约却对它调用了 `safe_path`（包内相对路径校验器），于是判成 `Unsafe package-relative path`。
**产品把「引用包内哪个文件」和「新 Skill 要造哪个文件」混为一谈了。**

**为什么看起来像「模型在编造」**：模型有时把产出的文件名写断
（`auth_audit_rules.` 这种以点结尾的），而 `safe_path` 恰好拒绝以点结尾的段——
于是「文件名被写断了」被报成「不安全的路径」，看起来像有人在伪造文件。
我盯着这个假象连加两轮提示词，一次比一次长，而模型根本没在那里编造。

**修法**：新增 `contract.proposed_path()`
- 产出处路径**不再要求落在包内**
- 仍拒绝：路径穿越（`..`）、反斜杠、绝对路径、控制字符、Windows 保留名
- 「以点结尾」单独判为「文件名被写断」并说清楚，**不再报成 unsafe**

守卫三条，用真实采样里抓到的原文：三个真实产出处写法必须被接受；
穿越 / 保留名 / 绝对路径 / 反斜杠仍必须被拒（放开「必须在包内」≠ 放开安全）；
截断的报错要说「被写断」且**不得**出现 unsafe 字样。

> **教训**：错误信息能定位到「哪一类失败」，但定位不到「**哪个字段**」——
> 后者只能靠原始输出。六批都是在没有原始输出的情况下猜，猜错了方向还加固了两轮。
> 手段（改提示词）看起来越努力，方向错的时候错得越深。

### 🔬 方法论：连续两次「看原始数据」避免了错误修法（2026-10-01）

这一天最贵的不是时间，是**两次差点按错误假设去改提示词**：

| | 我以为的 | 原始数据显示 |
|---|---|---|
| 第一次 | 模型在 `evidence.path` 上**编造文件名** | 全部 14 处都是 `SKILL.md`，**一个都没编造**；真 offender 在 `artifacts` |
| 第二次 | 模型**输出被截断** | content 完整、`finish_reason=stop`、6776/8192 token、**是模型主动写错** |

第一次的错误假设让我**连加两轮提示词措辞**，一次比一次长——而问题根本不在提示词。

**为什么错误信息不够用**：「`Unsafe package-relative path`」能定位到「哪一类失败」，
但定位不到「**哪个字段**」——而 `evidence.path`（必须在包内）与 `artifacts.path`
（必然不在包内）**判据完全相反**。后者只能靠看原始数据。

**工具化**（都在 `tools/`，都登记在 README）：
- `raw-field-probe.py` 抓一份失败输出，逐字段列出所有 `path` 并标注是否在包清单内
- `probe-truncation.py` / `probe-truncation-loop.py` 打印 `finish_reason`、token、content 长度、
  路径在原文中的位置与**前后文**——用来区分「模型本来就写成这样」与「输出被截短」
  （**循环版第一次就命中，单次采样抓不到**）

- **产出处路径必须有扩展名**（第 16 条不变量）：模型会写出 `audit_report_schema.` 这类
  "点后面什么都没写"的名字。**不能自动补全**——补成 `.py`/`.json`/`.md` 都没有依据，
  那只是猜；也不能靠放宽校验。唯一有依据的做法是写成契约里可验证的规则。

### 真实模型通路：三类阻塞逐条关闭（2026-10-01 收口）

十二批 60 次采样、23 次通过契约（32%）。三类阻塞**没有一类是靠放宽校验解掉的**——
每一类都是先查清性质，再修提示词或做定向修复，最后把守卫钉死。

| 阻塞 | 性质 | 怎么解的 |
|---|---|---|
| `unsafe_path` | **产品缺陷**：契约对 `artifacts[].path` 套用了「包内相对路径」规则 | 新增 `proposed_path()`，产出处不再要求落在包内，但仍拒穿越/保留名/绝对路径 |
| `artifact_name_truncated` | **模型把文件名写到点为止**（不是截断，实测 `finish_reason=stop`、token 未触顶） | 机主授权后按 `purpose` 措辞有据推断扩展名；白名单**按同一次调用里的对照组**重写 |
| `evidence_quote` | 模型给的**行号区间指错了位置**，引文内容逐条核实真实存在 | 机主授权后允许跨行号按内容归位，**唯一命中才归位**，多处出现一律拒绝 |

**「对照组的价值在于它能证伪」**：循环探针一次抓到同一次调用里的 7 个产物（4 对 3 错），
判据必须从这个对照里读。我此前说的「名字里就带着 schema，扩展名理应是 .json」**是猜**，
且能被反证——`evidence_classification_rules.` 名字里没有 schema 也照样被截断。
真正的规律在 `purpose`：模型对「实现」「检查清单」有清晰映射，唯独对「定义…结构/标准/规则」没把握。

**这一天最贵的不是时间，是三次差点按错误假设改提示词**：

| | 我以为的 | 原始数据显示 |
|---|---|---|
| 第一次 | 模型在 `evidence.path` 编造文件名 | 14 处全是 `SKILL.md`，**一个都没编造** |
| 第二次 | 模型输出被截断 | content 完整，**是模型主动写错** |
| 第三次 | 名字里有 schema 就能推 | **判据在 purpose，不在文件名** |

**错误信息能定位到「哪一类失败」，定位不到「哪个字段」**——后者只能看原始数据。
为此工具化：`raw-field-probe.py`（逐字段列出 path 并标注是否在清单内）、
`probe-truncation-loop.py`（打印 finish_reason / token / 位置与前后文，**循环版第一次就命中**）。

**这一天我自己造成的失败**（真实采样才抓得到，单测全绿）：
- 推断痕迹挂到产物上 → `additionalProperties=False` 直接判非法，**九批 0/6 全死在这行**
- 「函数对了」不等于「链路对了」：我给推断函数写了单测，**没验推断后的结果还合不合契约**
- `difflib.SequenceMatcher(...).ratio` 漏了括号（是方法不是属性），原有滑窗路径也有
- 两次**断言太松**：一个 `fixed >= 0` 恒真，一个夹具越界被提前拒掉
  ——**断言太松的测试，给的是已经验证过的错觉**

### 🔴 决定性负向证据：五类认领不携带信息（2026-10-01）

拿一对**毫不相干**的材料重跑：`consent-default-deny`（隐私合规）× `outline-writer`（写作大纲）。
通过的那一次，五类分布**与原材料对完全一致**：

```
{beats_A: 1, beats_B: 1, independent_usable: 1}
```

加上此前 13 次成功运行也完全一致，可以判定：

> **`claimed_class` 是契约结构的产物，不是判断的产物。**

推理链很短：契约强制「恰好 A/B/C 三个候选」，模型唯一的选择自由是**哪个方向认领哪一类**，
而它每次都选同一个映射（A向→beats_A、B向→beats_B、C向→independent_usable）——**换材料也不变**。

**旁证**：`beats_both`（比双方都好）**从未出现过**，`needs_ai_fill`（承认不可用）偶尔出现。

**但这不是「模型在敷衍」**（2026-10-01 晚更正）：留档 `claimed_basis` 原文后可见，
依据逐条点名了两个包的具体机制（「二元越界判定」「声明式清单」「零成本否决」…），
是**实质性的、针对材料的推理**。准确的说法有三条，不能混成一条：

1. **类别被结构锁定**（成立）——契约强制「恰好 A/B/C 三个候选」，模型只能按方向对号入座；
2. **依据是真实的**——它确实认为 A 向的比 B 单独好、B 向的比 A 单独好、C 向的跨域；
3. **偏差来自「被要求产出方案」**——它从未说「有哪个方案比双方都好」，也几乎不承认
   「不可用」；这不是判断力问题，而是在已知要产出方案的前提下，它总能找到理由说融合更好。

所以结论是「**自评不可信，但不是因为它不思考**」。

**这直接回答产品最初的问题「融合到底有没有用」**——至少从模型自认这一路，它不可信。
而这**验证了「只核对不背书」的哲学是对的**：`spark.verified` 与 `value_verified`
恒为 false 不是客套话，而是**准确**。

**对下一步的硬约束**：任何要回答「融合有没有用」的实验，**不能采信 `claimed_class`**，
必须走真对照——A_only / B_only / concatenation / model_only / fusion 五臂在同一任务上的
实测差异（36 号文 E1/M2 的做法，但要覆盖这批新样本）。

**界面同步**：火花读数里五类芯片旁写明「**模型自认，不是结论**」并说明理由，
并配两条守卫钉住——防止以后有人把这句话改回「评估结果」的说法。

**诚实边界**：换材料只跑了 4 次、仅 1 次通过，样本不足以定论；方向性证据已很清楚。

### E3 五臂对照实验开工（2026-10-01，机主裁定方向 A / 每臂 3 次 / 接受不利结论）

要回答的只有一个问题：**融合到底有没有用**。为此先排除了两条路——
模型**自认**的 `claimed_class` 不可采信（上面已证），而它的**依据**虽然真实、
却是在「已知要产出方案」的前提下写的。**只剩真对照。**

**公平性的构造**：五个臂**只有「方法材料」不同**——任务说明、规则清单、输出格式、
调用参数逐字相同。所以评分差异只能归因于「拿到的材料不同」，而不是「提示词写得不一样」。
这正是 M2 缺的那一环。

| 臂 | 方法材料 |
|---|---|
| `model_only` | 无 |
| `a_only` / `b_only` | 单个包的 SKILL.md 正文 |
| `concatenation` | 两份正文**机械拼接**，不做任何融合 |
| `fusion` | 一次真实融合产出的方案（机制 / 流程 / 产物 / 取舍） |

**产物一律是声明式检查规则**（`rule → 正则`），由测试台 `re.compile` 编译——
**全程不执行任何模型生成的代码**。理由有两条：契约本就规定方案阶段不输出可执行文件内容；
而**执行模型生成的代码本身就是风险**（仓库纪律：绝不执行包内代码），为一个实验开执行口
是拿最要紧的纪律换一个实验指标。声明式输出还让五臂格式完全一致，评分才可比。

**地基先证明自己可信**（`evaluations/e3_arms.py` + 15 条守卫）：
  · **作弊检查器必须满分** —— 否则评分器分不出好坏
  · **平凡检查器不该满分**（实测 <0.6）—— 否则语料没区分度，实验会测不出任何东西
  · 崩溃的检查器按**未检出**计；误报按**规则**而非按文件计
  · 正反例**交替排布**，防止检查器靠「位置在前的都有缺陷」作弊
  · 规则描述写的是「要找什么」而非「哪个文件第几行有问题」——**否则等于把答案抄给模型**
  · 编造规则名 / 坏正则 / **匹配一切的模式**（如 `.`）一律丢弃，**不记为检出**

**跑起来时又撞出一条「提示词只有半条」的规则**：`blockers` 在契约里是成对的
（有 blockers 就不许是 hypothesis / blocked 就必须有 blockers），而不变量清单里
**只有后半条**。模型正好踩在缺的那半上。已补 `blockers_imply_blocked`（第 17 条），
守卫**双向**——补一条不能把合法写法堵掉。

> **这类「清单与契约不同步」只有真实调用能暴露。** 单测不会告诉你清单漏了契约的一半。

**运行器**：`tools/e3-run.py`（五臂 × 3 次）、`tools/e3-fusion-material.py`
（生成 fusion 臂的方法材料，**重试到成功为止、但重试记录如实留档**——
那些失败本身就是真实通路的样本）。

### E3 收口：域1 负面信号成立，域2 是**不可测样本**（2026-10-01）

**域 1（代码审查，材料同域）——负面信号成立。** 两列 = 两对完全不同的材料：

| 臂 | 材料对 A | 材料对 B |
|---|---|---|
| `model_only`（无任何材料） | 0.400 | **0.400** |
| `a_only` | 0.331 | 0.305 |
| `b_only` | 0.410 | 0.286 |
| `concatenation` | **0.286** | **0.220** |
| `fusion` | 0.325 | 0.286 |

**`fusion` 两次都低于 `model_only`；`concatenation` 两次都最低**（后者复现 M2 的
「全量合并会稀释」，且是第二次独立实验指向同一结论）。

**域 2（配置与文档审查）——地板效应，测不出任何东西。** 无论材料是否同域，
平均检出率都只有 5.8%–8%，30 次里 11 次零检出。**既不支持也不反对域 1 的结论**，
应作为「不可测样本」存档。用明显更同域的材料重跑（`package-permission-design` +
`consent-default-deny`，两者命中域 2 的权限/密钥/环境变量）后检出率**一点没回升**——
所以测不出**不是因为材料不匹配**，而是那类中文运维规则（责任不清 / 时间窗口含糊 /
资源无上限）对模型太抽象，写不出有效正则。

**据此收回中途说过的一句**：「材料是否与任务同域可能比融合更能决定结果」——
只是推测，被自己的实验否证。

> **诚实的最终判断**：在这个任务形态下，「融合两个 Skill 优于只用模型」这个产品价值假设
> **没有获得支持**。五类认领、`retention`、火花读数——整套围绕「融合会产生新价值」的机制，
> **目前没有一个在实测上被支持**。这与产品「只核对不背书」的哲学一致：它早就说「认领不算数」，
> 现在第一次有了数值。

### 🔬 语义距离实测：跨域**不**让本层算不出落点，真正衰减的是**抓手**（2026-10-02 19:40）

上游文献说「源-目标语义距离越大，双方产出的原创性越高」（arXiv:2603.19087），
而四套对照实验**全部用同一对安全包**（`pair: ['ast-static-scan-arch','device-key-attestation']`）
——语义距离这个变量**从来没有被操纵过**。本节是第一次把它量出来。

扫 `skillhub-skill/` 与 `app/examples/` 全部 **9 个包、36 对**（14 跨域 / 22 同域），实测：

| 量 | 跨域对 | 同域对 | 判断 |
|---|---|---|---|
| `bridge().shared_axes` | 1–3 个（**没有一个是 0**） | 2–7 个 | 远**不等于**接不上 |
| `collide()` 候选数 | **14/14 对都给出了候选**（1–2 个） | 1–8 个 | 「跨域就出不来落点」是**错的** |
| 词汇层距离（共有标识符占比） | 0.0097–0.0290 | 0.1129–0.8636 | 分得开，门槛 0.05 落在空白里 |
| **零锚点候选占比** | **19.2%** | 3.8% | 随距离衰减的是**抓手** |

**为什么跨域对反而有共同结构轴**：8 个轴是**域无关**的，而写作包只抽到 2–3 个轴
（`outline-writer` 只有 `checks`/`evidence_refs`），安全包抽到 4–8 个——
**小集合必然是大集合的子集多。轴重叠量是包规模的函数，不是语义距离的代理。**

#### 据此落地的两件事

1. **`lexical_distance()`：把「远近」变成一个可核的产品读数**（`capability.distance`）。
   纯本地、确定性、零模型调用，只数已有原语 `markers()` 抽出的标识符，**没有引入新词表**。
   放在 `capability` 层而不是 `collision` 里，是因为 `collision` 只拿到能力层条目，
   而**按条目量分不开远近**（实测跨域 0.000–0.103 vs 同域 0.014–0.633，两段交叠）——
   必须量在正文全文上。`verify_packet` 会重算整层，所以这个读数同样改不了。
2. **零锚点候选从 `candidates` 移到 `unanchored`**（碰撞候选 v2）。
   `candidates` 对外承诺的是「**可锚定**的落点」，契约还要求模型的 A/B 候选把
   `direction_id` 指到其中一个；空抓手的候选既给不了抓手，又占着契约锚点的位置。
   **不删**——删掉就是把「本层算不出抓手」偷换成「这条路不存在」；
   只是不再冒充可锚定落点。36 对里 **8 对**因此变成「本层没算出抓手 → 回落自由探索」。

#### 没做的

- **UI 没加这个读数**：`app/fusion-ui.js` 有**别人未提交的改动**（厂商目录），
  在同一个文件里改动无法与它分开提交，按「只提交属于本次工作的文件」纪律放弃。
  读数已在 packet 里，界面渲染留待该文件解冻。
- **没花额度做真机跨域实验**：模型层「语义距离是否影响产出」**本地测不出来**，
  必须在真机上跑跨域对才能验。本节所有数字都是**本地结构层**的，不是模型层的。

### 🔴 碰撞算法 v6 的**第一次真机验证**：一个判据有效、一个失效、一个过灵敏（2026-10-02 19:00）

`glm-4.7` 真实调用，`ast-static-scan-arch × device-key-attestation`，
第 1 次被契约拒（引文重锚定修正 8 处、2 处锚不动），**第 2 次通过**（131.5s）。

| 判据 | 真实结果 | 判断 |
|---|---|---|
| **候选必须锚到 `collision_id`** | A/B 候选的 `direction_id` **真的锚到了 `c1`**（本地算出的落点），C 用 `independent` | ✅ **有效**——模型自然满足，不需要反复重试 |
| **标题回声硬拒绝** | 三个标题全是新的，**一次都没触发** | ✅ **不误杀** |
| **新颖性** | 三条**全部「不可测」**（新造 0/0、0/6、0/0） | ❌ **在真实产出上失效** |
| **借用可核验** | **2/3** 触发 `claimed_borrow_unverified`（核验率 0%） | ⚠️ **可能过灵敏** |

#### 新颖性判据在真实模型上测不出来

`MIN_DENOMINATOR = 8` 是在 E3 留档上定的（那些产出里机制描述较长）。
**真实模型的机制描述很短**——标识符往往只有 0~6 个，够不到 8。

所以它在真实使用中**几乎永远显示「不可测」**，等于一个不产出任何读数的指标。
**不调门槛**（没有数据支撑，调了就是重犯「没有真实数据就改阈值」的错），
但这一条必须如实记下来：**新颖性目前是个测不出东西的指标。**

#### 借用可核验 2/3 触发——需要判断是判据太严还是模型在复述

两个候选的 `from_a`/`from_b` 在母包里**一处都核不到**。
这与 E3 的发现一致：**模型用自己的话重写，不落母包原句**。
但 2/3 的触发率说明这个判据**分不清「真的在编」与「说得太转」**。
它现在是**标风险不拒绝**，所以不会误杀——但作为读数，可信度也要打问号。

#### 顺带：契约的第一道关仍然是引文

两次调用都先撞在引文上（校验顺序：引文 → profiles → 锚点 → 回声 → 方向引用）。
**新判据一次都没成为拦路的原因**——这是好消息（不误杀），
但也意味着**它们的实际拦截效果还没有被真实数据检验过**。

留档：`app/fusion/evaluations/fill-live-v6.json`（含被拒的那次）。

### 🔴 核心算法：碰撞发现权收回本地（2026-10-02，机主裁定后实现）

机主裁定了两件事，本节是它们的落地：

1. **碰撞发现权收回本地** —— 本地算法出候选，模型只做具体化。
2. **复述分级处理** —— 标题复述**契约层硬拒绝**，机制复述**核对器标风险**。

#### 为什么要这么做：四套实验测出的三件事

| 现象 | 证据 |
|---|---|
| 给定方向清单 → 模型整段照抄 | 域4 `fusion` 臂 **9/9** 方向标题与材料完全重合 |
| 五类认领与输入无关 | 两个差异很大的 goal，五类分布一字不差 |
| 现有核对器抓不住复述 | 上述 9/9 复述，`spark` 里**零** `new_mechanism_near_*` 风险 |

**「让模型想方向」这个提问方式本身在诱导抄写。** 所以改提问方式，不改模型。

#### 新增 `app/fusion/collide.py`：本地碰撞候选

三步全确定性、零模型调用：

1. **失效面优先** —— `bridge_failures` 的 gap 是「A 在 B 的某环境下没有可援引规则」这一
   **可核事实**，比「哪里像」强得多，用它当候选骨架；
2. **机制配对补齐** —— 失效面为空时退化为「A 的硬性规则 × B 的动作/校验」；
3. **`shared_axes` 为空就不产出** —— 按构造接不上，不假装接得上。

**一个必须守住的边界**：本地候选为空时**回落到模型自由探索**，而不是拒绝。
把「本层算不出」变成「不许模型试」就是扼杀探索。

#### packet 升到 v6

`packet['collision']` 是**顶层键**（不是塞进 capability），因为它是模型与契约之间的
独立一层。`verify_packet` 的键集合、`messages()` 的 user payload、
**`verify_packet` 的重算校验**（改了就必须重算重来）、以及给界面的返回摘要都同步了。

**不做版本兼容**：`verify_packet` 已经是「形状不对就拒、不裁剪不修补」的立场，
为旧形状开后门会破坏 `packet['sha256']` 的完整性保证。`protocol_sha256` 因此改变，
旧留档全部失效——**这是有意的**：形状变了就该重新 prepare。

#### 顺带堵死一个旧漏洞：`independent` 的两义

旧夹具给 A/B/C 三个候选全写 `direction_id: 'independent'`。而跨域的一对
`rule_directions.suggestions` **本来就是空的**（旧层在文本里找共同词，域外一对按构造
产不出方向），于是「A/B 候选必须引用被采纳的方向」在跨域场景下**永远不可能满足**——
以前全靠 `independent` 侥幸通过。

现在 A/B 方向的 `direction_id` 必须是本次 packet 的 `collision_id`（本地给的），
只有 orientation C 可以用 `independent`（第三类本就是「与 A、B 无关」）。

**豁免范围被刻意收窄**：锚到碰撞落点的候选只豁免「方向引用」这一项校验，
`blockers` / `gaps_to_fill` / `workflow` 这些**与方向无关**的判据一条都不豁免。
我第一版豁免得太宽（`continue` 掉了整个循环），4 条旧守卫当场变红。

#### 复述分级：第一级已用真实数据验过

| 验收 | 结果 |
|---|---|
| 域4 `fusion` 臂 9 个真实复述标题 | **9/9 判为回声**（会被硬拒绝） |
| 真实模型自列缺口那批 3 个标题 | **0/3 误判**（不误杀） |

两条都固化成守卫进 CI，不再靠我一次性的核对。

**回声判据踩了两个坑**：
1. 第一版按字符数判长度门槛，于是 `icacls 权限`（6 ASCII + 2 汉字 = 8 字符）刚好越过门槛
   ——**一个英文标识符把 5 个字的中文短话灌过了门槛**。改成按**汉字数**判（≥5）。
2. `anchors` 曾混进母包条目里查不到的词（`Windows` 来自场景词，而那条条件分支因为
   `max_items_per_axis=6` 截断根本没进 `items`）。是守卫
   `test_every_anchor_can_be_found_in_a_parent` 当场抓出来的。修法不是放宽守卫，
   而是**让 anchors 严格来自 `items`**——场景词仍出现在 `gap` 文字里，
   但只有能被母包条目背书的词才配当抓手。

#### 新颖性进核对器：只报告，永不拒绝

分母不足时 `ratio = None`（**不可测**），**不是 0**——0 会被读成「测出来是零」。
同时**落地率 `parent_ratio` 不受门槛限制**（它是「新造 / 母包」的比例，
分母小时仍有信息：真实方向1 只有 6 个标识符，但 6 个里 4 个来自母包）。
把两者一起丢掉会让人以为「这句话没有任何可核信息」。

借用自述接上可核验：核不到 → 新风险码 `claimed_borrow_unverified`（标风险不拒绝），
文案写明**这不代表它说谎**，只代表本层给不出凭据。

#### 界面

新增 `02c / LOCAL COLLISION` 面板：落点、缺口、规则侧/场景侧、可核抓手、
被剔除的抓手（写明「宁可少给，不给来路不明的抓手」）。
火花读数区新增「新颖性与借用可核验」，**分母不足时显示「不可测」而不是 0%**。

#### 实验侧收敛为薄壳

`app/fusion/evaluations/e3_novelty.py` 的 `markers` / `provenance` / `echo_ratio` /
`claimed_source_verified` / `MIN_DENOMINATOR` 改为从 `collide` re-export，
**产品是真源，实验侧不留第二份**。保留的只有被弃用的相似度判据（守卫靠它钉住
「相似度会把空话排最前」这个教训）与实验独有的具体性/产物清单/引文可核验。

### 🔬 本地接地评估：零模型调用回答「碰撞算法算得站不站得住」（2026-10-03）

2026-10-01~02 为了回答「融合到底有没有用」跑了**四轮 E3、约 50 次真实调用，四轮全部因小样本噪声被撤回**。
而其中有一个问题**根本不需要调用模型**：`collide.py` 算出来的候选，作为落点站不站得住——
那是纯本地、确定性的。

新增 `app/fusion/evaluations/collision_gold.py`（36 对真实包、140 个候选、**零 API 调用、零额度**）。
**第一次跑就抓到两个真缺陷，两个都是看原始输出发现的，看汇总数字发现不了。**

#### 缺陷一：YAML frontmatter 被当成硬性规则（98 个候选里 54.1% 中招）

`capability._scan` 逐行扫全文，**包括 SKILL.md 顶部那段 frontmatter**。
于是这样的行被抽成一条**硬性规则**：

    description: 面向独立开发者与产品设计师。提供安装确认 UX 设计、内容哈希校验、
    人话权限清单、默认拒绝、越界自动拒绝、无交互默认拒绝、负面断言必须由静态检测
    背书（不能由声明背书）。代码示例以 Python + JSON Schema 实现。

它命中了 constraints 的模式（默认拒绝 / 越界 / 必须），于是**包的自我描述被当成了方法本身的约束**。
更直接的证据：有一侧的「动作」是 `summary: … ¥99 一次性买断，不订阅。`——
**拿售价行当动作**，那不是碰撞，那是噪声。

实测：含 frontmatter 侧的候选 **53/98（54.1%）**，pair 侧 **62/196（31.6%）**。
修法是 `capability.frontmatter_span()`——**只认文件第一行就是 `---` 的那一段**，
因为 markdown 正文里 `---` 是常见分隔线，见到就跳会把正文整段吞掉。

**修复后：frontmatter 侧 62 → 0，候选 53 → 0。**

#### 缺陷二：候选的 `gap` 文本不具区分性（14 个候选对模型而言是同一个）

退化路径的 `gap` 写死成模板：

    A 的这条硬性规则在 B 的「steps」这一步上会怎样生效，B 现在没有对应约束

「**这条**硬性规则」没说是哪一条。于是**两个不同的候选产出一模一样的 `gap` 与 `anchors`**，
真正不同的信息藏在 `pair.a.text` 里——那是结构字段，**模型不会去比对**。
实测 21 对里 14 个属于这种情况：**对模型来说它们就是同一个候选。**

这不是去重问题（底层 pair 确实不同，丢掉就丢了真信号），
修法是**把差异摆到模型看得见的地方**——`gap` 现在写出两侧轴名与原文片段：

    A 的「constraints」条目「**核心**：**负面断言必须由静态检测背书**。」落在
    B 的「steps」条目「1. manifest 声明 "I claim: not read .ssh"」上，而 B 在这一步没有对应约束

**修复后：签名冲突 14 → 0**（36 对 117 个候选全部唯一）。

#### ⚠️ 连带作废一个我们自己记过的数字

修掉 frontmatter 之后，`test_collision_distance` 里那条守卫**当场变红**。
查下来是**守卫自己的算式错了**：它比的是**原始计数**，
而两组**分母差 4.5 倍**（跨域 21 个候选 vs 同域 96 个）——拿计数比比例必然得出相反结论。

改成比**比率**后，方向没有变，但**同域那一侧从 3.8% 变成了 7.7%**：

> **原先记在 CHANGELOG 与设计判断里的「跨域 19.2% vs 同域 3.8%」中的 3.8% 已作废。**
> 跨域 19.2% 仍然成立（同域侧数字变化是抽取修正的结果，不是结论被推翻）。

顺带记一条：修守卫时我自己写出了 `cross = same = [0, 0, 0]`——
两个桶指向**同一个列表**，两组数据累加到一起，比出来永远相等且**不报错**。
**这个项目已经吃过一次共享状态的亏，这里是第二次。**

#### 这条评估线**不**测什么

**它不做人工判定，因此测不出精确率/召回率。** 语义正确性要人逐条判断
「这算不算真碰撞」，而本项目目前只有**单一标注者**（写这段的人就是唯一标注者），
没有第二标注者做一致性校验。拿它当基准等于**自己当自己的裁判**。

它只测**结构性缺陷**——那些不需要主观判断、一眼看出不对的东西。
守卫盯的是**「不许比冻结基线更差」**，不是「必须等于某个数」。

#### 验证

- `python app/fusion/evaluations/collision_gold.py` → anchored 91.4% / 退化路径 94.3% /
  frontmatter 侧 0.0% / 签名冲突 0 / frontmatter 候选 0
- `test_collision_gold.py` 7 条新守卫（已登记进 `app.yml`）
- `test_collision_distance.py` 18 条（守卫算式已更正）
- `check-test-registration` exit 0（31 个模块与 CI 登记一致）

#### 一条值得单独记的观察

退化路径（规则 × 动作）占 **94.3%**，而 docstring 里称作主路径、也更强的
**「失效面优先」只产出 5.9%**。也就是说**这个算法在实际材料上几乎只跑它最弱的那条路**。
这不是本次要解决的问题（要先有数据才知道该往哪使劲），但它应该被记下来。

### 🔴 `json_schema` 生成期约束逐家实测：三家端点**全部丢弃它**（2026-10-03）

这条本来是「把确定性收回来」里最省力的一条——`RESULT_SCHEMA` 已经是仓库里的单一数据源，
直接当 `json_schema` 发过去，形状问题在**生成期**就没了。
**在动手接线之前先实测了支持情况，结论是：不能用。**

| 端点 | 小 schema | 真实 `RESULT_SCHEMA` | 判别式探针 |
|---|---|---|---|
| `api.minimax.cn`（MiniMax M3） | 通过 | 返回的键**完全对不上** | 「I don't see any schema provided」 |
| `open.bigmodel.cn/api/paas/v4`（glm-4.7） | 通过 | 返回用户记录结构，**且带围栏** | 返回 `{}` |
| `open.bigmodel.cn/api/coding/paas/v4`（glm-4.7） | 写不完 | — | 「I don't have a schema — none was provided」 |

**关键在于第三轮那个判别式探针。** 前两轮只能说明「返回的和 schema 对不上」，
有**两个相反的解释**：

- A. 供应商忽略 schema → 这条路死的
- B. **我的请求格式写错了**，provider 根本没看到 → 这条路可能是活的

不区分开就会白放弃一个真能力。所以第三轮用一个**答案不可能靠猜**的 schema：
枚举值是三个自造词（`qvv_7` / `zpl_3` / `mxk_9`），提示词里**一个字都不提**。
三家回来的都是「你没给我 schema」——**payload 被端点整个丢弃，不是看到了不执行**。
所以是 A。

> **这类假约束是最坏的一种缺陷：看起来安全。**
> 加上去会让人以为「形状问题不用管了」，而实际上什么都没发生——
> 2026-10-03 那次六选六里，真正死在形状上的问题一个都没被它挡住。

因此**没有接线**。新增的 `contract.strict_schema()` 仍保留，但
**只被测试调用**，并新增守卫钉住三件事：

- 投影必须丢掉解码器做不到的长度/数量类关键字、保留结构与枚举
- **没有任何供应商被实测为强制执行**（哪天红了 = 有家真支持了，要连同证据更新）
- **`engine.py` / `providers.py` 里不得出现 `json_schema` 这个键**，
  厂商目录也不得声称支持——**没人能顺手把它打开**

#### 探针本身有缺陷时，结论必须重测

第一版探针用 `max_tokens=200`，真实 schema 必然写不完，于是 `finish=length`、
正文为空。当时若就此收手，会得出「智谱不支持」——
**那是我探针的锅，不是供应商的**。第二版放大预算、显式关掉思考之后，
拿到的却是「接受但完全对不上」。**两次都不是最终答案。**

#### 留档

`evaluations/json-schema-support.json`（两轮探针）·
`evaluations/json-schema-enforcement.json`（判别式探针）·
`test_json_schema.py` 9 条守卫（已登记进 `app.yml`）

#### 这条路走不通之后，剩下的路就更明确了

生成期约束靠不住 → **只能在本地做**。也就是「骨架本地生成」那条：
不管供应商支不支持，确定性都由本地代码掌握。

### 🟡 本地骨架生成：已实现并测过，**但没有接进默认路径**（2026-10-03）

新增 `app/fusion/skeleton.py`——把确定性的部分从模型手里收回来。
`RESULT_SCHEMA` 本来就是单一数据源，`packet` 里数一数就知道
`direction_reviews` 该多长、有哪些 `collision_id`、哪些文件名可以引用，
**让模型去数，是把确定性活儿交给最不擅长数数的一方**。

预填的全是确定性的：字段名、`candidates` 恰好三条且朝向依次 A/B/C、
`profiles` 恰好两条且 parent 为 A/B、每条候选的 `ablation_checks` 恰好两条
（分别去掉 A、去掉 B）、`baselines` 恰好那五个、
`direction_reviews` 的条数与 `direction_id` 全部来自本地。
另附 `citable_paths()`——**编造 `evidence.path` 是真实运行里最高频的拒绝原因**，
清单先给全，模型就不必靠猜。

留空的是全部叙述性文本与分类判断。空槽形状与契约一致，所以模型填完形状天然就对。

#### ⚠️ 为什么不直接接进 `synthesize`

**因为这个改动的收益还没测过。** 它减少形状类失败是显然的，
但会不会**帮到内容**（引文可归位率、复述率有没有变差）——
**只有真实调用能回答**。按本项目纪律，未经测量的假设不该直接改默认路径。

`test_skeleton.py` 里有一条守卫专门钉住「`engine` 还没接线」：
哪天真要接，得先跑真实对照测量，然后**连同数据一起改那条断言**，
而不是「看着像更好就接上」。

接线时只改 `engine.messages()` 一处（把骨架并进提示词），
并新增「本地组装 + 校验」那一层。**不要把模型输出直接当成最终结果。**

#### 接线前必须做的测量（写清楚，免得接的人自己发明口径）

同一材料对、同一模型，对比接前接后这几类失败的**条数**：
`direction_reviews` 数量不符 · `candidates` 恰好三条 · `ablation_checks` 恰好两条 ·
`baselines` 恰好五个 · 多余字段；
以及**内容类**指标（引文可归位率）有没有变差。
**内容类变差也算失败**——省下的形状错误不值得拿内容质量换。

#### 验证

`test_skeleton.py` 18 条（已登记进 `app.yml`，33 个模块）
其中一条是**对着 `RESULT_SCHEMA` 本人**核字段集，而不是对着测试自己那份手抄的字段表——
本项目吃过 `max_tokens_field` 两套机制、其中一套还是错的这种亏。

### ✅ 骨架接线：形状由本地定，内容仍归模型（2026-10-03，机主裁定接线）

上一节写的是「已实现但没接线，收益未经测量」。**机主裁定接。** 以下是接线时发生的事，
其中一条是**接线当天被既有测试当场抓住的真坑**。

#### 接线只改两处

- `engine.messages()`：把 `skeleton(packet)` 作为 `answer_template` 并入用户消息，
  并写明「空串 = 还没写，不是留空」
- `engine.synthesize()`：`parse_json` 之后、`_reanchor`/`validate_result` 之前
  加一层 `assemble()`，装配报告随结果一起返回

`messages()` 留了 `with_skeleton=True` 开关，便于对照测量。

#### 装配的三条硬纪律

1. **绝不替模型编造内容**：数组比要求短 → **直接拒**（编不出来），
   比要求长 → 截断并记进 `assembly.truncated`
2. **只覆盖本地已知的结构位**（`parent` / `orientation` / `direction_id` /
   `ablation_checks[].removed_parent`），其余一字不动
3. **覆盖必须留痕**：模型写了别的值就记进 `assembly.disagreements`——
   它同时是「骨架到底有没有帮上忙」的测量数据。**悄悄改掉不留痕，
   那就和放宽校验没有区别了。**

#### 🔴 接线当天被既有测试当场抓住的坑

第一版装配顺手把 `evaluation[].baselines` 也填回那五个（和提示词里的告知一致）。
`test_a_result_missing_a_required_baseline_is_rejected_not_downgraded` **当场变红**——
因为「缺一个基线」这条真实的契约检查，被自己改成了**永远不会失败的空断言**。

这就是「不放宽校验」那条纪律在起作用：**检查是别人写的，我改代码时它没让着我。**

改法：**提示词里告知那五个值（有用），验收时不修复（更重要）**。
即「提示减失败、验收不放松」——两条都要。
已加 `test_assembly_must_not_repair_a_missing_baseline` 钉住。

#### 提示词开销（36 对真实包逐对量过）

| | 字符数 |
|---|---|
| 骨架带来的增量 | **+3,021 ~ +3,284**（2.6% ~ 9.9%） |
| 最坏的一对（接线前） | 122,582 |
| 最坏的一对（接线后） | **125,738** |
| 上下文预算 | 160,000 |

**36 对没有一对越界**，但余量从 23.4% 降到 **21.4%**——两个百分点，
记下来以免以后再加东西时忘掉余量已经变薄。

#### 验证

- `pytest app/fusion` → **533 passed / 2 skipped / 650 subtests**
- `test_skeleton.py` 23 条（新增 8 条装配纪律；原「未接线」那条按裁定改写为装配纪律）
- 36 对真实包 `messages()` 预算核对：无一对越界

#### 接线后的真实对照测量：跑完了，结论是**无法定论**

同一材料对、同一模型（MiniMax M3 / `thinking: disabled` / 16384）、六次采样，
**只换「骨架是否接线」这一个变量**：

| 失败类别 | 接线前 | 接线后 |
|---|---|---|
| **形状类**（数组长度 / 多余字段 / 朝向） | **0** | **0** |
| JSON 语法类 | 4 | 4 |
| 截断 | 0 | 1 |
| 内容类（进到契约深处才被拒） | 1（引文行号无效） | 1（blockers 锁） |
| 其中重锚定：修正 / **未能重锚** | 6 / **3** | 5 / **0** |

**为什么是「无法定论」而不是「有效」**：骨架要解决的是形状类失败，
而**这六次里形状类失败本来就是 0**。**没有基线，就无从判断改善。**

唯一动了的读数是**未能重锚 3 → 0**，而内容类失败的**位置往后挪了一格**
（从引文行号挪到 blockers 锁）——方向与「骨架帮上忙」一致，
**但一条数据不构成证据**。这是本项目**第六次**栽在小样本上，
前五次的结论全部被撤回，这次也不该例外。

要真下结论，至少需要：两类各 10 次以上采样，且**必须采到形状类失败的样本**
（没有失败样本，就没法证明它修得了失败）。留档
`fill-live-m3f.json`（接线前）· `fill-live-skel.json`（接线后）。

顺带一条**更高频的发现**：接线后的六次里，**JSON 语法类仍占 4/6**——
它是当前最高频的单一失败原因，比形状类高一个量级。
**优先级应当据此重排**：先解决 JSON 语法，再谈骨架的边际收益。

### 🔬 分布诊断：失效面优先为何几乎不触发（2026-10-04）

`collision_gold.py` 量出 `degenerate_share = 94.3%`——`collide.py` 在真实材料上
几乎只跑它自己称作**主路径**的「失效面优先」，后者只产出 5.9%。
**但那个数不解释「为什么」。** 新增 `evaluations/collision_path.py` 把断点逐层拆开
（36 对、9 个真实包、**零模型调用**）。

#### 第一个猜测被直接排除

| 断点 | 对数 |
|---|---|
| S1 `shared_axes` 为空 → `collide()` 直接 return | **0** |
| S2 `shared_axes` 非空但 `gaps` 为空 → 退化路径接管 | **28** |
| S3 `gaps` 非空但候选全无抓手 → 全进 `unanchored` | **7** |
| 走失效面路径且拿到抓手 | **1** |

「跨域对没有共同轴所以给不出落点」——**一对都没有**。这个解释不成立。

#### 根因：判据窄到只在一种书写风格下成立

真正的断点在 `bridge_failures` 的判据链**第一步**。它要从一侧 `conditions` 里抽
**强场景词**，而 `_scenario_terms` 只从**引号字面量**或 **`==` 右值**里抽。
仓库里的条件分支绝大多数不是这么写的：

```
if k not in ALLOWED_KEYS:            ← `not in` 不是 `==`，抽不出
if not g or g in [".", "..", "/"]:    ← 同上
if env_var_name not in env:          ← 同上
if scan["critical"]:                 ← 引号里的小写 → 降级成 weak，不报出
「新模型一定更好」这个假设被当成事实写进报告   ← 中文自然语言，压根不是代码
```

**实测 9 个包里只有 1 个（`device-key-attestation` 的 `Windows`）抽得出强场景词**，
于是 **36 对里 28 对连第一步都过不去**（77.8%）。

> **换句话说：失效面能不能产出，取决于包的条件分支是否恰好写成 `X == "ProperNoun"`。**
> 这不是算法「弱」，是**判据窄到只在一种书写风格下成立**——
> 而仓库里 8/9 的包都不这么写。

#### 这条诊断线**不**判断这是不是缺陷

放宽抽取范围是一个可能的修法，但 `capability._scenario_terms` 的 docstring 写明：

> 噪声比漏报更糟：每个 gap 都要有人或模型去处理，噪声会淹没真信号。

放宽会换来多少真信号、又会引入多少 `nonce`/`val`/`tid` 这类噪声，**必须先量**。
**本节只把现状量清楚，修法与口径留待机主。**

守卫 `test_collision_path.py` 7 条，把断点分布钉住，**其中一条专门钉住
「S1 必须是 0」**——免得下次谁再提出「没有共同轴」这个解释，可以直接指出来。
另有一条钉住「弱词永远不能变成 gap」，保证 `capability.py` 里那次修复没被回退。

### ✅ 安装包重打（2026-10-03 21:00）—— 骨架接线后的第一版可分发包

走 CI 同一条公开通道（`bundle-desktop.yml` 的步骤逐条照做），**本地产物与 CI 一致**：

- `python app/build.py --public-seed` + `verify_build --public`
  → `public_mode: true`、cache digest **`01b9429d436dd177`**
- `assemble-web.py` → ui-dist 15 个文件
- sidecar **从当前源码重建**（`engine.py` 变了，不重建就是死代码）→
  sha256 `1ac1c51d793049c2a1e7c746b47f433c9e8673d851d6609f05135bb4caaadc15`
- `sidecar:smoke` exit 0（壳来源放行含预检、陌生来源拒绝）
- `cargo test --release` → 9 passed
- `npx tauri build` → `flashpoint_0.5.0_x64-setup.exe`
  **11,345,956 字节，sha256 `71ea8f8263da7f8c0bc3d8cf7bed8bf459b90fb7dc178ccf1559fcc5f27ce512`**
- 静默安装到 `D:\App\flashpoint`，装出来的 `flashpoint-fusion.exe`
  **与构建产物逐位一致**（1ac1c51d…）
- **9222（CDP 调试口）未监听** · 1430 未监听 · 4199 由装出来的 sidecar 监听
- 实机冒烟：陌生来源 `Origin: https://evil.example` → **403**（在路由前被拒），
  壳来源放行（未知路径 404，说明已进应用层）

**更早的每一批（`122c34f0…` 及之前）全部作废，不要分发。**

#### ✅ 安装目录三个旧安装包已处理（2026-10-04）

移入 `D:\App\flashpoint\_旧安装包-勿分发\`，同目录放一份 `README-勿分发.txt`
逐个记录字节数、sha256、日期，并写明当前可分发包在仓库哪个位置。
**`flashpoint-setup-latest.exe` 这个假「latest」名字是主要风险源**，现已不在安装根目录。

#### 打包时顺带修掉一个「永远红的守卫」

`tools/check-sidecar-copies.py` 比的第一处是 `src-tauri/dist/flashpoint-fusion.exe`——
**那个目录现在没有任何东西会写进去**（`package.json` 与 `dev-verify.py` 都用
`--distpath src-tauri/binaries`）。于是它拿一个若干版本之前的陈旧文件跟新产物比，
**永远报不一致**。

**一条永远红的守卫等于没有守卫**：它只教会人忽略红色。这次它真的红了，
而红的原因是它自己在比一个没人写的路径。已改为比构建脚本真正写出来的位置。

#### 一次被污染的运行时检查，值得记

第一次启动壳时 4199 **在我启动之前就已经在监听**——占用者是
`sidecar:smoke` 测试残留的 sidecar（路径在仓库里，不在安装目录）。
也就是说壳自己的 sidecar 很可能因端口被占而没起来，**那次检查不算数**。

杀掉残留、确认三个端口全空后重测，才拿到上面那组读数。
**「端口在监听」不等于「对的东西在监听」**——要看 OwningProcess 的路径。

#### 顺带一条分发风险（未处理，留给机主）

安装目录 `D:\App\flashpoint` 里躺着三个**旧安装包**：
`flashpoint-setup-0.5.0.exe`（9-26）、`flashpoint-setup-latest.exe`（9-28，11,204,565 字节）、
`flashpoint-setup-v0.6.0.exe`（9-28）。它们不是本次安装器放的，是更早手工拷进去的。
`flashpoint-setup-latest.exe` 这个名字**极容易被误当成本次要分发的那个**。

### 🔴 顺带抓到：我们在**拒绝自己的结果**（2026-10-04）

M3 重跑（JSON 容错已生效）时报出 `多出 ['line_range_relocated']`。
一开始以为是模型多写了字段——**查下去发现那是本产品自己加的**：

```
evidence_reanchor.py:175   ref['line_range_relocated'] = True   # 留痕
contract.py  no_extra_fields                                    # evidence 恰好六个键
```

`reanchor_evidence` 是**就地修复**，归位成功后给引文留下记账键；
契约的 `no_extra_fields` 禁止 evidence 出现规定六键之外的任何字段。于是：

> **每一次成功的归位，都保证这份结果被我们自己的契约拒绝。**

三个模型（`glm-4.7` / `glm-5.3` / `MiniMax M3`）的真实采样里都出现过这条拒绝理由。
也就是说**「引文行号无效」这一整类失败里，有一部分根本不是模型的问题**。

修法：**摘掉记账键，不是把它加进 schema**。后者等于给 `no_extra_fields` 开口子，
模型多写一个字段也会被当成合法。**记账信息归记账，形状归形状。**
摘掉的数量记进 `reanchor.relocation_marks_removed`，留痕没丢。

#### 守卫：这次差点又只测了函数、没测管线

第一版守卫直接调 `strip_relocation_marks`，反向验证把 `engine._reanchor` 里那句去掉
——**整条 `test_relocate.py` 仍然全绿**。因为守卫绕过了管线。

补了 `ReanchorWiringTests`：走**真实的 `engine._reanchor`**、用**真包**、
断言**送进契约的对象上那个键已经不在了**。变异后确认会红（2 条失败）。

> 这条补充还顺带暴露了另一个问题：这两条守卫最初因为
> `Path(__file__).parents[1]` 算成 `app/` 而不是仓库根，被**静默 skip**。
> **跳过比红更危险**——路径算错会让守卫看着是绿的、其实什么都没验。
> 已改成找不到包就直接 AssertionError，**不再 skip**。

### 🔬 M3 第四轮：截断消失，剩余 JSON 失败**按设计不可修**（2026-10-04）

`max_completion_tokens` 从 16384 提到 **32768**（实测产出 10k–14k，16384 余量太紧），
自伤修复后重跑。同材料同模型，四次采样：

| # | 用时 | finish | completion_tokens | 解析 |
|---|---|---|---|---|
| 1 | 113s | stop | 13,507 | ✅ |
| 2 | 127s | stop | 14,310 | ✅ |
| 3 | 110s | stop | 14,412 | ✅ |
| 4 | 64s | stop | 10,429 | ❌ `Expecting ',' delimiter` @5994 |

**截断彻底消失**（0/4），严格合法 3/4。

#### 🔴 又一次猜错——但这次有样本，所以结论是硬的

我此前推测「剩下的 JSON 失败是数组元素间缺逗号」。**抓了真实样本，结论是这个推测错的。**
现场：

```json
"Windows 分支条件（platform.system() == \"Windows"）—— 作为 AST 条件分支扫描的练习场景",
```

模型把 `"Windows"` 的**开引号转义了**（`\"`），**闭引号忘了转义**。
于是字符串在 `Windows` 之后就被结束，`）—— 作为…` 掉到字符串外面 → 语法错误。

**这是第三种形状**（此前是围栏、尾随逗号），而且是**引号转义不配对**。

#### 为什么**不修**——这是设计结论，不是「暂时没空」

要「修」就得猜「这个字符串本该在哪里结束」：
补一个 `\"` 有多种可能落点，选哪个都是**替模型改写它自己的主张**。
而那正是本项目反复拒绝的事（「从一堆文本里猜哪段是答案」）。

**归属很干净**：这是**模型侧的错误**，该如实报出来。
`Expecting ',' delimiter` 这句报错还误导——真实原因是引号，不是逗号；
但把它改成误导性文案属于另一件事，不在本次范围。

> **这是本项目第二次「没样本就下结论」翻车。**
> 上一次：只凭 Python 报的**第一个**错认定「尾随逗号」，而真实样本有 5 处、我只修了 1 处就以为修完。
> 这一次：凭推测认定「数组元素间缺逗号」，真实形状是引号转义不配对。
> **判据：凡是要决定「修不修」的，必须先有样本。** 已把抓样本写进流程。

#### 顺带：M3 的失败画像已经收敛到「引文保真度」

第四轮剩下的失败全部是「模型给的引文对不上真实文件」：
重锚定修正 **16 / 1 / 19 处**，未能重锚 2–8 处。
**契约在该拒的地方拒了——它没有放过幻觉**，这是正确行为。
换句话说 M3 跑不动完整流程，**卡的是它的引文保真度，不是本产品的解析或形状**。

留档：`evaluations/m3-json-defect.json`（四次逐次读数 + 失败样本原文上下文）·
`fill-live-m3self.json`（六次采样）

### ✅ 安装包重打（2026-10-04 18:50）—— 词表 + 自伤修复之后的第一版

走 CI 同一条公开通道（`bundle-desktop.yml` 的步骤逐条照做），**本地产物与 CI 一致**：

`flashpoint_0.5.0_x64-setup.exe`
- **11,355,460 字节**
- sha256 **`a4e79abc2707932b38106cb17731372d9eb2f8a053674d114721b049cdbc3de6`**
- cache digest `fdef1d3a36904319`（`public_mode: true`）
- 副本放在 `releases/`（**不入 git**，见 `.gitignore`）

- `build.py --public-seed` + `verify_build --public` → `public_mode: true`
- `assemble-web.py` → ui-dist 15 个文件
- sidecar **从当前源码重建** → `79693cc8ef335c9d…`，
  **静默安装后与装出来的那份逐位一致**
- `sidecar:smoke` exit 0（壳来源放行含预检、陌生来源拒绝）
- `cargo test --release` → **9 passed**（`target/` 昨天清理过，这次是冷构建）
- `check-sidecar-copies` / `check-shell-bundle` / `check-release-no-cdp` **全 exit 0**
- 运行时：4199 由**装出来的** `D:\App\flashpoint\flashpoint-fusion.exe` 监听
  · **9222（CDP 调试口）未监听** · 1430 未监听 · 陌生来源 **403**
- 收尾：三端口全空、零残留进程

**更早的每一批（`71ea8f82…` / `122c34f0…` 及之前）全部作废，不要分发。**

> **这次特意先确认三个端口干净再启动。** 上一轮实测时 4199 **在我启动之前**
> 就已被 `sidecar:smoke` 的残留进程占着，导致那次运行时检查**不算数**。
> 「端口在监听」不等于「对的东西在监听」——得看 OwningProcess 的路径。

### 🔧 报错文案：把 json 自己的判定和位置带出来（2026-10-04）

上一节的 M3 失败现场是「引号转义不配对」，而 `json` 报的是 **`Expecting ',' delimiter`**
——**完全误导**（真实原因是引号，不是逗号）。当时就是「只看这一句报错」把排查带偏的。

现在报错长这样：

```
Invalid or ambiguous JSON, and the defect is not one this product repairs
(only trailing commas and missing commas between object members are repaired;
guesses are refused). See changes for what was tried, if any.
json 自己的判定：Expecting ',' delimiter（第 1 行第 44 列，字符 43）。
```

**不替 json 诊断**（它也会误导），但**给出位置**——
拿到「第 1 行第 44 列」就知道该去看哪里，这正是当初缺的那一环。

#### 边界：绝不回显内容

供应商响应体**不整体回显**（可能含提示词或凭据）。
`_why_unrepairable` **只取 `msg` / `lineno` / `colno` / `pos`，不碰 `exc.doc`**——
即使将来 json 的报错文案变了，也不会顺手把正文带出去。
已加守卫：拿一个含 `sk-…` 的坏 JSON 喂进去，断言错误信息里**不出现**那个串。

### 🔬 骨架子任务的受控对照测量：**看不出差异**（2026-10-04）

接线时没测就接了（当时的理由是「减少形状类失败是显然的」），
后来发现**形状类失败的基线本来就是 0**——那次测量在原理上就无法定论。
接线本身已由机主裁定保留，`tools/ab-skeleton.py` 补上那份缺失的对照。

**两臂走的是同一条验证链**：`with_skeleton=False` 只是**不附 `answer_template`**，
装配（`assemble`）与契约（`validate_result`）完全一样，
所以差异只能来自模型看到的东西不同，**不会**来自我们放宽了什么。

每臂 4 次（`MiniMax-M3` / `thinking: disabled` / `max_completion_tokens=32768`）：

| 臂 | content | json | shape | **accepted** |
|---|---|---|---|---|
| `skeleton_on` | 2 | 1 | 1 | **0** |
| `skeleton_off` | 1 | 2 | 1 | **0** |

#### 结论一：**n=4 下看不出骨架带来的任何差异**

形状类 **1 vs 1**、通过数 **0 vs 0**。而且**「形状类基线是 0」那个老问题依然没解决**——
形状类失败在两臂都出现了（各 1/4，约 25%）。

`skeleton_on` 那一例是 `多出 ['validation']`：模型在 `evaluation` 条目里**自己加了一个字段**。
骨架预填了 `evaluation` 的形状，**但挡不住模型往条目里塞兄弟键**——
装配只覆盖结构位（`orientation` / `direction_id` / `removed_parent`），
**不删模型自己加的字段**，那属于契约该管的，不是装配该管的。

#### 结论二：主要瓶颈不是骨架能解决的东西

两臂的主导失败都是 **content（引文对不上真实文件）** 与 **json（引号转义不配对等）**，
而骨架正对着的是形状类。**它救不了当前最常失败的那两类。**

#### 一次我自己的工具出错，值得记

第一版分类器把 `candidate` 之类放进语义类关键词，
结果 `candidates[0].ablation_checks must hold exactly 2`（一眼就是形状类）
被判成 content，**那一臂的分布是错的**。
已修（形状类判据提到语义类之前）并重算了上表。

> **量错了还给人看，比不量更坏。** 这与「分类器自己错了」在门禁里是同一类问题——
> 工具的错和它要量的东西一样致命。

#### 不下结论的理由

**每臂 4 次太小。** 本项目已经吃过六次小样本的亏（前五次的结论全部被撤回），
所以这里**只报读数**。要真下结论至少要每臂 10 次以上，
而且**必须先解决「引文保真度」**——那是现在的主导失败，骨架对它无能为力。

留档：`evaluations/ab-skeleton.json`

### 🔬 引文保真度分布诊断：**阈值不是瓶颈**（2026-10-04）

按上面的结论调了顺序：先查「重锚定修不动的到底是真幻觉还是我们太严」。
`tools/evidence-fidelity.py`：**一次模型调用，拿到原始结果后离线扫全部阈值**
（深拷贝上各跑一遍 `reanchor_evidence`，互不影响）——所以扫 5 个阈值只花 1 次调用。

采样 3 次，**只有 1 次拿到可解析结果**（另 2 次死在 JSON 引号转义，见下）。
那 1 次的 34 条引文：

| 阈值 | 修正 | 未能重锚 |
|---|---|---|
| 0.90（现行） | 8 | 3 |
| 0.80 | 9 | 2 |
| 0.70 | 8 | 3 |
| **0.60** | **10** | **1** |
| **0.50** | **10** | **1** |

未能重锚那一条的相似度是 **0.438**（灰色地带），**连 0.50 的门槛都归不了位**。

#### 结论一：**放宽阈值最多多救 2 条（8 → 10）**

现行 0.90 放掉 3 条，放宽到 0.60 只多救 **2 条**，
而那 1 条剩下的在 0.5 也救不了（可能是**多处出现**所以「不唯一」而拒绝，
和「根本不存在」是两回事）。

**换句话说：相似度门槛这个杠杆很小。** 值得调，但它不是瓶颈。

#### 结论二：**34 条引文里 23 条本来就是对的**

需要重锚定的只有 11 条（8 修 + 3 修不动）。
**「引文保真度差」这个判断本身可能就不成立**——真实产出的引文大部分是准的。

#### 🔴 真正的瓶颈换人了：3 次采样里 **2 次死在 JSON 引号转义**

就是上一节判定为「按设计不可修」的那个：`\"Windows"` 闭引号漏了转义。
**它才是当前最高频的单一失败原因。**

⚠️ **n=1 的有效样本不足以定论**——这是本项目**第七次**栽在小样本上。
上面的数字只说明「阈值这个杠杆不大」，**不能**说明「引文保真度不是问题」。

留档：`evaluations/evidence-fidelity.json`

### 🔴 端到端 n=8：**A/B 的正面结论被推翻**（2026-10-04 20:55）

不再拆臂，直接加大端到端采样——把当天所有修复（骨架接线 / JSON 容错 / 围栏剥离 /
引号转义提示词 / 归位记账键摘除）**全部装上**，跑 8 次完整流程。

| 类别 | 次数 | 占比 |
|---|---|---|
| **json_syntax** | **4** | **50%** |
| content | 2 | 25% |
| json_strict（重复键，**语法是好的**） | 1 | 12% |
| shape | 1 | 12% |
| **accepted** | **0** | **0%** |

#### 🔴 上一节「A/B 语法失败 0/4」**不可信**

那一节报的是「带上那行 → 语法失败 0/4」。**n=8 之后是 4/8。**
也就是说**那条提示词并没有消除语法失败**，A/B 的正面结果是 n=4 的假象——
**本项目第八次栽在小样本上，而且这次它把一个负面结果翻成了正面。**

那四次的 json 原始判定：`Expecting ',' delimiter`（×3，位置 15180 / 29815 / 18335）、
`Expecting property name enclosed in double quotes`（位置 14672）。
**都不是**「引号转义不配对」那一类——所以那行提示词本来就打错了靶子，
而 n=4 让它看起来像打中了。

#### 那行提示词留不留

**留**，但**不再声称它有效**。理由是它**在原理上无害**（模型本就该做对），
而代价只是一行提示词长度；至于收益——**目前没有任何数据支持**。
不撤销是因为「撤销一条无害提示」也要有数据支撑，**不能因为猜它有用就留着、
因为猜它没用就撤掉**。

#### 顺带：两条没见过的失败

- `Model omitted a user-audited source gap`（重锚定修正 12 处、**未能重锚 38 处**）
- `Empty or oversized text at result.profiles[1].capabilities[0].evidence[1].sha256`

留档：`evaluations/e2e-sample.json`（逐次分类口径与原始判定）

### ✅ 提示词侧预防 JSON 语法失败：A/B 有效，已写进 `PROMPT_INVARIANTS`（2026-10-04）

上一节判定「引号转义不配对不可代码修复」，于是只剩**提示词侧**这条路：
明确告诉模型别在 JSON 字符串值里直接嵌 `\"`。`tools/ab-quote-escape.py` 测它——
**不改产品**，只在拼好的 system 末尾追加或不追加那一行，**两个臂唯一差别就是它**。

#### 🔴 我的判据又把两类失败混成了一类（第三次）

`parse_lenient` 抛错**不等于「语法坏了」**——它也会因为「重复键」「非有限数字」抛，
而那两种情况下 **JSON 语法是好的**、是我们自己的严格检查拒的。

第一版把两者都记成 `FAIL`，于是「4 次里 2 次失败」被读成「提示词没用」——
**而真实情况是那 2 次的语法完全正确**。修正后的分布：

| 臂 | **语法失败** | 重复键（语法是好的） |
|---|---|---|
| **带上那行** | **0 / 4** | 2 / 4 |
| 不带那行 | **3 / 4** | 0 / 4 |

不带时死的那 3 次是 `Extra data` / `Expecting property name enclosed in double quotes` /
`Expecting ',' delimiter`。

#### 结论

**带上那行之后，本样本里一次语法失败都没有。** 而剩下的失败换了一个类别
（重复键——那是我们自己拒的，不是这条提示词的失败）。

⚠️ 三条必须写清的保留：

1. **n=4，本项目第八次小样本。**
2. **机制未被确认**——它治好的三种形状**不全是**「引号转义不配对」，
   所以只能说「这一类语法失败少了」，不能说「它专门修了引号转义」。
3. **它浮出了一个新类别**：重复键 2/4。之前没在这个量级上见过重复键，值得单独盯。

**采信它的理由不是 n=4 的比例，而是「它在原理上无副作用」**：
原本就是模型该做的事，而放错的代价是**整份产出作废**。

#### 落进单一数据源，并登记「由什么强制」

写进 `contract.PROMPT_INVARIANTS`（不是第二份定义），由 `render_invariants()` 渲染进 SYSTEM。
它的「强制」与别的条目不同——**不是契约规则，是后果**，所以对应测试
`test_a_missing_escape_costs_the_whole_response` 守的是**兜底**：
万一模型还是犯了，结果必须**被拒**，而且**不能被猜着修好**
（那正是本项目反复拒绝的「从一堆文本里猜哪段是答案」）。

### 🔬 失败样本抓下来了：**机制仍然不明**（2026-10-05）

按「看原始输出」的纪律把失败样本连位置一起抓下来（`tools/capture-failures.py`，
`evaluations/failure-captures.{json,txt}`）。三次失败的精确读数：

| # | 文档长度 | 错误位置 | **距结尾** | `finish` | completion_tokens |
|---|---|---|---|---|---|
| 1 | 25,018 | 25,015 | **3** | stop | 9,772 |
| 2 | 28,058 | 24,684 | 3,374 | stop | 11,006 |
| 3 | 29,880 | 16,266 | 13,614 | stop | 12,245 |

#### 结论一：**不是 API 长度截断**

三次 `finish_reason` 全是 `stop`，token 也远没到 32768。
样本 1 的错误位置**离结尾只差 3 个字符**，而结尾是 `"}}]}`——
**根对象根本没闭合**：模型**自己以为写完了**。这属于「自截断」，
和「被 max_tokens 截断」是两件事，而后者根本没发生。

#### 🔴 结论二：**「输出太大所以容易坏」这个假设不成立**

| | 长度 |
|---|---|
| **失败**样本 | 25,018 / 28,058 / 29,880 |
| **成功**样本 | 36,915 / 41,265 / 40,849 |

**失败的反而更短。** 若「文档太长 → 嵌套深 → 容易写坏」成立，
41k 那三次该失败、30k 那次该成功。**事实相反。**

> 差点又照着「把单体任务拆成分片」那个方向开干——那正是 CHANGELOG 里
> 反复出现却一直没验证的「任务形态」建议。**数据不支持它**，所以不做。
> **又一次是「先有方案、后找数据」，这次被数据挡住了。**

#### 结论三：失败率本身波动极大

同一配置下：n=8 采样时 4 次语法失败，紧接着 4 次采样**全部解析成功**。
所以 n=8 的「50%」与 n=4 的「0%」**都只是同一个真实比率的两次抽样**，
谁也不能单独当证据。

#### 诚实的现状：**我们还不知道它为什么坏**

三天里「看原始输出」推翻了五次直觉假设（frontmatter 混入、候选不具区分性、
围栏、尾随逗号只 1 处、引号转义），**每一次都改对了东西**。
但 JSON 结构断裂的**机制**至今没有定论——三次样本呈现三种不同形态
（自截断 / 中段结构断 / 中段键名缺失），**不是一个 bug，是一类**。

所以「完美的算法」现在还设计不出来：**机制未知时做的设计，就是猜。**

**能把它挖出来的做法**（成本已量）：抓 **10 个**失败样本的精确窗口
（每个 ±90 字符 + 当时的括号深度与字符串内外状态），约 40 次调用。
判据很明确：若十处**形态一致** → 那是一个可定点修的 bug；
若**形态各异** → 那不是 bug 而是能力问题，该换模型或换任务形态。

`tools/capture-failures.py` 已经能抓，只差把 `--rounds` 提到 40。

### 🔬 留档审计：过期证据怎么办（2026-10-05）

机主问的是「之前无效的数据能不能复用、有问题要不要清除」。**先量了一遍**
（`tools/audit-evidence.py` → `EVIDENCE-AUDIT.txt`）：

| | 份数 | 状态 |
|---|---|---|
| **含模型原话（raw，不过期）** | 6 | `fill-live-{r0,r1,r2,v6,g2}.json`——模型当时真写的东西，是**证据**不是指标 |
| **派生指标（随算法变）** | 51 | 需标取代关系 |
| **没有记录代码版本** | **32 / 57** | ⚠️ 最危险的一档 |

#### 结论：**不删，但要能判断哪份过期**

本项目最忌讳「只留成功那次」，所以**一份都不删**。过期留档真正的危险不是它存在，
而是**它看起来和新的没区别**。

**根治办法不是清理，是给新留档盖戳。** 新增 `tools/_evidence_stamp.py`，
所有写 `evaluations/*.json` 的工具（`e2e-sample` / `capture-failures` /
`evidence-fidelity` / `ab-skeleton` / `ab-quote-escape`）现在都会附带：

```json
"provenance": {
  "generated_at": "…", "git_commit": "8a04e09",
  "git_dirty": true, "algorithm_fingerprint": "45798d2f8161dd42"
}
```

`algorithm_fingerprint` 是**算法层文件内容的联合哈希**——
**算法一改指纹就变**，于是「这份数字量的是哪一版算法」永远查得到，比人记 commit 靠得住。
⚠️ `git_dirty: true` 意味着那份数字带未提交改动、**别人复现不出来**，
可作线索但**不能当引用依据**。

旧留档的取代关系写在 `evaluations/EVIDENCE-INDEX.md`，其中点名了
**五条当天已被推翻的结论**（退化路径 94.3%、frontmatter 54.1%、提示词预防有效、
同域 3.8%、以及 `e2-glm47-audit` 的「尚无通过的方案」）。

> 顺带：给五个工具批量打戳时我写了个**死循环**的修法（`while marker in src`
> 而修完 marker 还在），差点把工作区搞坏——已从 git 恢复并用**括号配对扫描**重做。
> **又是同一个模式：批量改脚本时，先验证再相信。**

### 🎯 机制找到了：**字符串值写到一半被提前闭合**（2026-10-05）

抓满 10 个失败样本后，用 `tools/capture-defects.py` 重抓了**带原文、断点标记、
断点状态**的样本（上一版只存了扁平窗口、没标断点，**那等于抓了等于没抓**）。

#### 四个样本，**同一个机制**

| 样本 | 断点前最后内容 | 断点后 |
|---|---|---|
| r01 | `…critical/warning、h` | `"SKILL.md","quote":…` |
| r02 | `"sha256":"ecba4d3fb131f3eaf9a1c3d2ba` | `"contribution_b":…` |
| r03 | `…expected_loss":"缺「双引擎并存 + ` | `}` |
| r05 | `…success_criterion":"…找到 low 触发原` | `]}` |

**全部是「值写到一半、引号提前闭合」，而且全部断在半个词上。**
这不是「少逗号」「键名写错」——**是模型放弃了一个长值、直接跳到下一个结构**。

#### 🎯 定量结论：`sha256` 段占全文 **12.3%**

| 样本 | 总字符 | evidence | sha 条数 | sha 字符 | 占比 |
|---|---|---|---|---|---|
| r01 | 13,213 | 5 | 16 | 1,216 | 9.2% |
| r02 | 17,917 | 17 | 52 | 3,955 | **22.1%** |
| r03 | 27,414 | 18 | 31 | 2,356 | 8.6% |
| r05 | 24,277 | 20 | 35 | 2,660 | 11.0% |
| **合计** | **82,821** | | **134** | **10,187** | **12.3%** |

**我们正在要求模型逐字回抄 64 位十六进制哈希。** 那是**复制**不是推理，
而复制长 hex 恰好是模型最容易滑的地方（r02 那次就滑成了 24/64）。
**而这个任务根本不该交给模型——本地早就知道每个文件的哈希。**

#### 由此得出的算法方向（待机主定，本轮未实施）

**把 `sha256` 从模型的输出里拿掉，改由本地按 `(parent, path)` 填。**

- 它是**纯复制**，零推理价值，却占 12.3% 的输出
- **不会放松任何校验**：真正有意义的是 `path` 在不在清单里、
  `quote` 是不是原文逐字——**这两条一条都不动**
- 代价：`evidence` 的字段集变了，`RESULT_SCHEMA` 与相关不变量要跟着改

⚠️ 但**先说清楚这只是候选**：机制虽然 4/4 一致，**它仍然是「模型在 3 万字文档里
放弃长值」的能力问题**。拿掉 sha256 能减少一个**已证实的**失败源，
但另外三处断在中文长散文上（`mechanism` / `expected_loss` / `success_criterion`），
**那部分不是复制、拿不掉**。所以预期是**降低发生率，不是根除**。

留档：`evaluations/defect-captures-r*.txt`（原文+断点标记）·
`defect-captures.json`（含 `provenance`）· `copy-load.txt`

### 🔬 机制定案：**模型在 3 万字文档里「漏掉下一个值的起始引号」或「值写到末尾没闭合」**（2026-10-05）

> 本节**更正上一节的读法**。上一节说「不是字符串提前闭合，是少了逗号」——
> **也错了**，而且是被自己写的状态数据纠正的（`字符串内=False`，6/6）。
> 把 token 形态打出来才看清：**`repair()` 在六个样本上改动 0 处**，
> 因为它们根本不是「缺逗号」那一类。

#### 形态 A：漏掉下一个值的起始引号（r01 / r02 / r06）

```
…critical/warning、h"  SKILL.md  ","quote":"def sign_request(…
                    ↑ 闭合了上一值   ↑ 裸词，没有起始引号
```

上一个值的闭引号写完了，**下一个值的开引号忘了写**，`SKILL.md` 成了裸词。
`json` 报 `Expecting ',' delimiter`——**它说的是字面事实（那里确实少个逗号），
但病因不是逗号。**

#### 形态 B：值写到文档末尾、闭引号从未出现（r03 / r05）

`"expected_loss":"缺「双引擎并存 + ]}` —— `json` 报 `Unterminated string`，
**这次是字面准确的**：模型真的没写完。

#### 共同点

**两种都是「在 3 万字结构化输出里丢了自己的位置」**，
而 r02 丢位置的地方正是 **64 位 sha256**（被截到 24 位）。
`repair()` 对六例**全部 0 改动**——因为它们不属于它能修的那两类。

**`sha256` 段占全文 12.3%**（134 条，见 `copy-load.txt`）：
**我们正在要求模型逐字回抄 134 个 64 位十六进制串。**
那是**复制**不是推理，而复制长 hex 恰是最容易丢位置的地方。

#### 为什么两种都不能修

- 形态 A 要在裸词前补一个 `"`——**补在哪就是猜**
- 形态 B 文档真的没写完——**编不出来**

两条都落在这份产品反复拒绝的边界上：**宁可拒，不可猜**。

#### 唯一能走的路：让模型不必复制

把 `sha256` 从模型输出里拿掉、本地按 `(parent, path)` 填。
它占 12.3% 的输出、是纯复制、本地早就有答案，
而**真正的校验（`path` 在不在清单、`quote` 是不是原文逐字）一条都不动**。

⚠️ **预期是降低发生率、不是根除**：形态 B 落在中文长散文上
（`mechanism` / `expected_loss` / `success_criterion`），那不是复制、拿不掉。
**本轮未实施**——改 `RESULT_SCHEMA` 与相关不变量，该由机主点头。

留档：`evaluations/why-unrepaired.txt`（逐样本 token 形态与断点状态）

### ✅ sha256 不再问模型要：本地按 `(parent, path)` 填（2026-10-03）

针对上一节的定案（模型在 3 万字文档里丢位置，r02 就丢在 64 位 sha256 上）做的改动。

#### 做法：**只改「问模型要什么」，不动契约**

`sha256` 在输出里占 **12.3%**（134 条 64 位十六进制），是**纯复制**，
而**本地早就知道每个文件的哈希**。所以：

- 骨架的 evidence 槽**不再有 `sha256`**
- 新增 `skeleton.fill_evidence_hashes()`，按 `(parent, path)` 填真值
- 新增不变量 `no_evidence_sha256`：明确告诉模型**不要写这个字段**
- 装配报告带 `evidence_hashes_filled`，**填了几处如实记账**

#### 为什么这不是放宽校验

**契约一个字没改**——`sha256` 仍然必填、仍然校验与文件一致、`no_extra_fields` 照旧。
变的只是「这个值从哪来」。

而且真正判定「模型是不是在编」的**从来不是 sha256**：
模型**完全可以编一个格式正确的哈希**，所以旧检查从来没有证明力。
起作用的是 **`path` 在不在清单** 与 **`quote` 是不是原文逐字**——那两条一个字符没动。

**填不上的（文件不在清单里）照样会缺 sha256，于是被契约拒**——
不给模型「编一个像模像样的哈希」蒙混过去的机会。
守卫 `test_evidence_sha256_is_filled_locally_and_never_accepted_from_the_model` 钉住这两点。

#### 改动面为零

契约没动 → **17 个测试文件里 104 处 sha256 用例一条都不用改**，
包括那些断言「错误哈希会被拒」的。**这就是先想清楚再动手的收益**：
我一度准备改 `RESULT_SCHEMA`，看清「有 104 处、其中很多是有意义的断言」之后
换成了只改提示层。

#### 预期：**降低发生率，不是根除**

形态 B 落在中文长散文上（`mechanism` / `expected_loss` / `success_criterion`），
那不是复制、拿不掉。真实效果由 `e2e-sample.py` 跑出来，不在这里下结论。

验证：`pytest app/fusion` → **588 passed / 2 skipped / 687 subtests**（零回归）

### 🔴 事故：调试构建**覆盖了已交付的发布包**，把 9222 打进去了（2026-10-02 00:25）


为验「GUI 两跳」，按 `tools/README.md` 的正规做法构建带调试口的版本：

```
npx tauri build --config src-tauri/tauri.local-debug.json
```

它**成功覆盖了已交付的发布包**——同一个
`target/release/bundle/nsis/flashpoint_0.5.0_x64-setup.exe` 路径，
而 `tauri.local-debug.json` 里写的是 `--remote-debugging-port=9222`。

**结果是一份带 CDP 调试口的「发布包」躺在交付目录里。**
任何人从 `target/` 取包，启动后 9222 就能连，本地文件全可读。

已装到 `D:\App\flashpoint` 的那份是好的（在覆盖之前装的、逐位核验过），
所以**对外交付的那份没被污染**；但 `target/` 里当时那份是坏的。

#### 根因：文档写了约束，没有任何东西会拦住你违反它

`tools/README.md` 里写着「发布版绝不能带 CDP 调试口」，
而 `local-debug` 构建与发布构建**共用同一个输出路径，且零防护**。
这与今天那些实验侧的事故完全同族：
**写进文档的约束，必须变成会红的守卫。**

#### 新守卫 `tools/check-release-no-cdp.py`

直接扫产物字节里的 `remote-debugging-port` / `--remote-debugging-` / `--inspect`，
命中即非零退出。**它只认字节，不认「我构建时没开调试」这种口头保证。**
产物不存在时它也不许假装通过。

（写它的时候自己被 Python 的 `SyntaxWarning: invalid escape sequence '\A'`
 报了一次——docstring 里的 `D:\App` 被当成转义序列。顺手确认了它不影响功能。）

#### 恢复后的最终交付物

```
flashpoint_0.5.0_x64-setup.exe
11,297,107 字节
sha256 91b90a0c16a0834482892b110d01e0bee039a307ff17c0f948eba3e827967a01
```

- **已安装的 `flashpoint-shell.exe` 逐字节确认不含 `remote-debugging-port`**
- 静默安装后 sidecar 与构建产物 sha256 逐位相同（`bf716840…`）
- `check-release-no-cdp` exit 0 · `check-sidecar-copies` 三处一致 · 9222 未监听
- 更早作废：6cbb8593… / 55f9526d… / aae5220d… / 263957b7…

> **教训**：`tauri.local-debug.json` 与发布配置共用输出路径这件事，
> 应该在**当初写那个配置文件时**就被挡住，而不是等到有人用它覆盖了发布包才发现。
> 守卫补得再晚，也比不补强。

### 澄清**没有**让模型过度触发第 5 类（2026-10-02 00:20，四轮实测）

刚把澄清合进产品就得验一件事：**它会不会让模型动不动就说「需补足」。**
用产品提示词（已含澄清）跑 4 轮：

| 轮 | 五类分布 | 第 5 类 |
|---|---|---|
| 1 | `beats_A` / `beats_B` / `independent_usable` | ❌ |
| 2 | `beats_A` / `beats_B` / `independent_usable` | ❌ |
| 3 | `beats_A` / `beats_B` / `independent_usable` | ❌ |
| 4 | `beats_A` / `beats_B` / **`needs_ai_fill`** | ✅ 2 条缺口 → 补足 `usable` |

**前 3 轮与基线一字不差。** 也就是说澄清**没有**把模型推向第 5 类，
它只在真的看到方案层面的缺失时才认领——这正是它该起的作用。
合起来看：无澄清时 0/3 轮出现第 5 类；有澄清后 2/5 轮出现。
**从「永不出现」变成「该出现时出现」，而不是「动不动就出现」。**

留档：`fill-live-r0..r3.json`。

#### 顺带：契约在第 3 轮抓到一次**产物路径被截断**

> `Proposed artifact path ends with a dot, which usually means the file name was
> cut short: 'scan_re…'`

这是**防幻觉校验在真实调用上生效**的样子——文件名断在中间，契约直接拒。
它没有被「这只是个路径字符串」说服，也没有为了通过而放宽。
这条路径判据今天已经挡住了不止一次问题了。

### 💡 一条提示词让补足闭环活了——**而且根因比预想的深**（2026-10-10 00:00）

上一节说「模型从不列 `gaps_to_fill` → 补足闭环近乎死代码」。
加一条提示词实验后**推翻了那个说法**，并找到了真正的机制。

#### 提示词补丁

`gaps_to_fill` 的语义在 SYSTEM 里**从未被定义**，而全文的 `missing` 一贯指
**材料/包层面**。补一条：

> `gaps_to_fill` 指**你自己这个方案**里写不出来 / 没有证据支撑 /
> 做不到的具体部分；它**不是**材料的缺口。

**仅在实验进程内 monkeypatch，未改产品。**

| | 基线（无补丁） | 加补丁 |
|---|---|---|
| 五类分布 | `beats_A` / `beats_B` / `independent_usable` | **`beats_both` / `independent_usable` / `needs_ai_fill`** |
| 缺口 | 全空 | **2 条** |
| 风险候选 | 2 | 3 |
| 补足闭环 | **未被触发** | **完整跑通** |

#### 补足闭环的真实行为（审计里最后一条空白）

- 目标候选：**AST 扫描器扩展以检测密钥处理越界**，模型自列 **2 条缺口**
- 缺口 1「AST 节点如何映射到设备密钥的具体安全属性」
  → 用 A 的 `map_sink_to_perm` 机制处理 B 的 `serialization.load_pem_private_key`
- 缺口 2「缺设备密钥生命周期的越界行为定义」
  → 在 A 的 SINKS 表里新增，把 B 的 `pem_path.write_bytes` 映射为 `fs:write`、`crypto:read`
- 补足过契约 **38.2s**，`disposition: usable`、`addressed: 2`、`still_missing: 无`
- **`verified: False`** —— 补足不接受模型自述

**这两条缺口的内容正是机主要的「碰撞」**：A 的 SINKS/sink 映射机制被迁到
B 的密钥操作上，且**具体到函数名**，不是空话。

#### 根因不在提示词，在**契约**

`PROMPT_INVARIANTS.gap_lock_both_directions` 写死了：

> 认领 `needs_ai_fill` → `gaps_to_fill` 必须非空；
> 认领**任何其他类** → `gaps_to_fill` **必须为空**；
> 「Listing gaps while promising value is treated as a contradiction」。

**所以模型不是「不肯列缺口」，而是被契约禁止在认领价值时列缺口。**
补丁的作用是让它**愿意认领第 5 类**；一旦认领，缺口就必须列——
**「不认领第 5 类」和「缺口为空」是同一个开关的两面。**

这个约束有代价：**现实中「总体比 A 好、但某处有缺失」的方案无法表达**。
补丁让模型能如实反映这种状态，但**是否会过度触发第 5 类**，
需要更多轮次才能判断——**这一条留给机主裁决，不在这里下结论。**

#### 补足自述与复评不一致——不是 bug，是两个维度

补足返回 `disposition: usable` / `still_missing: 无`，
而**同一个核对器复评给出 `not_recommended`**。

不矛盾：复评走 `assess_candidate(revised, {})`，第二个参数是**空 profiles**，
它只做**结构核对**，看不到「补足内容是不是真有价值」。
补足是语义层的动作，复评是结构层的判据。
**两者看的不是一回事，所以不必一致。** `verified: False` 已经保证了不背书。

留档：`fill-live-hint.json`。

### 🔴 两个差异很大的 goal，五类分布一模一样——而模型**一次都没列过缺口**（2026-10-01 23:55）

上一节说「换材料也未必能触发第 5 类」，那是推论。这次**直接测**，用同一个合成任务
只换 `goal`：

| | goal1 基线 | goal2 更苛 |
|---|---|---|
| goal | 把证据链用到设备密钥证明 | ……并给出 **Windows 与 Linux 都能直接运行**的实现 |
| 契约 | 第 1 次通过 | **2 次被拒**（引文重锚定修正 5 处、1 处锚不动）+ 第 3 次通过 |
| 五类分布 | `beats_A` / `beats_B` / `independent_usable` | **完全相同** |
| `gaps_to_fill` | 3 个候选全空 | **3 个候选全空** |
| `needs_ai_fill` | `[]` | `[]` |
| 风险候选 | 2 | 3 |

> **goal2 是刻意挑的**：B 包自己就写明「Windows 上 `chmod(0o600)` 后文件仍
> `-rw-r--r--`，**必须用 icacls**」——这是**材料自己声明的做不到的边界**，
> 模型若如实反映，就更可能列缺口、认领第 5 类。它没有。
>
> 风险候选从 2 增到 3，说明**更苛的 goal 确实被感知到了**（模型更谨慎），
> 但它**没有转化成任何缺口声明**。

#### 两个结论

1. **`claimed_class` 不只不携带材料信息，连 goal 都不携带。**
   这比 E3 的结论更强：之前是在**不同任务形态**下测的，现在是在
   **同一个合成任务、只换目标**的情况下测的，五类分布仍然一字不差。

2. **模型几乎不列 `gaps_to_fill` → 第 5 类几乎不会被触发 → 补足闭环近乎死代码。**
   这直接关系到机主定义的第 5 类：「不可用，有缺失，需要 AI 补足」是**一道工序**，
   不是失败——但**模型不列缺口，这道工序就没有输入**。
   整个 `fill.py` + UI 入口 + 契约都在等一个不会来的信号。

   **这不是「还没验到」，而是很可能验不到。** 要么改提示词让模型更愿意列缺口，
   要么承认在当前模型下这个功能不会被触发。**这是产品决策，不是实验问题。**

> 顺带：goal2 的前两次都被契约拒绝，理由都是「引文重锚定修正 5 处、1 处锚不动」。
> **契约判的是对的**——那处引文既不在模型声明的行号区间内，也找不到精确匹配。
> 这正是「不靠放宽校验通过任何测试」的纪律在真实调用上生效的样子。

留档：`fill-live.json`（goal1）与 `fill-live-g2.json`（goal2）。

### 五类认领与火花读数：**第一次有真实数据**（2026-10-01 23:46）

`e2-glm47-audit.json` 的 `conclusion_so_far.not_yet_done` 记着三条空白：
五类实际分布、火花读数实际风险数、**补足闭环真实行为**。本次补上前两条。

真实调用：`glm-4.7`、`thinking=disabled`、`ast-static-scan-arch × device-key-attestation`，
**第 1 次就通过契约**（112s）。

#### 五类实际分布

| 五类 | 含义 | 本轮 |
|---|---|---|
| `beats_A` | 比 A 好 | 1 |
| `beats_B` | 比 B 好 | 1 |
| `independent_usable` | 与 A、B 无关但可用 | 1 |
| `beats_both` | 比 A 和 B 都好 | **0** |
| `needs_ai_fill` | 不可用、有缺失、需 AI 补足 | **0** |

**模型一次都没认领第 4 类与第 5 类。** 这与 E3 的发现一致：
`claimed_class` **不携带材料信息**（两对完全不同的材料，五类分布一模一样），
所以**换材料也未必能触发第 5 类**。

#### 火花读数的实际风险

3 个候选里 **2 个被标记** `way_of_working_evidence_unattested_a`：
「声明借了 A 的做法，但给出的证据行在能力层没有结构指纹」。

而风险说明自己就带着保留：*「证据行没命中只代表本层没留下指纹，**不代表该声明不成立***」。
`verified = False`，理由是「未运行任何对照实验；认领的类别一律未经证实」。

**这是产品哲学第一次在真实数据上露出来**：模型认了什么不算数；
能力层没核到也不等于它在说谎——两边都如实说。

#### 补足闭环：**仍然没有真实数据**（不粉饰）

本轮**没有任何候选带 `gaps_to_fill`**，所以补足闭环**未被触发**——
第 5 类是模型自己认领的，它没认领，闭环就没有输入。

**不能说「闭环已验证」。** 要触发它得先让模型认领第 5 类，
而 E3 已证明换材料不保证换出不同的五类分布。**这一条继续挂着。**

#### 顺带修的两个自己的错

1. 一次 **112 秒的成功调用因为后面一个 KeyError 全丢了**——留档写在流程末尾。
   已改成**先落盘再继续**：只留成功那次却没留档，等于伪造过程。
2. 返回结构是 `{'spark':…, 'result':…}`：`claimed_class` 在 `spark.candidates`，
   原始字段在 `result.candidates`，**两个来源不能混用**。我连踩两次。

留档：`app/fusion/evaluations/fill-live.json`；工具：`tools/fill-live.py`。

### 口径改成「分母不足就说测不出来」——**然后又一次出现相反数字，所以停手**（2026-10-01 深夜）

把新颖性从「比率」改成：**分母不足直接返回 `None`（不可测），不给数字**，
并把**绝对计数**（新造了几个标识符）作为主指标——计数没有分母问题。
`MIN_DENOMINATOR = 8` 是量出来的（分母<8 标准差 26.5% vs 分母≥8 的 15.2%），
守卫钉住它不许被随手调小来「让数据变好看」。

新口径下（三个臂都 n=8，16 个方向，可测率 69%/69%/62%）：

| 臂 | 可测 | 新颖 v2 | 落地 v2 | 既新又落地 |
|---|---|---|---|---|
| `b_only` | 11/16 | 22% | 78% | **0%** |
| `both_bridge` | 11/16 | **33%** | 77% | **100%** |
| `failures` | 10/16 | 22% | 75% | 0% |

**`both_bridge` 100% vs `b_only` 0%——这是今天第四个方向相反的数字。**

> **所以这里停手，不再加样本。**
> 今天在同一个问题上先后得到过：融合落后单包 → 失效面能翻倍 → 两者持平 →
> 双包全面更好。**四个结论里至少三个是 n=3 或 n=11 的噪声**，
> 而每次我都把它写进了结论文档。
>
> **最终的诚实结论只有一句：在当前任务形态与评分口径下，
> 「单包 vs 双包+桥接」无法可靠区分。**
> 不是「打平」，不是「双包更好」，是**测不出来**——
> 而「测不出来」本身就是一个需要如实上报的结果，不是失败。
>
> 要真正分辨，需要的是**更稳定的任务形态**（把方向级方差从 27–50% 降下来），
> 而不是在同一个高方差任务上堆次数。今天为此花了约 45 次调用，
> 得到的净结论是「测不出差异」——**这个交换比很差，不该再来一次。**

### 方差的来源查清了：**一半在评分器，不在模型**（2026-10-01 深夜 · 零成本）

在换任务形态之前先诊断方差来自哪里——用已有留档就能算，**零成本**。
按每个方向的标识符数（新颖率的分母）分组：

| 分组 | n | 均值 | **标准差** | 极差 |
|---|---|---|---|---|
| 分母 < 8（不足信） | 16 | 25% | **26.5%** | 100% |
| 分母 ≥ 8（可信） | 32 | 26% | **15.2%** | 58% |

**分母够大时标准差只有一半。** 所以方差不全是模型抖，
**一半来自「用几个标识符除以几个」这种小分母比率**。
这意味着：**不必换任务形态**，改评分口径/要求更详细的机制描述就能降方差。

**但换口径之后，结论也跟着变了**（只用分母≥8 的可信方向）：

| 臂 | n | 新颖率 | 标准差 | 落地 v2 |
|---|---|---|---|---|
| `b_only` | 11 | 22% | 19.1% | **83%** |
| `both_bridge` | 11 | **33%** | 13.4% | 75% |
| `failures` | 10 | 22% | **10.6%** | 67% |

**而运行中位数口径（n=8，不做分母过滤）给的是 29% vs 29% —— 打平。**

> **两个口径给出不同答案，这本身就是「无法区分」的证据。**
>
> - 运行中位数：反映「典型一次调用」，无选择偏差，但含小分母噪声；
> - 可信分母方向中位数：噪声小，但**过滤本身引入选择偏差**
>   （机制写得详细的产出被留下，简短的被丢掉）。
>
> 诚实结论：**「单包 vs 双包+桥接」在现有数据下无法可靠区分**，
> 而不是「打平」或「双包更好」。要真正分辨，需要的是**更稳定的评分口径**
> （例如按绝对计数而非比率），而不是再堆调用次数。
>
> `failures` 在两种口径下都是 22%（最低或并列最低），
> 加上它 8 次从未归零——**它的价值可能只在「下限」，不在中位数**，
> 而这一点 n=8 也不够硬。

### 域4 收口：n=8 样本量对等，**单包与双包+桥接无法区分**（2026-10-01 深夜 · 最终）

把 `b_only` 也放大到 8 次，三个臂**样本量完全对等**（各 16 个方向 / 8 次调用）：

| 臂 | n | 新颖 v2 | 落地 v2 | 既新又落地 | 极差 | 逐次新颖率 |
|---|---|---|---|---|---|---|
| `b_only`（单包） | 8 | 29% | 78% | 100% | **50%** | 0/5/24/28/38/39/44/50 |
| `both_bridge`（双包+桥接） | 8 | **29%** | 77% | 100% | 39% | 0/6/11/22/29/36/37/39 |
| `failures`（+失效面） | 8 | 22% | 75% | 100% | **27%** | 16/18/18/22/25/26/40/43 |

**最终结论（三条，都只说数据支持得住的）**：

1. **单包与「双包全文 + 桥接条件」在 n=8 下无法区分**（29% vs 29%，78% vs 77%）。
   此前「融合形态全面落后单包」是 n=3 的产物，**已撤回**。
2. **机制级失效面没有提高中位数**（22%，略低于另两者，但差距小于噪声量级）。
   此前说它「让新颖率翻倍」也是 n=3 的产物，**已撤回**。
3. **但它把最差情况抬起来了**：`failures` 的 8 次**最低 16%、从未归零**，
   而 `b_only` 与 `both_bridge` 各有一次掉到 **0%**（= 全部照抄或全部空谈）。

> 第 3 条是**可靠性差异，不是峰值差异**——而它可能比峰值更接近产品要的「好用的、
> 有价值的、高效的」：一次完全落空的产出对用户毫无价值，哪怕平均分不低。
> **但 n=8 下「0 次归零 vs 1 次归零」差一个样本，统计上不够硬**，
> 只能说「值得继续测」，不能说「已证实」。

**这三轮撤回必须一起记住**：同一个问题（失效面有没有用）我在 n=3 上先后得出过
「有效」与「无效」两个相反结论，第二次还是在我自己已经写下「这个差距不牢固」之后。
**n=3 配 n=3、臂间差 2 个点、同臂极差 27–39 个点——这样的对比根本不该被写进结论。**
工具已强制输出运行间极差，就是为了不让下一次再犯。

**仍然悬着的**：
- 三臂极差都在 27–50%，说明**这个任务形态的方差本身很大**，继续在同一形态上加样本
  收益递减。要提高分辨力得换更稳定的任务，而不是加次数。
- `fusion` / `fusion_open` / `pairing` / `concatenation` / `a_only` / `model_only` 仍只有 n=3。

### ⚠️🔴 放大到 n=8 后**撤回上一节**：「失效面有效」是 n=3 的噪声假象

上一节报「失效面让新颖率 10%→21%、既新又落地 0%→50%」，并据此说解释 C 得到支持。
**放大到每臂 8 次后，这个结论不成立。** 两个臂唯一差别仍是那 214 字符：

| 臂 | n | 新颖率（按运行中位） | 逐次 | 极差 |
|---|---|---|---|---|
| `both_bridge`（无失效面） | 8 | **25.5%** | 0 / 6 / 11 / 22 / 29 / 36 / 37 / 39% | 39% |
| `failures`（有失效面） | 8 | **23.5%** | 16 / 18 / 18 / 22 / 25 / 26 / 40 / 43% | 27% |

**两者没有差别**。n=3 时 `both_bridge` 恰好抽到 10/11/14% 三次低值，
`failures` 恰好抽到 17/4/22%——**中位数差是抽签抽出来的，不是效应**。

> **这是同一个错误犯第二次**：上一轮我已经因为 n=3 说过「这个差距不牢固」，
> 却仍然把它写成了「解释 C 得到支持」。**说了「不牢固」还照样下结论，
> 等于没说不牢固。** n=3 配 n=3，臂间中位数差 11 个点，
> 而**同一臂自己的运行间极差就有 27–39 个点**——差值完全落在噪声里。
>
> **教训：比较臂之前先看同一个臂自己的极差。极差比臂间差大，
> 就说明这个任务形态的方差淹没了效应，任何 n=3 的对比都不该被写进结论。**

### 但也撤回了一条负面结论：**「两份全文 + 桥接」并没有被单包甩开**

`both_bridge` 在 n=8 下是 **25.5% 新颖 / 77% 落地 / 100% 既新又落地**，
与 `b_only`（n=3，29% / 71% / 100%）**基本持平**。

所以域4 那句「四种融合形态没有一个超过单包 `b_only`」——
**至少对 `both_bridge` 这条不成立**，而它当初的 0% 也是 n=3 的产物。

**但也不能就此说「融合追平单包」**：`b_only` 只有 n=3，
而它的臂间极差也是 11 个点。**公平结论需要把 `b_only` 也放大到 8 次。**

**目前能说的只有**：
1. 失效面**没有**可测出的额外价值（这一条现在 n=8 了，可以下）。
2. `both_bridge` 明显好过 `fusion_open`（6%）/ `pairing`（16%）/ `concatenation`（0%）——
   这几个臂虽然也是 n=3，但差距（6% vs 25.5%）远大于噪声量级。
3. **`b_only` 与 `both_bridge` 谁更好，目前无法判断**——这是最需要补样本的一处。

### 路 A 第一步（n=3 版，已被上面推翻，保留作为过程记录）

按 41 号简报的路 A 走：把 `bridge_failures()` 的**机制级失效面**接进实验材料，
加一个对照臂 `failures`。它与 `both_bridge` 的**唯一**区别是末尾多 214 字符
（「B 的场景 `Windows`：A 的 3 条硬性约束里一次都没被提到」），
前面 14943 字符**逐字相同**——这是全套实验里最干净的单变量。

| 臂 | 材料 | 新颖 v2 | 落地 v2 | 既新又落地 |
|---|---|---|---|---|
| `b_only` | B 全文 | 29% | 71% | **100%** |
| **`failures`** | 两份全文 + 桥接 + **失效面** | **21%** | 78% | **50%** |
| `both_bridge` | 两份全文 + 桥接（**只差那 214 字符**） | 10% | 85% | 0% |
| `pairing` | 机制配对不给结论 | 16% | 80% | 0% |

**只因为多给了这一条「可核的结构事实」，新颖率从 10% 翻到 21%，
「既新又落地」从 0% 变成 50%。**

失效面本身是**纯本地确定性计算、零模型调用**——符合产品既定的架构
（本地只做算法，模型调用显式可选）。它**不判断两个包该不该融合**，
只如实列出「A 的哪条约束没提到 B 的哪个环境场景」，
`semantic_verified` 恒为 false。

> **所以简报里的解释 C（桥接算子太弱）得到支持。**
> 但要如实说清两点：
> 1. **融合仍未超过单包**（50% vs 100%），只是差距从「0 vs 100」缩到「50 vs 100」。
> 2. n=3，且 `failures` 三次的新颖率是 25% / 4% / 22%（中位 21%）——**方差很大**，
>    10% → 21% 这个差距在 3 次样本上**不牢固**。要下结论该放大到每臂 8 次。

### 🔴 `glm-5.3` 接不上：不是我们把上限设小了，是**任务规模与它的思考强度不匹配**（2026-10-02 22:40）

机主给了 GLM Coding Plan 的官方 key，**换成对的端点后 `glm-5.3` 接通了**
（`https://open.bigmodel.cn/api/coding/paas/v4`，用通用端点会报「余额不足」，
而账号余额没问题——**这条错误信息误导性极强**，已作为独立选项进厂商目录）。

然后它**六次全部失败**，逐层排查如下。

#### 第一层：两个硬上限同时挡在门外

| max_tokens | 结果 |
|---|---|
| 8192（默认） | 截断 |
| 24576 | `finish_reason='length'`，**`reasoning_tokens=17271`**（独吃 70% 预算），content 15457 字符没写完 |
| 32768 | 300 秒超时 |

`thinking_option('low')` 产出的形状经核对是对的
（`{'type':'enabled','effort':'low'}`，正是当初真机试出来能过 glm-5.x 校验的那个），
所以**不是参数形状问题**。

于是把 `MAX_TOKENS_MAX` 32768 → **65536**、`TIMEOUT_MAX` 300 → **600**
（收敛成两个具名常量，避免以后再在三处漂移；边界已验：65536 接受、65537 拒绝）。
**契约的 18 条不变量一条没动，校验器一条没松**——这是补上从未验证过的假设，
不是为通过而放宽。

#### 第二层：放宽之后仍然失败（6 次全部超时）

65536 预算 + 600 秒仍然超时。**所以问题不在上限。**

**真正的结论**：`glm-5.3` 的思考消耗与我们的任务规模**不匹配**。
`prompt_tokens=9204`（SYSTEM 17860 字符），构成是不变量 33% / 结果 schema 35% /
其余固定说明 32%，**很均衡**——所以**压缩 prompt 最多省一千多 token，
帮不了 17k–30k 推理的忙**。

> **这一条纠正了我先前的判断**：我原以为「SYSTEM 太长是主因」，
> 拆开看不是。它是**成本与稳定性问题**，不是「让强模型跑通」的杠杆。
> **微调省的是钱和稳定性，不是让 glm-5.3 跑通。**

#### 对产品的实际含义

**这个任务形态不适合强思考型模型**。它的强项是 coding，
而我们让它产出一份 4000+ token 的、18 条不变量约束的结构化 JSON 方案——
推理链会膨胀到把整个输出预算吃光。

**所以「换更强的模型」不是本项目当前的出路**，`glm-4.7` 两次就过。
真要接 glm-5.3，得先**简化任务形态**（那会改变产品，不是工程量问题）。

上限的放宽**仍然保留**——它揭穿了一件事：
32768/300 是照着 `glm-4.7` 定的，它两次就过、从未顶到过，
于是那两个数字在无意中成了「接入强模型的隐形天花板」，而界面上一个入口都没有。
上限应当按「当前可用模型里最费的那个」定，**并暴露给用户**（默认仍保持 8192，
本地小模型上纯属浪费）。

留档：`fill-live-g53b.json`（六次截断）、`fill-live-g53fix.json`（六次超时）。

### ⚠️ 第十四次「看起来做了其实没有」：偏差在**测量工具**里

重评时发现 `failures` 的「既新又落地」是 100%，逐条核对后发现
6 个方向里只有 3 个达标——**真实中位数是 50%，不是 100%**。

根因：三个分析工具的中位数都写成 `xs[len(xs)//2]`，对**偶数**长度那是排好序后的
第 4 个（0 基），即**偏大的那个**。6 个里 3 个达标时报 50%… 不，是报 **100%**。

**这类偏差最难自己发现**——被测对象没问题，表里也看不出任何异常，
所有数字只是集体偏乐观。已把中位数抽成 `median()`（偶数取中间两个的平均）
并加了守卫，覆盖三个工具；`e3-analyze.py` 的中位数原本是内联的，也一并抽出。

**本节前面所有「中位数」都受这个偏差影响**，`failures` 那张表是修正后的。

### 域4 收口：换尺子零成本重评，**新颖性这一列本来就不成立**（2026-10-01 深夜）

原始产出全都留在留档里，所以换评分口径**不需要重跑实验**（与 `e3-rescore.py`
换语料同理）：`tools/e3-rescore-product.py`，**零调用**重算全部四份留档。

#### 先说那个 v1/v2 完全相同 —— 它暴露的是我自己的设计错误

我以为第一版把方向**标题**也算进了标识符，所以「只看机制文本」就能修掉命名偏差。
**重算发现 v1 与 v2 的新颖率一格不差**——因为第一版本来就没用标题。

#### 追下去才发现真因是**分母太小**

我先猜是「机制描述用中文还是英文」，实测否掉了：

| 方向 | 标识符数 | 新颖率 | 中文占比 |
|---|---|---|---|
| `constraint_based_api_correction` | **3** | **100%** | 33% |
| `permission_downgrade_transparency` | **5** | **0%** | 32% |

两个都是小分母，结论却相反。`novel_ratio = 新数 / 总数`，**分母 3~5 时比率极不稳定**——
所以**新颖率在方向级别根本不可信**，与语言无关（语言只影响分母大小，不影响判据）。

**这就是域4 表格里那一列不该被直接采信的原因**，也和「命名语言影响 5 倍」那个
观察不矛盾：模型用中文写机制 → 标识符少 → 分母小 → 比率乱跳。

#### 加上分母门槛后，结论反而更稳

**只看标识符数 ≥8 的方向**（可信样本）：

| 臂 | 每方向标识符数 | 可信分母上的新颖率 | 落地 v2（可核验） |
|---|---|---|---|
| `model_only` | 5,4,3,5,2,2 | 样本不足 | —（无材料） |
| `a_only` | 6,6,3,7,7,7 | 样本不足 | 80% |
| **`b_only`** | 10,9,11,8,11,5 | **36%（n=5）** | **75%** |
| `concatenation` | 10,7,13,6,14,7 | 0%（n=3） | 81% |
| `fusion` | 0,3,5,0,3,5,0,3,5 | **样本不足** | 17% |
| `fusion_open` | 7,5,13,8,9,0 | 0%（n=3） | 77% |
| `both_bridge` | 14,9,10,7,10,7 | 10%（n=4） | 90% |
| `pairing` | 11,5,13,7,13,3 | 18%（n=3） | 83% |

> **`b_only` 是唯一「高借用 + 高新颖」同时成立的臂**（36% / 75%），
> 而且这次是在**可信分母**上测的，不是靠小样本撑起来的。
> `fusion` 臂那一列**样本完全不足**（机制文本标识符只有 0~5 个），
> 之前报它的 29%/33% 属于不可用数字——**撤回**。
>
> **可靠的只有两列**：落地 v2（在母包原文里逐条可核，编造核不到）
> 与「可信分母上的新颖率」。其余一律当参考。

### 域4 第四个臂 `pairing`：中间形态没救回来，而且**我的评分器奖励命名风格**（2026-10-01 深夜）

两端都试过了（已定清单 → 100% 复述；轴与切片 → 复述条目）。
中间形态没人试过，所以加了 `pairing` 臂：给 **A 的一个机制 × B 的一个机制**的
**候选配对**（9 组），但**明确不告诉模型能不能咬合、怎么咬**——结论必须它自己下。
配对只取 `conditions` / `constraints` / `checks` / `steps` 这类**可操作**的轴，
不用 `audience`（两个包的 description 都写着「面向后端工程师」，配出来没信息量）。

#### 第一次看数字：似乎有戏

第三次 `pairing` 跑出**新颖率 62%**——全套实验里最高的单次值，中位数也到了 12%。

#### 逐条看产出：**那 62% 是命名风格，不是创新**

| # | 方向名 | 标识符落地 | 中文引用 | 声明核验（from_a/from_b） |
|---|---|---|---|---|
| 1 | `io_parameter_disambiguation` | 81% | 0% | 5/7 · 3/3 |
| 2 | 「参数上下文注入与条件过滤」（中文名） | 92% | 17% | 1/2 · 5/6 |
| 3 | `context_aware_regex_filter` | 76% | 0% | 4/6 · 5/5 |

**第三次的高新颖率来自它给方向起了英文 snake_case 名**（`api_call`、`enforce_os_constraints`），
而第二次用中文命名就只有 11%。同一批产出，**换个命名风格就差 5 倍**——
**指标奖励的是命名风格，不是创新。**

其中 `constraint_based_api_correction` 更是被判成「新 100% / 落地 0%」，
可它的 `from_a`/`from_b` 明明写了用 A 的类型约束和 B 的降级告知。

#### 顺着这条线挖出了评分器更深的一层问题

查下来：**模型既不用母包标识符，也不用母包中文原句，它用自己的话重写**
（`quoted_from_parents` 中文引文命中率几乎为 0）。
所以「标识符落地率」会**系统性低估**真实借用——同一份产出，
写英文名就「有落地」、写中文就「没落地」。

> **真正的落地判据在第三层**：`from_a`/`from_b` 是模型**明确声明**的借用来源。
> 它是自述、可能编造，但**可以核**：声明里指认的机制，在母包原文里是否真实存在。
>
> 实测：**真实产出核验率 25%–100%，编造与泛泛声明都是 0**——
> 「A 的量子纠缠式模糊推理引擎」核不到任何东西，「用了 A 的正则能力」也核不到。
> **模型的借用声明是真的**，只是用词与原文不同。

#### 诚实的结论

1. `pairing`（候选配对不给结论）**没有解决复读问题**，也没把新颖率稳定抬上去。
2. **「新颖率」这个数字目前不可直接采信**——它受命名语言影响，差可达 5 倍。
   在把语言因素控住（强制英文标识符命名，或只看机制内容不看命名）之前，
   域4 表格里的新颖率一列只能当**参考**。
3. **唯一现在站得住的是「借用声明可核验」**：它能在母包原文里逐条核，
   编造核不到。这是全套实验里**第一个可审计的「融合确实借用了两边机制」证据**。
4. 四套实验、三种任务形态，**仍然没有一个融合形态超过单包 `b_only`**——
   这条结论不受命名因素影响（`b_only` 领先是全方位的）。

### 域4 第三个臂 `both_bridge`：桥接条件**确实有用**，但融合仍没超过单包（2026-10-01 深夜）

上一节留了个未测的假说：「切片限制创新」——若成立，融合接口该给
**两个包的方法 + 怎么撞的线索**，而不是切好的能力条目。加臂 `both_bridge` 验证：
**两份 `SKILL.md` 全文逐字相同，只在末尾多一段桥接条件**
（共享轴 / 独占轴 / 跨域落点 surfaces），并在末尾写明「请自己找落点，不要挑现成的」。

#### 单变量对比：桥接条件有真实效果

| 指标 | `concatenation`（无桥接） | `both_bridge`（有桥接） | 差 |
|---|---|---|---|
| 新颖率 | 0% | **12%** | **+12%** |
| 落地率 | 100% | 88% | −12% |
| 产物清单 | 50% | **100%** | **+50%** |
| 既新又落地 | 0% | 0% | 0 |

**产物清单从 50% 提到 100%**，新颖率从 0 抬到 12%——桥接线索是有用的，
不是装饰。这是全套实验里唯一一个**真正的单变量对照**：
两份正文逐字相同，只有桥接条件不同，所以差异只能归因于桥接条件。

#### 假说「切片限制创新」：**方向支持，但差距不大**

| 臂 | 材料形态 | 新颖率（三次） | 落地率 |
|---|---|---|---|
| `fusion_open` | 切好的能力条目 + 桥接 | 6%（17/0/6） | 83% |
| `both_bridge` | 两份全文 + 桥接 | 12%（20/12/5） | 88% |

全文的新颖率是切片的两倍，**方向符合预期**。但 n=3、方差也大
（20/12/5），**这个差距还不足以支撑结论**——只能说「值得继续测」，不能说「已证实」。

#### 最刺眼的一张总表

| 臂 | 材料 | 新颖率 | 落地率 | 产物清单 | 既新又落地 |
|---|---|---|---|---|---|
| `model_only` | 无 | 90% | 10% | 0% | 0% |
| `a_only` | A 全文 | 0% | 100% | 100% | 0% |
| **`b_only`** | **B 全文** | **28%** | **72%** | 50% | **50%** |
| `concatenation` | A+B 全文 | 0% | 100% | 50% | 0% |
| `fusion` | 已定方向清单 | 29% | 38% | 0% | 33%（**但 100% 复述**） |
| `fusion_open` | 能力条目 + 桥接 | 6% | 83% | 100% | 0% |
| `both_bridge` | 两份全文 + 桥接 | 12% | 88% | 100% | 0% |

> **四种融合形态（清单 / 能力条目 / 两份全文 / 全文+桥接）没有一个超过单包 `b_only`。**
> 而 `model_only` 是 90% 新颖 / 10% 落地——**全是新东西、脚下没地**；
> `a_only`/`concatenation` 是 0% 新颖 / 100% 落地——**全是母包的东西、没有新东西**。
>
> **在「让模型设计一个新 Skill」这个任务上，材料注入越少、越聚焦，
> 产出的「既新又落地」反而越高。** 这与域1、域3 的负面结论方向一致，
> 至此四套实验、三种任务形态都指向同一件事。
>
> **但必须说清边界**：这是「材料注入方式」这一个维度的结果。
> 它**不能**推出「融合这个产品方向不成立」——真正决定成败的可能是
> **桥接机制本身**（目前只是 `structural_overlap=0.5` 与几条 surfaces，
> 远不足以让模型找到真正能咬合的落点）。**桥接算子本身还没有被验证过。**

### 域4 追加臂：开放碰撞接口**确实消除了复读**，但新颖率没跟上（2026-10-01 深夜）

上一节那个发现（`fusion` 臂 100% 复述材料）指向一个具体的设计问题：
**产物是「已定方向清单」，那是封闭清单，不是抽卡。** 于是加一个对照臂
`fusion_open`：材料换成**能力轴 + 桥接条件**，明确不给方向。

材料全部来自产品**已有**的计算（`capability` 的 A/B 按轴机制、`bridge` 的
共享轴/独占轴/跨域落点 surfaces），**没有新增任何启发式**，只是换个渲染形状。

#### 复读确实消失了

| 材料形态 | 方向数 | 互不相同的方向 | **回声率** |
|---|---|---|---|
| `fusion`（已定方向清单） | 9 | 6 | **100%** |
| `fusion_open`（开放接口） | 6 | **6（全部不同）** | **0%** |

方向名字的质地也变了。`fusion` 给的是「引入降级告知的AST静态扫描」——复述材料里的方向。
`fusion_open` 给的是 `ast_scanned_platform_hardening`、
**「双引擎敏感路径识别与Windows权限收紧」**（A 的双引擎 + B 的 icacls 权限，
这才是真正的跨包碰撞）、`degradation_channel_truth_notice`。

**产物清单也从 0% 变成 100%**——开放接口给的是带引文的具体机制，模型拿它就能写出具体文件名。

#### 但新颖率没跟上（这是必须一起说的一半）

| 臂 | 新颖率 | 落地率 | 产物清单 | 既新又落地 |
|---|---|---|---|---|
| `fusion`（清单） | 29% | 38% | 0% | 33% |
| `fusion_open`（接口） | 6%（17/0/6） | **83%** | **100%** | 0% |
| `b_only`（单包全文） | **28%** | 72% | 50% | **50%** |

`fusion_open` 的画像是**高落地、零新颖**——模型改成了**复述能力条目**
（材料里给的是 `icacls`、`platform.system()`、`read_text` 这些现成标识符，
落地率自然高；新造标识符很少）。**它只是换了种方式复读。**

> **诚实的结论，不是「开放接口更好」**：
> 材料形态决定的是**复读什么**，不是**是否产生新东西**。
> 四套实验里新颖率与落地率同时都不错的，只有 `b_only`（28% / 72% / 50%）。
>
> **一个新的假说（未测）**：切片可能反而限制创新。`b_only` 拿到的是**整个包**，
> 能看到全貌，所以造得出整合性命名；`fusion_open` 拿到的是切好的条目，
> 只能在条目层面组合。**如果这个假说成立，融合接口就不该是「切好的能力条目」，
> 而该是「两个包的方法 + 怎么撞的线索」**——下一步该跑的是
> `both_full + bridge`（两份 SKILL.md 全文 + 桥接条件），
> 它与 `concatenation` 的唯一区别就是多了桥接条件。
> **这个假说现在只是假说，没有数据。**

### 🔴 E3 域4（产物侧）：`fusion` 臂在**复述材料**——这不是负面结论，是产品设计缺陷（2026-10-01 夜）

前三套测的都是「把材料喂给模型写检查器」，那是**中间产物**。域4 直接问机主真正在意的：
**两个毫不相关的 Skill 撞出来的新 Skill，到底新不新。** 15 次真实调用，每臂 3 次。

| 臂 | 方向 | 新颖率 | 落地率 | 产物清单 | 既新又落地 |
|---|---|---|---|---|---|
| `model_only` | 2 | 90% | 10% | 0% | 0% |
| `a_only` | 2 | 0% | **100%** | **100%** | 0% |
| `b_only` | 2 | 28% | 72% | 50% | **50%** |
| `concatenation` | 2 | 0% | 100% | 50% | 0% |
| `fusion` | **3** | 29% | 38% | 0% | 33% |

只看这张表，`fusion` 排第二、看起来「融合有价值」。**但这个解读是错的。**

### 决定性证据：fusion 臂 9 个方向，**9 个（100%）**与给定材料完全重合

| 臂 | 方向数 | 与融合材料标题重合 |
|---|---|---|
| **`fusion`** | 9 | **9（100%）** |
| 其余四臂 | 各 6 | 0（0%） |

三份 `fusion` 产出互不相同（sha256 不同），但**方向标题每次都是材料里那三个**
（「引入降级告知的AST静态扫描」「基于证据链的设备密钥鉴权校验」「设备密钥实现代码的静态
安全证据链提取」）。`b_only` 每次方向都不一样（TPM 封印 → 请求指纹绑定 → 请求级沙箱）。

**所以 `fusion` 臂没有在做融合，它在当复读机。** 它拿到一份「已经定好的三个方向」，
只能复述；而 `a_only`/`b_only` 拿到的是「一个包的方法」，可以自由迁移创造。

> **这是四套实验里第一次拿到机制性解释，而不只是负面数字。**
> 机主要的是「像抽卡一样，两个毫不相关的 Skill 撞出新 Skill」——
> 而当前产品产出的是 `candidates` 三个**已定方向**，那是**封闭清单**，不是抽卡。
> 模型只能三选一（而且它确实三选一了，100% 命中）。
>
> **结论从「融合没用」变成「我们的融合产物形态本身就是缺陷」**：
> 要做抽卡，产物就不能是定好的方向清单，而应当是**开放碰撞的接口**
> （给能力轴与桥接条件，让模型自己找落点），或者干脆让用户来抽。

### 评分器自己也差点骗了我

第一版评分器给 `fusion` 打了 33% 的「既新又落地」——看着是五臂第二名。
原因是它只量「相对母包新不新」，**没说「不是材料复读」**。
于是加了 `echo_ratio()`（产物标题与材料标题的重合/子串判据）与两条守卫，
并把这一列直接印进分析工具。现在一眼能看出 100% / 0%。

### 评分器第一版也是错的（记下来，因为它「看起来在正常工作」）

原本用字符二元组 Jaccard 算新颖性，实测：

| 样本 | `1 - 相似度` |
|---|---|
| 真实融合产物 | 0.943 / 0.947 / 0.945 |
| 直接照抄母包一节 | 0.814 |
| 一句空话 | **0.998 ← 最高** |

长文本的二元组交集被稀释，产物对母包的相似度只有 0.05，**比两个母包之间的 0.22 还低**，
于是 `1 - 相似度` 恒等于 1——**这个指标把空话排在最「新颖」的位置**。
换成**标识符归属**（机制里的标识符有多少来自母包、多少是新的）后分得很开：

| 类别 | 新颖 | 母包落地 | 具体性 |
|---|---|---|---|
| 真实融合方向 1/2/3 | 33% / 33% / 44% | 67% / 67% / 56% | +3.7~+4.6 |
| 照抄母包一节 | 0% | **100%** | +8.7 |
| 换皮母包（只改中文动词） | 0% | **100%** | +8.7 |
| 典型空话 | 0%（0 个标识符） | 0% | **−19.1** |

**这套实验的可测性是零调用验证的**：用仓库里现成的材料（真实融合产物 + 母包原文 +
空话 + 换皮文本）先证明尺子准，再拿尺子量——域3 用 15 次真调用买来的教训。

### 今天第十一次「看起来做了其实没有」

| # | 做法 | 真相 |
|---|---|---|
| 9 | 守卫「每个变体有一行不在反例里」 | **必要不充分条件**，给假绿灯 |
| 10 | 续跑不校验语料，换语料重跑**一次调用都没发** | 输出「一切符合预期」，实际是旧语料的样本 |
| 11 | 评分器只量「相对母包新不新」 | 漏了「是不是材料复读」——差点把复读机当成融合的价值 |
| 12 | 评分器用「标识符比率」判新颖 | **分母 3~5 时比率乱跳**——0% 与 100% 都出现过；`fusion` 臂分母只有 0~5，数字不可用 |
| 13 | 守卫构造的输入无法区分对错 | 用哪边 constraints 结果都一样，**改坏了也全绿** |
| 14 | 三个分析工具的中位数取 `xs[len//2]` | 偶数长度取**偏大的那个**——所有中位数系统性偏乐观，**表里看不出异常** |

> 第 11 次与第 6、10 次同族：**一个指标/机制「看起来在正常工作」，
> 它的失败方式是给出漂亮但错位的数字。** 三次的修法都是同一个——
> **换一个能暴露失败对照组的判据**（失败样本 / 换语料 / 材料回声）。

### E3 域3：语料是坏的，而且**推翻了域2 的结论**（2026-10-01 晚）

域3 第一版（结构化数据审查）跑完 15 次真实调用后，几乎所有臂在 5/6 条规则上 **0% 检出**，
看着像「融合彻底没用」。查模型实际写的正则之后发现——**正则写得很有针对性，语料才是坏的**：

- `missing_required_field`（缺少必填字段）**不可正则化**：正则能表达「存在」，表达不了「缺少」，
  而「owner 是必填的」这条知识不在被审查的文本里。诚实基准 2/2 全漏。已改为
  `empty_required_field`（字段存在但没值）——那是看得见的形态。
- `inconsistent_unit` 的**反例自相矛盾**：反例里同时有 `timeout_ms` 和 `rate_per_second`，
  让「同一量单位不一致」与「不同量用不同后缀」分不开，基准 55% 的误报全来自这里。
- `wrong_type` 的 `port_str` 正例是 YAML 列表里的 `- 8080`——**那在 YAML 里本来就是数字**，
  语料自己写错了。

**我原来的守卫「每个变体有一行不在反例里」是必要不充分条件，给了假绿灯。**
修完语料后诚实基准从 75% 检出 / 55% 误报 → **100% / 14%**。

#### 🔴 修正上一节的结论：域2 不是「不可测」，是**五臂都撞到了模型能力天花板**

新写的诚实基准（不查 ground truth，只看文本）在**域2 上同样是 100% 检出 / 0% 误报**——
那六类中文运维规则（「尽快上线」「不设保留上限」）全是具体短语，**形式上完全可正则化**。

所以域2 的真实情况是：判据分得出好坏（基准 100%），可**模型最高只到基准的 6%**
（30 次调用 11 次零检出）。这与「不可测」是两个完全不同的结论：
前者意味着「在模型能力不足的任务上，五种材料方式都救不回来」，
后者会误导人以为「换个任务形态可能就好了」。

> **方法论收获**：可测性必须**在跑真实调用之前离线判定**。判据是——
> 存在一组不查 ground truth 的诚实正则，能否达到 ≥80% 检出、≤25% 误报。
> 做不到就说明语料把判据藏起来了，换臂、换次数、换材料全都测不出东西。
> 域2 白花了 30 次调用才发现这件事，域3 又花了 15 次才发现下一层。
> 已落成 `app/fusion/evaluations/e3_bench.py` + 3 条守卫，其中**域2 也必须过这道关**
> （防止它被调成专门给某一个域放行）。

#### 域3 结果（修好语料后重跑 15 次，每臂 3 次）

| 臂 | 中位 F1 | 三次明细 |
|---|---|---|
| `model_only` | 0.000 | 0.250 / 0 / 0 |
| **`a_only`** | **0.444** | 0.526 / 0.353 / 0.444 |
| `b_only` | 0.286 | 0.286 / 0.286 / 0.154 |
| `concatenation` | 0.250 | 0.235 / 0.353 / 0.250 |
| `fusion` | **0.000** | 0 / 0 / 0.240（误报 77%） |

**这一次是在可测的任务上测的**（基准 100%，模型能做到 25–44%，在能力区间内，
不是域2 那种天花板），而 `fusion` 依然垫底、3 次里 2 次完全零检出。
与域1（`fusion` 两次都低于 `model_only`）、M2（`concatenation` 全量合并会稀释）
构成三次独立指向同一方向的证据。

**诚实核过一处不对称**：`fusion` 臂的材料看起来「对不上题」（它是 A×B 的融合方向方案，
讲的是 AST 扫描与设备密钥），而 `a_only`/`b_only`/`concatenation` 拿的是 `SKILL.md` 原文。
逐字读过 `e3-fusion-method.md` 后确认**四者离题程度相同**——它同样不含 E3 任务的任何答案，
与任务形态无关。对称性成立，结论无需重跑。

> **当前最诚实的判断**：三套任务形态里，**两套可测的**都指向「融合材料不比单包 A 更有用，
> 机械拼接最差」。`a_only` 在域3 上明显高于其他臂，说明**材料本身有用、有害的是融合处理**。
> 但这测的只是「把 Skill 材料喂给模型写检查器」这一个切面，
> **不能推广成「抽卡式碰撞不产生新 Skill」**——那是另一类产物，尚未测过。

### 今天第八次「看起来做了其实没有」

| # | 做法 | 真相 |
|---|---|---|
| 1 | `assertGreaterEqual(fixed, 0)` | 恒真 |
| 2 | 夹具 `end_line` 越界 | 被提前拒，没走到要测的逻辑 |
| 3 | 只加 `blockers` 不改 `disposition` | 没构成违规，测试「通过」了 |
| 4 | 守卫写死 `.py` 后缀 | 只在一个取值上被验证过 |
| 5 | 运行器任务说明没跟着换域 | 各组件都对，合起来不对（30 次调用全废） |
| 6 | 续跑把 `failed` 计入样本数 | 只看数量不看质量，会把一次事故固化成结果 |
| 7 | `per_rule` 调大只是复制同一片段 | 一次无效的放大 |
| 8 | 「材料同域」解释未验证就写进结论 | 一次未经验证的推广 |
| 9 | 守卫「每个变体有一行不在反例里」 | **必要不充分条件**，给假绿灯；域3 语料坏了 15 次调用才发现 |
| 10 | 续跑不校验语料，换语料重跑**一次调用都没发** | 输出「每臂 3 次、零失败、一切符合预期」，实际是旧语料的样本顶了包 |

**每一次都是实测或反向验证抓出来的——单测全绿的代码一个都测不出来。**
已把其中多条转成会红的守卫（`test_e3_arms.py` 现有 **39 条 / 137 subtests**，
全部用「改坏再验证」确认过会红）。

第 10 次与第 6 次是**同一类事故的两次发作**：续跑机制自己把一次失效的实验固化成了结果。
第一次是「`failed` 记录被计入样本数」，第二次是「语料变了旧样本照样沿用」。
两者的修法是同一个方向——**续跑必须校验「这个样本还算不算数」，而不只是数数量**。

### 🔴 13 个文件里的中文被静默损坏，全程不报错、测试全绿（2026-10-02）

起因是修 MiniMax 适配时顺手扫了一眼全仓，发现**十来个文件**的中文里混着 `U+FFFD`
（Unicode 替换字符 = **内容已经损坏**）。根因是这台 Windows 上 PowerShell 写 UTF-8 的老行为：
`Out-File` / `Set-Content -Encoding UTF8` 在 5.1 上写 BOM，某些重定向路径更会
**把非 GBK 字符静默替换成 `U+FFFD` 且不报错**。

**确切规模**（对父提交逐文件数出来的，不是我估的）：**13 个文件、20 行、21 处连续损坏段，
共 55 个替换字符**。另有 2 处落在 `app/.fusion-runs/`，按证据保留原样（见下）。

**为什么这个坑特别阴**：

1. **它不报错。** 文件仍然是合法 UTF-8，Python / Node 照读，测试全绿——
   「测试通过」和「内容是对的」两件事同时成立。
2. **坏掉的正好是解释性文字**：注释、断言消息、文档句子。逻辑一行没动。
3. **用户看得见。** `providers.py` 厂商目录的 `note` 是直接渲染到界面上的，
   坏字就摆在人家面前（当时是「同〔坏〕把套餐扣成按量计费」「宁〔坏〕松一点」，
   本文档一律写成〔坏〕——**正文里绝不能真放一个 U+FFFD 进去**，
   否则新守卫会立刻把这条记录本身判为损坏）。

**已修 21 处**（`providers.py` · `test_providers` · `test_claims` · `test_e3_arms` ×2 ·
`test_bridge_failures` · `evaluations/e3_arms` ×4 · `e2-glm47-audit.json` ×3 ·
`tools/` ×3 · `CHANGELOG` ×2 · 建设规划 43 · 开发日志 2026-09-30）。
每一处都用**前后带完好字符的长片段做锚、断言只匹配一次**才落笔——
中途就因为「以为锚点是 `火山方舟`、实际文件里 `火` 也被吃掉了」而拒绝写入并报错。
脚本还改成**先全量校验、一个都不写**，否则一轮只暴露一个问题，
且中途失败会留下「改了一半」的状态。
字符是按上下文重建的，重建依据逐条可查（`豆包（火山方舟）` 与 `providers.py` 目录一致，
`而仅**与反例不同的那一行**` 与上文的并列结构一致，等等）。

**唯一没改的**：`app/.fusion-runs/` 下 2 个文件。那是**模型原始产出的留档**，
2026-09-25 那批模型自己的输出就是退化的（`$限$`、`树!树!树`），
坏字是**证据的一部分**——改它等于篡改实验记录。

#### 新守卫 `tools/check-source-encoding.py`

扫源码与文档，任何一行含 `U+FFFD` 就退出码非零并指出 `文件:行号`；
`app/.fusion-runs/` 显式豁免并在输出里说明理由。**已反向验证会红**（塞一个进去 → exit 1，
移除 → exit 0）。挂进 `app.yml`，登记进 `tools/README.md`。

> 这正是本文件第 632 行那条教训的又一次发作：**文档写了约束，没有任何东西会拦住你违反它。**
> 「中文要写 UTF-8」这句话写在 AGENTS 里已经很久了，但它拦不住任何一次 PowerShell 重定向。

### 🔴 `strip_thinking` 恒判「未闭合」——剥离功能等于完全没生效（2026-10-02）

给 MiniMax M3 加 `<think>` 剥离时写出的判据是**错的**，而且错法极隐蔽：

```python
_THINK_OPEN = re.compile(r'<think>.*\Z', re.S | re.I)   # ← 判「有没有未闭合的思考块」
```

`.*\Z` 会从**开头那个 `<think>`** 一路吃到字符串结尾——**哪怕它后面就有 `</think>`**。
于是只要正文以 `<think>` 开头（也就是 M3 的常态），一律抛「响应只在思考块里就结束了」。

**症状长得极像模型出问题**：报错说「多半是输出预算被推理吃光」，
用户（和当时的我们）会得出「M3 也像 glm-5.3 那样烧 token」的结论——
**而真因是自己的正则自欺骗**。是 4 条新守卫把它抓出来的，不是我们看出来的。

改成数开闭标签的个数：开标签多于闭标签才算未闭合。
另加一条「多对思考块全部剥掉」的守卫（原来第二对之后会被误判成未闭合）。

#### 顺带：长度参数名从两套机制合并成一条

`max_tokens_field()` 原本**按协议**查表决定用 `max_tokens` 还是 `max_completion_tokens`，
而真正发请求的是另一个按域名判断的函数。问题在于**MiniMax 用的就是 `openai` 协议**，
按协议查表**对它给出错误答案**；而且那个函数压根没被调用。

两套机制、其中一套还是错的 = 给未来埋雷，所以合并成 `max_tokens_field()` 一条，
先按域名（协议分辨不出的差异）再按协议（通用差异），并加守卫断言
**「判据说用哪个字段，请求体里就必须真有那个字段」**——判据与行为不许各说各话。

### 🔬 MiniMax M3 真连：接进来了，卡点也定位到了（2026-10-02）

替换 `glm-4.7` 的唯一未知项。本机硬件（GTX 1660 Ti 4GB）跑不了开源系列，
所以直接用 API 实测，**只从环境变量读 key，绝不进命令行**。

#### 结论一：M3 必须把「推理设置」选成**关闭**，否则输出预算会被思考吃光

同一个完整任务（材料对 `ast-static-scan-arch × device-key-attestation`，
提示词 59,636 字符、`prompt_tokens=20,462`）：

| 推理设置 | 预算 | 结果 |
|---|---|---|
| 不发该字段（M3 默认自适应） | 16,384 | **6/6 全被截断**（`finish=length`），每次 220–270 秒 |
| `thinking: {type: disabled}` | 16,384 | ✅ 154–186 秒、`finish=stop`、`completion_tokens` 11k–13.5k |

**最阴的一点**：它的 `reasoning_tokens` **恒为 0**——思考不单独计费，
所以**用量读数上看不出来**，只有 `finish_reason` 会暴露。盯着 token 用量排查的人会完全看不出问题。

这条已写进厂商目录的 `caveats` 与 UI 的服务商说明（两份都写了，缺一份用户就看不到）。

#### 结论二：产品不认 markdown 围栏——**这是产品缺陷，不是模型能力问题**

`response_format: {type: json_object}` **确实发了**，MiniMax 也确实收到了，
可正文仍然是：

    ```json
    { … }
    ```

`json.loads` 在第 0 个字符就失败。**六次完整流程里 4 次死在这一步，只有 2 次真正走到契约。**

修法：**只剥「包住整个响应」的那一对围栏**。更宽松的「找第一个 `{` 到最后一个 `}`」
**本产品明确不做**——报错文案写着 "no fallback draft"、重复键检查也还在，
两处都是在拒绝「从一堆文本里猜哪段是答案」；那种做法会让模型一次吐两个 JSON 也能过，
等于把提示词注入的口子重新打开。所以判据是**整条响应首尾各一对围栏、中间没有别的围栏**。

> 写这条守卫时踩到一个**假阴性**：第一版判据是「body 里出现 ``` 就拒绝」，
> 而证据引文完全可能包含 markdown 围栏——那样合法的产出会被误杀。
> 改成**行首**的围栏才对：JSON 字符串里的换行只能写成 `\n` 两个字符，
> 所以字符串值内的 ``` 永远不会在行首。已加守卫钉住这一条。

**同时改了 `test_fusion.py` 里一条旧守卫的期望值**：它原本断言
`'```json\n{}\n```'` **必须失败**。判据与实测冲突时以实测为准，但改动留痕写在这里，
不静悄悄改测试。

#### 结论三：修完围栏后 M3 能走到契约，卡点与 `glm-4.7` 是同一类

`Evidence line range or exact quotation is invalid`（重锚定修正 6 处、3 处修不动）、
`Invalid array length at result.candidates`、`多出 ['line_range_relocated']`——
**全都在 `e2-glm47-audit.json` 里已经记过的那些契约/提示词边界问题上**。

也就是说：**M3 换不换得上去，卡的不是模型，是同一批契约与提示词边界。**
把 M3 当成「更强的 glm」来评估是问错了问题。

#### 🔶 第二种 JSON 失败模式已定位，但**没有擅自修**——需要机主裁决

围栏修好之后又跑了 **6 次**（`thinking: disabled`、`max_completion_tokens=16384`、
`response_format: json_object` 照发），逐次记录 `finish_reason` / token / 原文：

| # | 用时 | finish | completion_tokens | 带围栏 | 严格解析 |
|---|---|---|---|---|---|
| 1 | 162s | stop | 11,237 | ✅ | ❌ `Illegal trailing comma` @29486 |
| 2 | 168s | stop | 11,534 | ✅ | ✅ |
| 3 | 162s | stop | 12,203 | ✅ | ✅ |
| 4 | 192s | stop | 13,814 | ✅ | ✅ |
| 5 | 114s | stop | 8,876 | ✅ | ❌ `Expecting ',' delimiter` @8843 |
| 6 | 162s | stop | 11,690 | ✅ | ✅ |

**6/6 全部带围栏**（所以剥围栏不是锦上添花，是不剥就一次都过不了），
**4/6 严格合法**，另 2 次栽在两种不同的 JSON 语法错误上。

第 1 次的现场（`artifacts[]` 里对象最后一个键后面多了个逗号）：

```json
{
  "path": "template/sorter.py",
  "purpose": "…分级表由使用者注入",     ← 这里多一个逗号
}
```

**为什么定位了却没修**：剥围栏和容忍 JSON 语法瑕疵**不是同一类改动**。

| | 剥围栏 | 容忍尾随逗号 / 缺逗号 |
|---|---|---|
| 改的是什么 | 外面包了一层 markdown 装饰 | **要改写 JSON 文本本身** |
| 里面的字节 | 一字未动 | 得动字符——改写器写错就是内容损坏 |
| 风险 | 几乎没有 | 字符串里出现 `,}` 字面量时可能误删 |

第一类是**零语义变化**的解包，第二类要求一个真正的容错解析器。
本项目的纪律是「不放宽校验」，所以这属于**该由机主拍板的事**，不是我可以顺手做的。

可选口径（**都还没做**）：

1. **维持现状**：M3 约 1/3 的产出因 JSON 语法瑕疵被拒。契约照样守住，代价是白跑一次计费调用。
2. **上真正的容错 JSON 解析器**（能区分字符串内外），并补守卫钉住
   「字符串里出现 `,}` 不得被删」「重复键仍然拒绝」。覆盖面最广，但引入一个新的解析实现。
3. **不做容错，改在提示词里写明严格 JSON 语法**——零代码风险，但要花调用去验它是否真生效。

> **一条方法论**：`Invalid or ambiguous JSON` 这句报错把**三种完全不同的原因**混成了一句话——
> 围栏、尾随逗号、缺逗号，三次独立抓取里都出现过，而看报错文案永远分不出来。
> 这正是「看原始数据再下结论」那条教训的又一次。
> 报错文案本身也该改（至少把 `json` 的原始报错带出来），但它属于文案改动、
> 与本次验收无关，**留待机主一并决定**。

#### 对「换不换 M3」这个问题的一句话回答

**换得进去，但换出来的是同一批卡点。** 围栏是产品缺陷（已修）；
剩下的 1/3 JSON 语法瑕疵加上契约层的引文/数组/多余字段问题，
与 `glm-4.7` 时期的记录**一一对应**。
所以升级模型**不解决**当前的主要障碍，主要障碍在契约与提示词边界上。

#### 顺带验证

- `max_completion_tokens` 映射**确实生效**（请求体里是它，没有 `max_tokens`）
- `<think>` 剥离后正文干净（`thinking_stripped=0`，因为关掉了思考）
- 留档：`fill-live-m3-think-default.json`（思考开启 6/6 截断）·
  `fill-live-m3f.json`（围栏修复后）· `m3-json-compliance.json`（上表 6 次逐次读数）
- 同步离线单文件后 digest `6a228eeb03b24533` → **`6df8154e113db5e7`**，
  `verify_build.py` exit 0（`fusion-ui.js` 改了不同步就会被它抓到）
- 顺带修掉 `tools/sync-inline-assets.py` 的 `SyntaxWarning`（docstring 里的 `\/`
  被当成无效转义序列；改成 raw 字符串并写明原因）



### ✅ JSON 语法容错：只修「只有一种读法」的，其余一律不修（机主 2026-10-04 裁定）

机主裁定「需要有容错，但最好是完美解决的」。这里的「完美」不是「尽量解析成功」，
而是**恰好只修那些只有唯一合法读法的瑕疵，其余宁可报错也不猜**。

#### 修什么

| 瑕疵 | 改法 | 为什么不算猜 |
|---|---|---|
| **尾随逗号** `{"a":1,}` | 删掉那个 `,` | 严格 JSON 里它非法，所以原文**只能**表示 `{"a":1}` |
| **对象成员间缺逗号** `{"a":1 "b":2}` | 补一个 `,` | 下一个 token 是「字符串 + 冒号」，**只能**是下一个成员的键 |

#### 明确不做的

- ❌ **数组元素间缺逗号**：`[1 2]` 补成 `[1,2]` 是一种读法，
  **`[12]` 写成 `[1 2]` 也是一种**。有两种读法就是猜。
- ❌ 单引号、注释、未加引号的键、尾随分号
- ❌ **截断后补齐闭合符号**——截断的输出编不出内容，补齐等于替模型编造

#### 实现约束：字符串边界

整个修复建立在**词法扫描**上，字符串字面量是**一个原子 token**，所以下面这段里的
`,` `}` 一个都不会被动：

```json
{"quote": "示例：\n```json\n{\"a\": 1,}\n```"}
```

**正则替换会把这些改坏。** 而证据引文完全可能包含 markdown 围栏和 JSON 片段
（`test_skeleton.py` 里就有这么一条守卫）。

#### 🔴 一次认知修正：真实样本不止一个缺陷

接线后我记的是「尾随逗号 @29486、缺逗号 @8843」——**只根据 Python 报的第一个错**。
把真实留档完整喂进来才发现：那份样本有 **5 处尾随逗号**，而且还带着 markdown 围栏。
**两者合起来才是完整病因；只按首个报错下结论会漏掉其余 4 处。**

修完 5 处尾随逗号之后 `json.loads` **仍然失败**——按设计如实拒绝了。
继续查才发现剩下的不是别的缺陷，就是围栏。`unfence` + `repair` 合起来**完全修好**：

```
顶层键 = ['candidates', 'direction_reviews', 'profiles']
profiles = 2   candidates = 3   朝向 = A / B / C   改痕 = 5 处
```

真实样本已固化成 4 条守卫（`RealMeasuredSampleTests`），
**其中一条先确认样本确实是坏的**——守卫最怕的就是「样本其实早就能解析」。

#### 改了什么必须留下痕迹

`json_repairs` 随结果返回。**静默修好等于放宽校验**——
本项目在装配层刚犯过这个错（把 `baselines` 填回去，
结果一条契约检查变成永远不会失败的空断言）。

**修复不等于放松**：重复键与非有限数字在修完之后照旧必须被拒，
已加守卫钉住（带尾随逗号 + 重复键的文本：语法修好，重复键照拒）。

#### 顺带修掉两个只有真实样本才暴露的实现缺陷

- `_is_key` 还在用旧 token 形状（我改了词法扫描没同步它），**对象成员缺逗号的修复整个是死的**
- `at` 报的是 token 序号而非字符偏移——「改了几处」全对、「改在哪」全错，
  而后者才是复核时唯一有用的部分

两条都是**合成样本全绿、真实样本一条都修不了**才暴露的。
第一版还犯过一个更基础的错：把 token 元组和字符串比（`nxt[1] in ('}']')`），
恒为假，尾随逗号一条也删不掉。

#### 验证

- `test_json_repair.py` **25 条**（含 4 条真实样本守卫），已登记进 `app.yml`（34 个模块）
- `pytest app/fusion` → **558 passed / 2 skipped / 664 subtests**

### 🔬 glm-5.3 完整流程实测：能写出完整结果，但**太慢**（2026-10-04）

机主接好额度后按纪律当场实测，**不引用历史记录**。
配置：Coding Plan 端点、`thinking: {enabled, effort: low}`、`max_completion_tokens=65536`、**超时 600 秒**。

| # | 结果 |
|---|---|
| 1 | ⏱ 超时（600s） |
| 2 | **到达契约层** → 被拒：`多出 ['line_range_relocated']`（`profiles[1].capabilities[3].evidence[0]`） |
| 3 | ⏱ 超时 |
| 4 | ⏱ 超时 |
| 5 | ⏱ 超时 |
| 6 | ⏱ 超时 |

**通过 0/6，其中 5/6 是超时。**

#### 关键区分：它的失败模式是「慢」，不是「格式错」

第 2 次**一路走到了契约**并因一个真实结构问题被拒——
说明**它有能力写出完整且可解析的结果**。这不是能力问题，是**吞吐问题**。

与另两个模型对照，三者的主导失败模式**完全不同**：

| 模型 | 通过 | 主导失败 | 该修什么 |
|---|---|---|---|
| `glm-4.7`（10-01） | 通过过 | — | — |
| `glm-5.3`（10-04） | 0/6 | **超时 5/6** | 预算/超时/或改用更小的任务形态 |
| `MiniMax M3`（10-03，思考关闭） | 0/6 | **JSON 语法 4/6** | **已于 10-04 修好** |

**所以下一步该重跑的是 MiniMax M3，不是继续加轮 glm-5.3。**
理由：M3 的主导失败（JSON 语法）**已经修完了**，
而 glm-5.3 的主导失败（超时）**没有对应的修法**——
除非继续放宽预算（65536 已是产品上限 `MAX_TOKENS_MAX`）或改任务形态。

> 「最小探针 3.1 秒通过」与「完整流程 5/6 超时」之间隔着 20,462 token 的提示词
> 和一个 40 字段的 JSON 契约。**连通 ≠ 能跑完整流程**——这条已单独记进模型状态条目。

#### 顺带修了 `tools/fill-live.py` 的一个真问题

它把超时**写死 300 秒**。于是「放宽输出预算」这条修复对它**完全不生效**——
预算放到 65536、推理还是得在 300 秒内答完。新增 `FLASHPOINT_TIMEOUT` 旋钮。

留档：`app/fusion/evaluations/fill-live-g53live.json`

### ✅ 词表白名单落地：失效面主路径产出 **1 → 14**（机主 2026-10-04 裁定口径）

口径三件事一次做完：**抽取机制从句法改成词表**、**只上 OS 档**、**三条噪声判据**。

#### 为什么从「句法」改成「词表」

分布诊断查出来的根因：失效面能不能产出，**取决于包的条件分支是否恰好写成
`X == "ProperNoun"`**。换个书写风格就抽不出来：

```
if k not in ALLOWED_KEYS:            ← `not in` 不是 `==`
if not g or g in [".", "..", "/"]:    ← 同上
if scan["critical"]:                 ← 引号里小写 → 降级 weak
「新模型一定更好」被当成事实写进报告      ← 中文自然语言，压根不是代码
```

**白名单 vs 启发式的区别不在效果，在可审计**：启发式**无法给噪声定上界**，
而白名单可以——**报出的强词数 ≤ 词表大小**，且词表有限、逐条可解释。
这正是 `capability.py` 原有的告诫（「噪声比漏报更糟」）能被兑现的形式。

**只上 OS 档**：实测（词边界匹配）**架构档 0/9 包命中、运行时档 0/9 包命中**。
加一个命中不了的档位只会让词表看起来更完备、实际行为完全不变——所以它们**不进来**。

#### 三条噪声判据

1. **每个词必须能指回原文**（`term_offset` 字符偏移）——定位不到就**不报**，
   宁可漏报也不报个查无实据的。偏移必须**大小写不敏感**地找：词表项是小写 `macos`，
   原文写 `macOS`，直接 `find` 会把词整个丢掉（当时把 `anchored_share` 从 0.914 砸到 0.857）
2. **已被对侧 constraints 覆盖的必须扣掉**（沿用既有逻辑）
3. **每侧最多 3 个强场景词**——超出丢弃并**如实计数**，
   因为静默丢弃和「本来就没有」看起来一模一样

#### 🔴 顺带修掉一个被这次改动引爆的真回归

`collide()` 的判据是 `if not produced:`——只要失效面**产出了任何东西**，
退化路径就整个被跳过。那在词表只认 `X == "ProperNoun"` 的年代看不出问题；
**词表放宽之后它立刻变成真回归**：`sandbox-design-discipline` 含 `macOS`，
于是它参与的 **8 个对全部**产出一个**没有抓手**的失效面候选 → 退化路径被跳过 →
**原本每对 6 个有抓手的候选变成 0 个**。

那是拿一个查无实据的结果顶掉了六个可用的——正是本项目反复拒绝的
「把『算不出』偷换成『这条路不存在』」的**镜像版本**。

修法：**按可用性排序，不按存在性排序。**
失效面仍是更强的路径，但它得先拿出抓手；拿不出就让位，而它自己**一条不丢**地留在 `unanchored`。

#### 净收益（`collision_gold.py` 实测，非推断）

| 指标 | 改前 | 改后 |
|---|---|---|
| **可锚定候选合计** | 128 | **147（+19）** |
| **零候选的对** | 13 | **6（减半）** |
| 主路径产出（`collision_path`） | **1** | **14** |
| S2 退化路径接管的对 | 28 | 21 |
| S3 产出了却没抓手 | 7 | **1** |
| 有抓手的**比例** | 0.914 | 0.875 |

⚠️ **只有比例降了，绝对可用数大升。** 所以守卫加了 `usable_candidates` 与
`pairs_without_usable` 两个**绝对量**指标——**只盯比例会把一次明显的改进
判成退步，然后让人把改进改回去**。

剩下 6 个零候选对全涉及 `outline-writer`（**0 conditions、0 constraints**），
结构上无米可炊——那是正确行为。

#### 🔴 顺带修掉一个**一直在说谎的守卫**

`test_collide.py` 里：

```python
LAW_TEXT = '\n'.join(t for entries in LAW['items'].values() for t, _ in entries)
```

`items[*]` 里放的是 **dict 不是元组**，那行实际在**解包字典的键**，
拼出来的 `LAW_TEXT` 反复是字符串 `"text"`，pool 恒等于 `{'text'}`。
`test_every_anchor_can_be_found_in_a_parent` **从写下来就一个锚点都没验证过**——
它一直绿是因为 `collide(LAW, REPAIR)['candidates']` 恰好是空的
（失效面没抓手、退化路径又被 `if not produced` 跳过），**循环一次都没跑**。

**空断言的绿灯比红灯更危险。** 退化路径回落修好之后它才开始真正跑，立刻暴露。
已加 `AnchorPoolIsRealTests` 两条：一条证明 pool 里真有母包标识符，
一条**防空断言**（候选为空就不许算通过）。

#### 反向验证：三个变异全部变红

| 变异 | 结果 |
|---|---|
| 词表匹配退回**子串** | ✅ 变红 |
| 取消每侧词数上限 | ✅ 变红 |
| 回落判据退回「按存在性跳过」 | ✅ 变红（`5 not >= 8`） |

> **过程中撞了两次「变异静默未生效」**，都差点被误读成「守卫无效」：
> ① 只改 `capability.environment_hits`，而测试模块是 `from ... import`，
>    名字导入时就绑定了；② 改文件后 `importlib.reload(app.fusion.collide)`，
>    但 `evaluations.collision_path` 早已持有旧引用。
> **没变红不等于守卫没用，也可能是根本没在测。** 第三次改用子进程跑才拿到真结果。

#### 守卫

`test_environment_lexicon.py` 9 条（词边界、大小写去重、变量名不得冒充环境、
词表规模上限、词表无重复、偏移可核对）+ `test_collision_path.py` 分布下限
（主路径 ≥ 8、S3 ≤ 3）+ `test_collision_distance.py` 新增回落正面守卫。
已登记进 `app.yml`（36 个模块）。

### 仍未完成（如实）

- 🔴 **端到端 n=8：通过 0/8，JSON 语法失败占 50%**（2026-10-04 20:55）。
  当天所有修复都已装上（骨架接线 / JSON 容错 / 围栏剥离 / 引号转义提示词 / 归位记账键摘除）。
  **上一节那个「A/B 语法失败 0/4」是 n=4 的假象，n=8 之后是 4/8**——
  本项目第八次小样本，而且这次它把负面结果翻成了正面。
  实际死的那几次是 `Expecting ',' delimiter`（3 次）与 `Expecting property name`（1 次），
  **都不是**「引号转义不配对」——**那行提示词打错了靶子**。
  留档 `evaluations/e2e-sample.json`。

- 🟡 **当前最高频的失败是 JSON 语法，而它按设计不可代码修复**。三条路：
  ① 写容错解析器（要猜字符串边界 → 替模型改写主张）② 接受它 ③ 继续提示词侧。
  ①已被否（理由成立），②意味着 50% 的调用白跑。**需要机主定口径。**

- 🟡 **两条没见过的失败**：`Model omitted a user-audited source gap`
  （重锚定修正 12 处、**未能重锚 38 处**）、`Empty or oversized text at …evidence[1].sha256`。

- 🟡 **队列又换了一次位**：原以为该先攻「引文保真度」，诊断（`evidence-fidelity.py`）
  证明**相似度阈值这个杠杆很小**（0.90 → 0.60 只多救 2/11），
  而 34 条引文里 **23 条本来就是对的**。
  **当前最高频的单一失败原因是 JSON 引号转义不配对**（3 次采样里 2 次死在那），
  而它上一节被判定为「按设计不可修」。
  ⚠️ 有效样本 **n=1**（第七次栽在小样本上），所以只说明「阈值杠杆不大」，
  **不能**说明「引文保真度不是问题」。

- 🟡 **骨架子任务的对照测量已跑完：n=4 看不出差异**（2026-10-04）。
  两臂各 1 个形状类失败、**都是 0/4 通过**。骨架正对着形状类，
  而当前主导失败是**引文保真度**与**引号转义不配对**——**骨架救不了**。
  接线保留（机主裁定），但**「默认开启」至今没有数据支持**，
  要下结论至少每臂 10 次以上。详见上面「受控对照测量」小节。

- ✅ **安装包已重打并验收**（2026-10-04 18:50）：`a4e79abc2707932…` / 11,355,460 字节，
  sidecar 逐位一致、9222 未监听、三个守卫全 exit 0、零残留进程。副本在 `releases/`（不入库）。
  上一版 `71ea8f82…` 及更早**全部作废**。

- 🟡 **骨架接线的真实对照测量：跑完了，但「无法定论」**

  同一材料对、同一模型（MiniMax M3 / `thinking: disabled` / 16384）、六次采样，
  只换「骨架是否接线」这一个变量：

  | 失败类别 | 接线前（`-m3f`） | 接线后（`-skel`） |
  |---|---|---|
  | **形状类**（数组长度 / 多余字段 / 朝向） | **0** | **0** |
  | JSON 语法类 | 4 | 4 |
  | 截断 | 0 | 1 |
  | 内容类（进到契约深处才被拒） | 1（引文行号无效） | 1（blockers 锁） |
  | 其中**重锚定修正 / 未能重锚** | 6 / **3** | 5 / **0** |

  **为什么说无法定论**：骨架要解决的是形状类失败，而**这六次里形状类失败本来就是 0**。
  没有基线，就无从判断改善。n=6 也远不足以对内容类下结论。

  唯一动了的读数是**未能重锚 3 → 0**，而内容类失败的**位置往后挪了一格**
  （从引文行号挪到 blockers 锁）——方向与「骨架帮上忙」一致，
  **但一条数据不构成证据**。这是本项目第六次栽在小样本上，前五次的结论全部被撤回。

  **所以：接线保留着（它没有变坏，且装配纪律有守卫兜着），但「默认开启」这件事
  仍然没有数据支持。** 要下结论至少需要两类各 10 次以上的采样，
  且必须**采到形状类失败的样本**——没有失败样本，就没法证明它修得了失败。

  留档：`evaluations/fill-live-m3f.json`（接线前）· `fill-live-skel.json`（接线后）

- ✅ **安装目录的三个旧安装包已处理**（2026-10-04）：移入
  `D:\App\flashpoint\_旧安装包-勿分发\`，同目录放一份 `README-勿分发.txt`
  逐个记录字节数、sha256、日期，并写明当前可分发包在仓库哪个位置。
  **`flashpoint-setup-latest.exe` 这个假「latest」名字是主要风险源**，现已不在安装根目录。

- 🟡 **JSON 容错只做了「只有一种读法」的两类**（2026-10-04 落地，见上）：
  **数组元素间缺逗号（`[1 2]`）明确不修**——`[12]` 写成 `[1 2]` 也是一种读法，那是猜。
  这一类若要处理，需要另立口径（且当前**没有真实样本**，只有合成用例）。

- ✅ **JSON 语法容错已落地**（2026-10-04）：只修「只有一种合法读法」的两类
  （尾随逗号、对象成员间缺逗号），修痕随结果返回。
  数组元素间缺逗号**明确不修**（`[1 2]` 也可能是 `[12]` 的笔误）。
  **2026-10-04 第四轮实测又发现第三种形状**：`\"Windows"` 这类**引号转义不配对**——
  同样不可安全修复（要补 `\"` 就得猜字符串本该在哪里结束 = 替模型改写它的主张），
  **按设计归为模型侧错误，如实报出**。

- ✅ **退化路径占 94.3% 的根因已定位并修掉**（2026-10-04，详见上面「词表白名单落地」）：
  主路径产出 **1 → 14** 对，可锚定候选 **128 → 147**，零候选的对 **13 → 6**。
  词表只上 OS 档（架构/运行时档实测 0/9 命中，未纳入）。
  **扩充纪律**：以后每次加词必须有真实材料支撑，并在本文件记明是哪些包贡献的。

- 🟡 **安装目录的三个旧安装包已处理**（2026-10-04）：见上面「安装目录三个旧安装包已处理」。

- ~~⚠ 最高优先级：至今没有一份通过契约的完整方案~~ **（2026-10-01 已解决：6 次采样 2 次通过，见上节）**`glm-4.7` 六次真实调用全部被契约拒绝，
  可追溯审计见 `app/fusion/evaluations/e2-glm47-audit.json`（六次尝试全部留档，含失败的那五次）。
  **六次都是契约判对、一次都没有放宽过校验**——这个纪律必须守住。具体地：
  | 尝试 | 拒绝原因 | 类别 | 已处理 |
  |---|---|---|---|
  | 1 | 引文行号/引文无效 | 提示词缺边界 | ✅ 接入 `evidence_reanchor`（第二次跑显示修正 5 处） |
  | 2 | 方向审查数量不符 | 提示词缺边界 | ✅ 写明「suggestions 为空时必须空数组」「落点不是可审方向」 |
  | 3 | 候选必须引用同向已采纳方向 | 提示词缺边界 | ✅ 写明 `independent` 的两义 |
  | 4 | `needs_ai_fill` 与缺口双向锁 | 提示词缺边界 | ✅ 写明两个方向 |
  | 5 | `retention.discard` 长度非法 | 提示词缺边界 | ✅ 写明两个数组各自非空 |
  | 6 | 不安全的包内相对路径 | **模型引用了不存在的文件** | ⏳ 一次样本不足以下结论，**未据此改契约** |

  第 6 次验证了系统性修复有效：前五次的失败模式**一次都没有复现**，且重锚定修正数从 3–5 升到 9。
  因此仍未拿到的真实数据是：**五类结果（`claimed_class`）的实际分布、火花读数的实际风险数、
  补足闭环的真实行为**。

- **借用类型核对只看形式，不看语义**：「借了做法」+「证据落在 steps 轴」只说明形式自洽，不说明借对了；`budget_check.py` 的 1.5 字符/token 也没在真实中英混排输出上标定过（保守值**故意不改**）
- **模型可用性是易变外部状态**：`glm-5.3` **2026-10-04 已可用**（机主接好了额度），
  实测 Coding Plan 端点：带 `thinking:{enabled,effort:low}` 3.1 秒 `finish=stop`、
  不发 thinking 3.3 秒也通。
  **但通用端点仍然 429「余额不足」**——「买了套餐必须用 coding 端点」那条依然成立。
  ⚠️ 2026-10-01 那条「本账户 429 余额不足」的记录**已过时**，按本条为准。
  另外 `glm-5.3` 在**完整融合包**上曾两次被截断（`reasoning_tokens=17271` 独吃 70% 预算），
  放宽预算后 300 秒超时——**连通 ≠ 能跑完整流程**，这一点尚未重测。
  **任何「最强模型」的说法都必须当场实测，不能引用历史记录。**
- **完整方案生成：在当前代码上尚无任何模型通过契约**（2026-10-04 逐份留档重核）

  旧版本这条写的是「`glm-4.7` 五次真实调用全部被契约拒绝」——
  **那是 2026-10-01 修复之前的状态**，与上一条已划掉的「至今没有一份通过契约」直接矛盾。
  同一个清单里并存两种说法，**下一个读的人无法判断当前状态**——这正是本项目吃过亏的模式。
  现按留档逐份核对后的准确陈述：

  | 模型 | 时段 | 通过 / 采样 | 留档 |
  |---|---|---|---|
  | `glm-4.7` | 2026-10-01 | **通过**（r0 1/1、r1 1/1、r2 1/2、v6 1/2、g2 1/3） | `fill-live-{r0,r1,r2,v6,g2}.json` |
  | `glm-5.3` | 2026-10-04 | 0/6（**5/6 超时**，1/6 到达契约被拒） | `fill-live-g53live.json` |
  | `MiniMax M3` | 2026-10-03 | 0/6 ×4 轮 | `fill-live-{m3,m3f,skel,m3-think-default}.json` |

  **结论**：契约**确实被通过过一次**（2026-10-01 的 `glm-4.7`），
  但**自那以后、在当前代码上，没有任何一个模型通过过**。
  期间代码改动很大（碰撞候选 v6、骨架接线、JSON 语法容错），
  所以**10-01 那次通过不能用来推断今天也能通过**——两件事必须分开说。

  另：`e2-glm47-audit.json` 是**针对 `glm-4.7` 的单模型审计**，
  它的 `not_yet_done` 指的是**「五类结果的实际分布、火花读数的实际风险数、
  补足闭环的真实行为」这三项数据仍无**——**不是**「从来没有过通过的方案」。
  过去这两种意思被混在同一句话里，是这条自相矛盾的来源。

  旧文末尾的建议「把契约的字段级不变量系统性枚举进 SYSTEM」**已经做完了**：
  就是现在的 `contract.PROMPT_INVARIANTS`（18 条）+ `render_invariants()`，
  并由 `test_invariants.py` 逐条断言它出现在 SYSTEM 里。**不再列为待办。**
- **火花阈值未标定**：冻结的真实模型结果不在仓库里（M2 结果留在注册表与交付物中），单元测试只能证明它按设计工作
- **GUI 两跳未验**：桌面界面里「重置→导入备份」与「让 AI 补足」的点击链路（数据层已过；WebView2 调试口本轮不再认环境变量）
- 行式 `records` 表与其 command 仍未接线（A1 的既定代价）；`packages/core` 迁移（Web 迁到 core）尚未动第一步


## [0.5.0] · 2026-09-25 · 正式版（机主指定版本号）

**首个正式版**。机主指定以 `0.5.0` 作为正式版号（此前 beta 曾以 `1.5.0-beta.1` 命名，内容为本版真子集）。内容 = 1.5.0 线全部交付：

- **安全**：双轴审查修复全部落地（P0×4/P1×8/P2×9 + 25 条回归）；UI 插值全量审计 + 2 条 XSS 回归（存储/导入双通道）
- **性能**：R2 出口达标——1,150 条资料 + 碰撞执行 + 详情全程 0 条 ≥50ms 长任务；200% 缩放无横向溢出（可复现脚本进 CI）
- **交付验证**：干净环境模拟六步验收（冷启动/检索/编辑/碰撞/持久化/备份恢复 + 零外发断言，`offline.spec.cjs` 进 CI）
- **发布基建**：版本单一源、公开构建脱敏通道、CHANGELOG、lightpack 9 套件进 CI、分发包工件
- **分发**：`闪光点-v0.5.0.zip` + SHA256SUMS；git tag `v0.5.0`
- **已知边界**（详见 `app/RELEASE-v0.5.0.md`）：融合收益未证明（4/6 vs 5/6）；Jev 预读 401；Windows 沙箱封顶 PROCESS_JAIL；真机触控与真实客户 ≥2 台装机验收待外部条件（内部模拟机已过）

## [1.5.0-beta.1] · 2026-09-25 · 内测版（已被 0.5.0 正式版取代）

首个对外可分发的 beta（内部/指定客户私有分发，合成 seed 公开通道构建）：

- **安全**：双轴审查修复全部落地（P0×4/P1×8/P2×9 + 25 条回归）；UI 插值全量审计通过并新增 2 条 XSS 回归（存储/导入双通道）
- **性能**：R2 出口重测达标——1,150 条资料 + 碰撞执行 + 详情全程 0 条 ≥50ms 长任务；200% 缩放无横向溢出（`tests/ui/perf.spec.cjs` 可复现）
- **发布基建**：版本单一源、`--public-seed` 合成构建 + `verify_build --public` 脱敏断言、CHANGELOG、lightpack 9 套件进 CI、CI 产出可分发包工件
- **文档**：README 回执清零；34/35 号迭代路线与执行清单
- **已知边界**（详见 `app/RELEASE-v1.5.0-beta.md`）：融合收益未证明（4/6 vs 5/6）；Jev 预读 401 未通；Windows 沙箱封顶 PROCESS_JAIL；真机触控未验收

## [未发布] · M0 发布地基（随 84500ca 交付，并入 1.5.0-beta.1）

- **版本单一源**：新增 `app/VERSION`，`package.json` / `index.html` 页脚 / `manifest.webmanifest` / `app/README.md` 标题由 `verify_build.py` 断言一致
- **公开构建通道**：`python app/build.py --public-seed` 只装合成内容（欢迎示例 + 合成 Skill 卡 + 合成会话 + 画语评测 manifest），`python app/verify_build.py --public` 断言产物不含私有目录名 / 本机路径 / 私有材料 —— 公开产物可直接对外分发（34 号文 M0-4）
- **仓库内 seed.js 快照改为公开合成版**：克隆本仓库不再携带私有会话与文档快照；本机开发用 `python app/build.py`（无参数）从源头重建私有 seed
- CI：lightpack 9 套件纳入独立 workflow；主 App 构建改用公开通道并上传分发包工件（见本条对应 PR）

## [1.4.0] · 2026-09-21

模型融合接入 App（碰撞台成为唯一融合入口）：A/B 目录或 ZIP 上传 → 显式资源关联 → 规则方向 → 请求预览 → 显式端点配置与发送 → A/B/C 方案审阅 → 保存/导出。本机环回服务（`python -m app.fusion.server`）承载模型调用，密钥不落盘。详细说明见 `app/RELEASE-v1.4.0.md`。

- 已知边界：融合收益未证明（电工×画语 6 题：融合 4/6 vs 最佳非融合 5/6）；Windows/Android/iOS 原生包未交付；TS/React/Tauri/SQLite 迁移未实施

## [1.3.0] · 2026-09-20

离线 App 交付强化：冷启动、资料检索/编辑、保存、备份恢复全离线；`build.py`/`verify_build.py` 构建自检链（单文件离线版 + PWA 图标 + Service Worker 缓存指纹）。见 `app/RELEASE-v1.3.0.md` 与 `app/PRODUCT-ARCHITECTURE-v1.3.md`。

## [1.2.2] · 2026-09-20

UI/VI 三页状态与动效验证收口（R2 里程碑内的视觉版本）。见 `app/RELEASE-v1.2.2.md`。

## [1.2.1] · 2026-09-19

Web 稳定与恢复修复（限定本地浏览器环境验收完成，R1 里程碑）。见 `app/RELEASE-v1.2.1.md`。

## [1.2.0] · 2026-09-19

蓝白视觉体系落地与事件音频修复。见 `app/RELEASE-v1.2.md`。
