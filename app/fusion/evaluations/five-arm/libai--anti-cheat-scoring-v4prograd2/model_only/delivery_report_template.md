# Delivery Report Template

## 1. 交付结论

| 字段 | 内容 |
|------|------|
| 任务编号 | `<TASK_ID>` |
| 交付物路径 | `<ARTIFACT_PATH>` |
| 交付时间 | `<ISO_TIMESTAMP>` |
| 执行模型标识 | `<MODEL_ID>` |
| 结论级别 | `UNVERIFIED` / `SELF_TEST` / `RERUN_VERIFIED` / `CROSS_CHECKED` |
| 是否达标 | `true` / `false` |
| 权重来源 | `default` / `derived` |

## 2. 质检信号账本摘要

| 信号条目 | 信号级别 | 计分值 | 权重 | 权重来源 |
|----------|----------|--------|------|----------|
| `<signal_id_1>` | `<level>` | `<score>` | `<weight>` | `<default/derived>` |
| `<signal_id_2>` | `<level>` | `<score>` | `<weight>` | `<default/derived>` |
| ... | ... | ... | ... | ... |

累计计分：`<total_score>`

## 3. 证据记录

### 3.1 自检证据（SELF_TEST 级）

- 描述：`<description>`
- 状态：仅记录，不构成达标结论
- 累次自检计分：`<self_test_total_score>`

### 3.2 复跑取证（RERUN_VERIFIED 级）

- 命令：`<command>`
- 输出摘要：`<output_summary>`
- 实测数值：`<measured_value>`
- 比对基线：`<baseline>`
- 是否一致：`true` / `false`
- 计分：`<score>`

### 3.3 交叉校验（CROSS_CHECKED 级）

- 校验方：`<checker_id>`
- 校验方法：`<method>`
- 校验结论：`<conclusion>`
- 计分：`<score>`

## 4. 等级判定说明

- `UNVERIFIED`：无任何可采信证据。
- `SELF_TEST`：仅有单次或多次自检声明，支持性不足。
- `RERUN_VERIFIED`：至少一次带数值复跑与基线一致。
- `CROSS_CHECKED`：由独立校验方确认结论。

## 5. 声明

本报告中的计分遵循 `qc_signal_ledger.py` 与 `grade_mapping.md` 所定义的规则。权重来源缺省时为 `default`，任何 `derived` 权重均须附有来源说明。
