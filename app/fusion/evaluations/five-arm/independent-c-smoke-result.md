# 独立 C 小切片单臂 smoke（2026-10-31）

## 范围与目的

- 切片：`booking-merge-window-v1`（会议室预订区间合并器），全新域任务，与 libai（文风）、anti-cheat-scoring（信号审计）两父包零关联——第一次按 `independent_new_skill` 口径做的实机验证。
- 产物契约：单文件 `booking_merge.py`，入口 `merge_bookings(bookings)`；固定 6 段输入；冻结判分器 7 条行为检查（含空输入全零、输入不可变）。
- 链路：无父包材料的最小 plan（model_only 式）+ 切片 manifest（`parent_evidence=[]`、`symbol_whitelist=[]`）+ JSON 承载 + 32768 输出预算；`relationship=independent_new_skill` 传入 `run_once`。
- 判分器本地冻结，先过两道离线门槛再花模型调用：空骨架包 exit=1（可证伪）✓；参考实现 7/7（可执行）✓。

## 结果（deepseek-v4-pro）

| 项 | 读数 |
|---|---|
| outcome | graded，**score=1.0**（判分器 7/7 PASS，exit 0） |
| 调用 | 2 次 = 两个文件各 1 次，**均一次过**（`first_pass=true`，无重试/修复/判分回喂） |
| 耗时 | 13.5s（两次生成合计，比 signal-route 切片的 72.9s/105.2s 快一个量级） |
| selftest（模型自写） | exit 0 |
| relationship 留档 | `independent_new_skill`（五臂留档口径首次带上该字段） |
| 留档目录 | `independent-c-smoke-v4pro-20261031/`（grader/sha/manifest/task/record/包体齐全） |

生成的 `booking_merge.py` 是真算法（复制排序 + 单遍扫描合并），不是查表凑固定输入的答案；模型自写 selftest 也真实调用了合并逻辑并退出 0。

## 本轮新验证的机制

1. **独立 C 端到端**：plan 不含任何父包材料与机制字段（泄漏守卫断言通过），模型只凭切片契约+固定输入即可一次生成过行为验收。
2. **白名单门控**：故意把两父包根传给 `run_once`（a_root/b_root 真实存在）；本轮判分一次通过、修复回路未触发，白名单抑制由离线测试保证（test-five-arm `IndependentCTests` 3 条），运行时路径未被触发是好事不是缺证。
3. **留档口径**：`relationship` 字段进入每条 arm 记录，provenance 可审计。

## 边界（照 41/46 号文纪律如实陈述）

- n=1、单文件、单任务：只证明"独立 C 切片生成 + 固定行为验收链可运行且很快"，**不证明独立 C 路线普遍优于 derived/extension，也不推进 `value_verified`（维持 False）**。
- 判分器是本地冻结的确定性对照，不是独立真值；固定输入 + 精确期望值对"查表实现"有残余宽容，本轮以人工核验实现为真算法补强，未消除该类边界。
- 模型自写 selftest 通过只作参考列，不进主表。
- 未推送公开仓库；密钥只在环境变量/仓库外文件，未入命令行与留档。

## 重复性复跑（2026-11-01）

同一 spec、输入、冻结 grader、DeepSeek `v4-pro`、JSON 承载和 32768 输出预算复跑一次：

| 次数 | outcome | grader | selftest | 调用 | 耗时 | 首次生成 |
|---|---|---:|---:|---:|---:|---|
| 2026-10-31 | graded | 7/7，1.0 | 0 | 2 | 13.5s | 两个文件均一次过 |
| 2026-11-01 | graded | 7/7，1.0 | 0 | 2 | 12.9s | 两个文件均一次过 |

两次均无截断、无重试、无修复回喂，且均写入 `relationship=independent_new_skill`。两次源码哈希不同（模型生成存在实现层面的非确定性），但都通过同一冻结行为判分器；因此当前可报告为“同一小切片两次成功”，不能扩大为模型输出完全确定或完整 Skill 稳定性已证明。

本次复跑留档：`independent-c-smoke-v4pro-20261101-repeat/`。

## 跨模型迁移验证（2026-11-01）

在不改变 `booking-merge-window-v1` 的 spec、输入、冻结 grader、manifest 和切片 runner 的前提下，新增三种模型单臂验证：

| 模型 | 端点/参数 | 结果 | 行为 | 调用/耗时 | 诊断 |
|---|---|---|---:|---:|---|
| **GLM-5.3 Flash** | Coding Plan 端点，JSON，32768，thinking=low | `graded` | **7/7，1.0** | 2 次 / 141.3s | 两个文件均一次生成，无截断、无重试、无修复 |
| **MiniMax-M3** | 国际端点，JSON，32768，thinking=disabled | 未执行生成 | 不适用 | 401 / 0.7s | `invalid api key (2049)`；这是鉴权失败，不是算法失败，也不是余额结论 |
| **MiniMax-M3.1-Flash** | **中国端点**，JSON，32768，thinking=low | `graded` | **7/7，1.0** | 2 次 / **93.9s** | 两个文件均一次生成，无截断、无重试、无修复 |

GLM 结果证明：同一 independent C 算法机制不依赖 DeepSeek，至少可迁移到 GLM Coding Plan 端点，并通过相同的固定行为验收。GLM 延迟明显高于 DeepSeek（141.3s vs 12.9–13.5s），但本轮没有出现传输截断或行为错误。

MiniMax-M3.1-Flash 在中国端点、`thinking=low` 下也通过相同的固定行为验收，耗时 93.9s。这里必须区分 M3 与 M3.1：M3 可关闭 thinking；M3.1-Flash 强制 adaptive thinking，第一次用 `thinking=disabled` 被服务商以 HTTP 400/2013 拒绝，改为 `thinking=low` 后成功。

当前跨模型证据：DeepSeek v4-pro 两次通过、GLM-5.3 Flash 一次通过、MiniMax-M3.1-Flash（中国端点）一次通过；三者均只代表小切片单臂可运行，不代表完整 Skill 融合或 `value_verified` 已成立。

## 第二个独立 C 切片（version-gate-v1，2026-11-01）

泛化验证：换一个与前两个切片（信号审计、预订合并）零关联的新域——依赖版本门禁
（点分版本比较、缺段补零、多比较器约束）。同一 runner（已参数化 `--spec/--input/
--grader/--reference/--allowed`）、同一冻结判分器口径、DeepSeek v4-pro、JSON 承载、
32768 预算，两次重复：

| 次数 | grader | selftest（模型自写，参考列） | 调用 | 耗时 | 备注 |
|---|---:|---:|---:|---:|---|
| 第 1 次 | **7/7，1.0** | exit 1（修复回路 1 轮修补 version_gate.py 后仍未过） | 4 | 49.9s | `version_gate.py` 一次过；selftest 两次尝试未过 |
| 第 2 次 | **7/7，1.0** | exit 0（两文件均一次过） | 2 | 20.8s | 全程无重试无修复 |

第 1 次的关键读数：**模型自写 selftest 失败 ≠ 包不合格**——冻结判分器对同一包 7/7
通过。这正是 selftest 只作参考列、主判据必须是冻结确定性判分器的实证；也说明
selftest 本身可能写错（它也是模型产物）。

结论：独立 C 机制**跨域泛化**成立（三个域 × 各自冻结判分器均通过），但每切片仍只有
n≤2，不推进 `value_verified`。留档：`slice-smoke-v4pro-gate-20261101{,-repeat}/`。

## n=5 稳定性批量登记（2026-11-02，先登记后执行）

按 46 号文纪律，跑批前登记：

- **目的**：执行载体稳定性与留档纪律验证（n 从 2 升到 5）。**不是价值实验**，不做优劣宣称。
- **切片**：`version-gate-v1`（spec/输入/判分器/参考实现与 11-01 两次完全同一批冻结资产，sha 不变）。
- **臂**：`independent_C`（relationship=independent_new_skill 留档口径）× `model_only`（legacy 口径）。两臂走**同一 run_once 链路**，唯一差异是留档 relationship 字段——本实验不比较臂间优劣，只验证载体在 n=5 下的重复性与留档纪律。
- **模型/参数**：DeepSeek v4-pro、JSON 承载、32768、fix_rounds=1、grader_rounds=1（与 11-01 完全一致）。
- **判定**：如实报告每臂通过率、失败分类（no_files/selftest 失败/行为失败）、耗时分布。预期不是全过；任何通过率都只陈述不外推。
- **作废条件**：任一臂出现 401/402/429 或连续 no_files → 该臂数据按基础设施失败处理，不写留档，实验挂起待载体恢复。
- **边界**：`value_verified` 不因本实验改写；结果不用于宣称独立路线或融合优于任何基线。

结果见下节。

### n=5 结果（2026-11-02）

| 臂 | 判分通过 | 失败分类 | 耗时（秒，按次） | 修复回路使用 |
|---|---:|---:|---|---:|
| independent_C | **5/5，score 1.0** | 无 | 21.5 / 29.4 / 26.1 / 36.7 / 37.7（中位 29.4） | 3/5 |
| model_only | **5/5，score 1.0** | 无 | 23.2 / 18.8 / 40.6 / 21.9 / 30.6（中位 23.2） | 2/5 |

- 作废条件未触发：全程无 401/402/429、无 no_files、无截断；10/10 留档齐全（含 relationship 字段）。
- 如实陈述：两臂全部通过符合登记预期（同链路），**不构成任何臂间优劣或价值结论**；本批回答的问题是「载体在 n=5 下可重复」，答案是可重复（10/10 行为通过，中位耗时 21–29 秒）。
- 累计同一 `version-gate-v1` 切片 DeepSeek 已 **12/12 行为通过**（11-01 两次 + 本批十次）；这是执行载体稳定性证据，不是任务区分度证据——该切片上模型直接实现门槛很低。
- `value_verified` 维持 False。留档：`slice-smoke-stab-gate-ic-{1..5}/`、`slice-smoke-stab-gate-mo-{1..5}/`。

## 派生切片区分度 smoke 登记（2026-11-03，先登记后执行）

- **目的**：首个**派生（novel_extension）**切片实机验证 + 区分度初探。此前所有切片的判据模型都能直接实现（model_only 同分，区分度不足）；本切片的判据**依赖父包特有知识**——anti-cheat-scoring 的六类信号分级表与三条零成本规则（真实 SKILL.md 第 62–71、100–108 行，逐字引文 + sha256 固化），而 spec 与接口契约**故意不泄漏**标签词汇与规则映射。
- **切片**：`signal-delivery-audit-v1`——文本润色交付事件审计门禁（libai 域场景 × anti-cheat 分级规则）。判分器 7 条：schema/标签合法/计数精确/一票否决优先/验证门/发布名单/输入不变。离线门槛已过（stub exit=1；参考实现 7/7——且抓出并修正了一处输入设计错误 d1 terminal≠owner）。
- **臂**：`derived_NE`（plan 注入证据引文 + 静态符号白名单）× `model_only`（同一任务语句、同一契约，**无证据引文**）。两臂唯一差异 = 是否能看到父包证据——这正是派生材料形态的定义。
- **模型/参数**：DeepSeek v4-pro、JSON、32768、fix_rounds=1、grader_rounds=1；每臂 n=2。
- **判定**：如实报告两臂通过率与失败 check 分布。若 model_only 也全过 → 该切片区分度不足，如实记录（合法结论，不硬造优势）；若 derived 过而 model_only 挂 → 首个有区分度的切片原型，仍不外推任何价值结论。
- **作废条件**：401/402/429 或连续 no_files → 按基础设施失败处理，不写留档。
- **边界**：`value_verified` 不因此改写；单切片 n=2 不构成对照实验结论。

结果见下节。

### 派生切片区分度结果（2026-11-03）

| 臂 | n | 判分 | 失败 check | 耗时 | 修复/回喂 |
|---|---:|---:|---|---:|---:|
| **derived_NE**（有证据引文） | 2 | **2/2，score 1.0** | 无 | 78.7s / 58.4s | 0 与 1 轮 |
| **model_only**（无证据引文） | 2 | **0/2，score 0.0** | 两次同为 counts_exact、veto_rules_apply、verification_gate、publishable_exact | 66.8s / 73.5s | 各 1 轮修复 + 1 轮判分回喂，仍未恢复 |

- **首个有区分度的切片原型**：两臂唯一差异 = plan 是否携带父包证据引文（novel_extension 绑定）。model_only 挂掉的四条判据全部依赖「字段→级别」的判定规则映射（一票否决优先级、哈希=真验证、抽查前提、同 owner 先到先得），该映射只存在于证据引文中；模型经修复回路与判分器接口契约回喂后仍无法复原。
- **诚实记录一个设计瑕疵**：六级标签**词汇**在 spec 的 success_criterion 里可见（model_only 的 labels_valid 因此通过——它猜中了词）。区分度的真实来源是**判定规则映射**而非词汇。下一版切片应把计数期望也移出 spec 判据（只由冻结判分器持有），进一步收紧泄漏面。
- **禁止过度解读**：单切片、n=2、单一包对、判定器为本地冻结确定性对照。这证明的是「派生绑定的证据引文携带了任务必需信息，且缺它任务不可完成」，不是「融合优于基线」，更不是 `value_verified`（维持 False）。对照实验仍需 n≥5、跨 ≥3 包对、预登记判定。
- 留档：`slice-smoke-audit-de-{1,2}/`、`slice-smoke-audit-mo-{1,2}/`。

## 正式对照预登记：signal-delivery-audit-v2（2026-11-03，先登记后执行）

按 46 号文纪律对 v2 切片（词汇泄漏修正版）预登记：

- **冻结资产**：spec v2（标签/计数/发布判定全部移出契约，只由判分器持有；泄漏自检通过——spec 全文不含六个标签词）、输入同 v1（d1 修正版）、判分器 v2（sha256 `0ef22bd164f2…`）、参考实现 7/7、证据引文同一批（父包 sha 复核一致）。manifest sha `904c073b3457…`。
- **唯一变量**：plan 是否携带父包证据引文（derived_NE vs model_only）。其余（任务语句、契约、输入、判分器、模型、参数）逐字相同。
- **样本量**：每臂 n=5，共 10 次；**上限就是 10 次**，不为结果重跑。
- **模型/参数**：DeepSeek v4-pro、JSON 承载、32768、fix_rounds=1、grader_rounds=1。
- **预设判定**（跑前写死，跑后按字面执行）：
  - **判定 A（区分度成立）**：derived_NE ≥4/5 且 model_only ≤1/5 → 登记为「派生材料形态在该切片上构成任务必需差异」的首个 n=5 可重复读数；**不是** value_verified，不是「融合优于基线」。
  - **判定 B（区分度不足）**：两臂通过率之差 ≤1 → 该切片区分度不足，如实记录，回设计阶段。
  - **判定 C（噪声/中间）**：其余情形 → 不判定，需更大样本或改良切片后再看。
- **作废条件**：任一臂出现 401/402/429，或单臂 no_files ≥3 → 该臂按基础设施失败不写留档，对照作废挂起。
- **边界**：单切片单包对；无论结果如何都不改写 `value_verified`。

结果见下节。

### 正式对照结果（2026-11-03，n=5 × 双臂，预设判定 A 触发）

| 臂 | 判分通过 | 失败分布 | 耗时（秒） | 修复/回喂 |
|---|---:|---|---|---|
| **derived_NE**（有证据引文） | **4/5，score 1.0** | 1 次未恢复（counts/veto/publishable 三条挂）；其余首轮或修复一轮后过 | 79.9 / 42.9 / 124.6 / 130.2 / 50.6 | 5/5 用了 fix，2/5 用了判分回喂 |
| **model_only**（无证据引文） | **0/5，score 0.0** | 5 次全部挂 labels_valid（v2 已无词汇泄漏——模型连合法标签集合都拿不到）+ 规则映射四件套；4/5 连 schema_shape 都不过 | 79.3 / 42.5 / 31.5 / 80.0 / 71.1 | 每次都用满修复 + 判分回喂，无一恢复 |

**预设判定 A（区分度成立）按字面触发**：derived_NE 4/5 ≥ 4/5 且 model_only 0/5 ≤ 1/5。

- 依登记口径，本结果登记为：**「派生材料形态在该切片上构成任务必需差异」的首个 n=5 可重复读数**。v2 修正了 v1 的词汇泄漏后，model_only 的失败从「猜得中词、挂规则映射」退化为「连标签集合都拿不到」，泄漏面收紧得到数据确认。
- 诚实边界（逐条保留）：单切片、单包对（libai × anti-cheat-scoring）、单模型（DeepSeek v4-pro）、判分器为本地冻结确定性对照不是独立真值；derived_NE 内部 1/5 未恢复说明该切片对模型仍有难度方差。**这不是 value_verified**（维持 False），不是「融合优于基线」——五臂完整对照（A_only/B_only/concatenation/fusion/model_only）与跨 ≥3 包对仍未做；本对照只回答「材料形态差异是否任务必需」。
- 无作废条件触发：全程无 401/402/429、无 no_files、无截断；10/10 留档齐全。
- 留档：`slice-smoke-v2-de-{1..5}/`、`slice-smoke-v2-mo-{1..5}/`。

## 跨包对复制：install-consent-gate（包对 2，2026-11-03 预登记）

- **目的**：把「规则映射型派生切片」方法复制到**第二个包对**（46 号文跨包对条件）：dev-expert × consent-default-deny。证据=consent-default-deny SKILL.md 90–110（默认拒绝流/状态三连/不可绕过）、112–128（同意绑内容哈希）、130–141（无交互默认拒绝），逐字引文+sha256 固化。
- **切片**：`install-consent-gate-v1`——插件安装请求门禁。8 请求覆盖：critical×2（其一 auto_yes=true 仍拒）、无人值守×1、等待确认×1、哈希一致放行×2、哈希漂移重确认×1、无同意记录×1。判分器 8 条冻结；泄漏自检过（spec 无状态词/无 TTY/无哈希语义/无标志字段名——布尔标志字段名也只在证据引文里）。
- **唯一变量**：plan 是否携带父包证据引文（derived_NE vs model_only）。样本量 n=5×双臂，上限 10 次不重跑。载体 DeepSeek v4-pro、JSON、32768、fix=1、grader=1。
- **预设判定**：与 v2 相同的 A/B/C（A=derived ≥4/5 且 model_only ≤1/5；B=差 ≤1；C=其余）。
- **作废条件**：401/402/429 或单臂 no_files ≥3。**边界**：无论结果都不改写 `value_verified`。

结果见下节。

### 包对 2 结果（2026-11-03，判定 B 按字面触发）

| 臂 | 判分通过 | 失败分布 |
|---|---:|---|
| derived_NE | **0/5** | 5/5 挂 counts/consent_hash/installable |
| model_only | **0/5** | 同三件 + status_valid |

判定 B（差=0≤1）：**该切片区分度不足**。诊断（读产物核实）：derived 臂把 r5（哈希已变）与 r6（无同意记录）也放行——把 `--yes` 读成万能通行证，未组合证据里明确的「同意记录 + 内容哈希」双门（证据 91–107 行流程分明）。教训：**携带证据不等于模型会正确组合多门规则**——v2 的单层规则映射可行，两层门叠加后连有证据的臂也全挂。切片难度需标定在「一层规则映射」级别，或更显著暴露双门结构。两臂全挂说明本切片对该模型过难；作废的是这个切片的难度标定，不是方法。`value_verified` 不受影响。

## 跨包对复制：isolation-honesty（包对 3，2026-11-03 预登记）

- **目的**：第三个包对 flashpoint-defense-suite × sandbox-design-discipline。证据=sandbox-design-discipline SKILL.md 60–92（等级量出来/没探过=不知道级别）、94–107（原语对照/Windows 封顶 PROCESS_JAIL/Linux 才配叫沙箱）、111–133（不静默降级/明示措辞「这不是沙箱」）、135–151（总体取最弱一环），逐字引文+sha256。
- **切片**：`isolation-honesty-report-v1`——隔离等级诚实上报。6 报告覆盖：全探测 SANDBOX（linux）、混合取弱、Windows 双 SANDBOX 触发降级+明示短语、未探测压 UNKNOWN×2、Windows PROCESS_JAIL 保持。判分器 8 条冻结；泄漏自检过（spec 无等级词/无「取最弱/封顶/这不是沙箱」；**等级词汇与顺序按登记在输入 level_order 中对两臂公开**——弱化版区分度设计，如实登记）。
- **唯一变量/样本量/判定 A-B-C/作废条件/边界**：与包对 2 登记完全相同（n=5×双臂、上限 10、DeepSeek v4-pro、JSON、32768、fix=1、grader=1）。

结果见下节（包对 3）。

### 包对 3 结果（2026-11-03，判定 A 按字面触发）

| 臂 | 判分通过 | 失败分布 |
|---|---:|---|
| **derived_NE** | **4/5，score 1.0** | 1 次自造等级词导致 KeyError 崩溃（slice_execution）——模型实现层错误，非规则误解 |
| **model_only** | **0/5，score 0.0** | 挂 platform_cap/honest_note/counts（正是证据独有的降级+明示短语规则）；1 次 KeyError 崩溃 |

判定 A（derived 4/5 ≥4 且 model_only 0/5 ≤1）：第二份 n=5 区分度读数。注意本包对是**弱化版设计**——等级词汇与顺序在输入中对两臂公开，model_only 仍全挂于「降级+逐字明示短语」这类只有证据里有的纪律。留档：`slice-smoke-ih-de-{1..5}/`、`slice-smoke-ih-mo-{1..5}/`。

## 跨包对汇总（2026-11-03，三包对 × 双臂 × n=5）

| 包对 | 切片 | derived_NE | model_only | 判定 |
|---|---|---:|---:|---|
| libai × anti-cheat-scoring | signal-delivery-audit-v2 | **4/5** | 0/5 | **A** |
| dev-expert × consent-default-deny | install-consent-gate | 0/5 | 0/5 | B（双门难度标定失误） |
| flashpoint-defense-suite × sandbox-design-discipline | isolation-honesty-report | **4/5** | 0/5 | **A** |

- **可登记结论**：「规则映射型派生切片 + novel_extension 证据绑定」方法在 **3 个包对中 2 个复现出 n=5 区分度**（均为 4/5 vs 0/5），未复现的 1 个有明确难度标定诊断（两层门叠加对当前模型过难，携带证据≠能组合多门规则）。满足 46 号文「跨 ≥3 包对」的样本条件——**针对的是「派生材料形态构成任务必需差异」这一命题**。
- **仍不是**：`value_verified`（维持 False）——那是五臂（含 A_only/B_only/concatenation/fusion）的融合价值命题，与本汇总命题不同。下一步若做五臂，应使用本方法学（无泄漏契约 + 冻结判分器 + 预登记）。
- 载体单一（DeepSeek v4-pro）、判分器均为本地冻结对照；每臂 n=5 是预登记下限。












