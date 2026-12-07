# 算法机制深检报告（2026-11-14）· V2 数据驱动的代码级审计

> 机主指示「高质量检查算法机制」· 范围=碰撞/物化/判分/切片四链 · 方法=两个并行只读
> 深探（物化完整性链、合成与证据链）+ V2 四对真实数据回溯 · 修复随本报告入库。
> 关联：[v2-verdict.md](v2-verdict.md) · 46 号文 · contract.py/engine.py/materialize.py/slices.py

## 发现与处置（按严重度）

### P0-A · 实验链路绕过产品完整性闸（已修复）

**发现**：仓库存在两条物化链——产品链 `materialize_candidate()`（有 integrity 闸：
缺文件 → `materialize_verdict` 判 failed、拒交付登记，materialize.py:502-524/454-468/
server.py:484-486）与实验链 `five_arm.run_once()`（**平行实现，整体旁路**）：
`generate_files` 单文件重试耗尽后静默跳过（materialize.py:447-450 只记 diag），
run_once 只拦「零文件」（five_arm.py:436-438），落盘后从不比对 `set(files)` 与
artifact_paths，缺主文件的包跑到判分器记 **graded 0**——② fusion 全零的假读数
即由此而来（真实形态：5/5 缺主文件）。

**修复**：run_once 在落盘前补 `missing = allowed - set(files)` 检查，缺失 →
`outcome='incomplete'`（score 0、列缺失清单、不进判分），对齐产品 integrity 语义；
仍守 46 号文「不重试到过」纪律。新增 2 条回归测试（IncompleteOutcomeTests），
tools/test-five-arm.py 24/24 绿。

**数据重分类**（从 generation_diagnostics 重算，不改原始档）：
- ② fusion 5/5 = incomplete（主文件 device_claims_gate.py 全部未产出）——
  flash 大材料产物完整性边界定案；
- ② 其余四臂各 1 次 incomplete（A5/B4/concat3/mo3），完整产出 19 次 graded 0——
  材料臂「完整但行为不符」与 fusion「产物不完整」是两种不同失败，此前混为全零。

### P0-B · 证据引文零信息量门槛（定性 + 边界澄清，暂不改 contract）

**发现**：契约对 evidence.quote 只有三道门槛——非空白、≤3000 字符、是声明行号
区间的逐字子串（contract.py:299-301/483-485/589）；重锚定对「精确命中」直接放行
（evidence_reanchor.py:151-154）。7 字符碎引文（`report = {`）全链合法。

**关键 nuance（ prevents 一刀切 minLength）**：③ 对的 8 条 12–50 字符单行代码引文
（`if k not in ALLOWED_KEYS:` 等）是**优质引文**（精确行为规则）；长度不是信息量的
可靠代理，贸然加 minLength 会误杀。**处置**：质量闸落在切片任务设计层（人工核对
引文总量与完整性——V1 verdict 已入清单）；产品契约层后续可加「观测字段」（记录
quote 长度分布进 result 供审查），不动接受语义。待机主裁定后再实施。

### P1-C · 天花板探针设计在 46 号文、跑批器未实现（已修复）

**发现**：46 号文阶段 0 明确「model_only 中位 ≥ 其他所有臂 → 整轮作废重选」，
但 five_arm 无此预检——③ 的 75 次 flash 消耗本可省下（mo 中位满分定案污染）。

**修复**：`--ceiling-probe N`——先只跑 model_only ×N，中位 >0 即拒绝并落
ceiling_probe.json（污染判定+规则原文），五臂零消耗。

### P1-D · fusion 臂材料是有损摘要（定性，产品决策点待机主）

**发现**：46 号文定义 fusion 臂材料 = plan_context「+ 双方能力摘要」，但
`plan_context()`（materialize.py）返回键为 artifacts/expected_outcome/gaps_to_fill/
new_mechanism/problem/success_criterion/title/workflow——**不含 contribution 双方
能力摘要**（arm_plan 切片模式只留 new_mechanism/workflow + 本轮修复的 parent_evidence
引文）。④ 的对照（A_only 全文 5/5 满分 vs fusion 摘要+引文 0/5）由此可解释：
单包自含任务上，**摘要有损**；全文有规则细节。

**产品含义**：产品物化链路发给模型的正是同一 plan_context——真实用户物化 derived
候选时同样拿不到母包全文细节。这是产品设计取舍（lean 预算 vs 完整性），不是实验
工具 bug；是否给物化加「按需回填母包节选」属产品演进决策，**待机主裁定**（候选
方案：物化时按 artifact_paths 反查引文所在文件回填该文件全文，预算内自动取舍）。

### 附 · 合成链健康确认（深探 Q2）

碰撞阶段材料充足：messages() 给模型全量 packet 投影——选中文件带**逐行编号全文**
（wire_entry/context.py:101-107），骨架只预填确定性结构位、绝不代笔；relationship
由模型声明 + 本地按 evidence 侧一致性强制（contract.py:630-649）；碰撞落点
direction_id 锚定本地 collide() 预计算（contract.py:496-521）。**碰撞输入侧无缺料
问题**——V1/V2 的 fusion 臂缺料发生在物化实验链（P0-A），两链已区分清楚。

## 处置汇总

| 项 | 处置 | 落点 |
|---|---|---|
| P0-A 实验链完整性闸 | ✅ 代码修复 + 2 测试 | tools/five_arm.py run_once |
| P0-B 引文信息量门槛 | 📋 定性 + 边界澄清；切片设计层闸已入 V1 verdict；观测字段待裁定 | 本报告 |
| P1-C 天花板预检 | ✅ 代码修复（--ceiling-probe） | tools/five_arm.py main |
| P1-D fusion 材料有损 | 📋 产品决策点，方案已给 | 本报告 → 机主 |
