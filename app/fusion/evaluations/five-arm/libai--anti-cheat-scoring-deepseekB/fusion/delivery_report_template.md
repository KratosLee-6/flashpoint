# 交付摘要 · 分级信号账本

> 本报告由改写在交付前依据信号账本自动生成。  
> 每条证据按映射表归级：SELF_TEST / UNVERIFIED / VERIFIED / AUDITED。  
> 无 VERIFIED 级证据时，交付结论只声明“已改”，不声明“已达标”。

## 一、结论

| 字段 | 值 |
|---|---|
| 结论级别 | 已改（无 VERIFIED 级证据）／ 已达标（含 VERIFIED 级证据） |
| 是否可兑现“已达标” | 是/否 |
| 报告生成时间 | `{{generated_at}}` |
| 账本文件 | `{{ledger_path}}` |

## 二、分级记分

| 证据类型 | 证据等级 | 来源 | 权重来源 | 原始次数 | 折价后记分 |
|---|---|---|---|---|---|
| `{{evidence_type}}` | `{{grade}}` | `{{source}}` | `derived` / `default` | `{{raw_count}}` | `{{discounted_score}}` |

> 权重来源解释：  
> - `derived`：由 derive_weights 从历史验收数据涌现。  
> - `default`：样本不足，按默认保守值记分，不硬凑。

## 三、分项解释

### 1. SELF_TEST 级证据
- 同会话自检记录，独立验证权重为 0。
- 同类自检多次累积按 log1p 边际递减计入。
- 示例：`{{self_test_examples}}`

### 2. UNVERIFIED 级证据
- 只跑清单、不带数值的口头验证声明。
- 不产生“已达标”结论，只支撑“已改”。

### 3. VERIFIED 级证据
- 重跑 detect.py 取得数值证据，且计数与账本记录一致。
- 哈希或计数对不上即证据无效，不得记为 VERIFIED。
- 有效示例：`{{verified_examples}}`

### 4. AUDITED 级证据
- 人工抽查位。
- 通道未建时如实缺席，最高只到 VERIFIED。

## 四、无 VERIFIED 级证据时的降格声明

> 本轮交付未出现任何 VERIFIED 级证据，因此只声明：  
> **“已按本方向要求完成改写与质检流程，不声明已达标。”**

## 五、账本记录明细

| 时间戳 | 证据类型 | 等级 | 来源 | 实数值/哈希 | 是否有效 |
|---|---|---|---|---|---|
| `{{timestamp}}` | `{{evidence_type}}` | `{{grade}}` | `{{source}}` | `{{value_or_hash}}` | 是/否 |

## 六、回修与作废记录

| 原证据 ID | 作废原因 | 作废时间 | 重记证据 ID |
|---|---|---|---|
| `{{old_id}}` | 原文变动／回修后基线重跑 | `{{invalidated_at}}` | `{{new_id}}` |
