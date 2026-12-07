# 质检信号分级映射表（grade_mapping.md）

> 本表是 `qc_signal_ledger.py` 的分级依据，也是「质检通过」从自我声明改造为可信信号账本的核心契约。

## 一、分级总览

| 等级 | 名称 | 定义 | 是否可兑现「已达标」 | 分值 |
|:---:|:---|:---|:---:|:---:|
| 0 | UNVERIFIED | 无任何证据，或证据不可读/不可复现 | 否 | 0 |
| 1 | SELF_TEST | 仅由执行改写的同一模型口头自报，无外部取证 | 否 | 1 |
| 2 | RERUN | 带一次数值复跑（脚本/量化清单），有数据可查 | 是 | 4 |
| 3 | CROSS_TASK | 跨任务/跨模型的数值证据，可跨任务涌现加权 | 是 | 10 |

## 二、字段契约

每个质检信号（QC Signal）必须包含以下字段，缺一不可：

```
{
  "task_id": "string",            // 任务唯一标识
  "check_item": "string",         // 四层清单中的具体条目（如 D1 连接词密度）
  "raw_statement": "string",      // 原始自报（含口头「已检查」等）
  "evidence": {
    "type": "none|script|manual_quant|third_party",
    "data": "string",             // 数值或证据路径
    "rerun_count": int,           // 该证据的复跑次数
    "weight_source": "default|derived"  // 权重来源字段，如实标注
  },
  "grade": "UNVERIFIED|SELF_TEST|RERUN|CROSS_TASK",  // 由映射规则自动判定
  "timestamp": "string",
  "verdict": "FAIL|CONDITIONAL_PASS|PASS"
}
```

## 三、分级判定规则

### 3.1 UNVERIFIED（不可兑现）
- `evidence.type == "none"`
- 证据不可读（文件缺失/解析失败）
- `raw_statement` 为空或只含「已检查」等裸声明
- 任何字段缺失导致无法判定

### 3.2 SELF_TEST（仅自报）
- `evidence.type == "manual_quant"` 但 `data` 无具体数值（如「连接词密度合格」）
- 只有执行改写的模型自己给出的「已通过」结论
- 无脚本、无第三方、无复跑

### 3.3 RERUN（可兑现）
- `evidence.type == "script"` 且 `data` 含可复现数值（如 1.8 次/千字）
- 或 `evidence.type == "manual_quant"` 且 `data` 含具体数字 + 复跑次数 ≥ 1
- 必须有数值，不允许形容词

### 3.4 CROSS_TASK（跨任务涌现加权）
- `RERUN` 基础上，`evidence.type == "third_party"` 或存在跨任务共享的数值证据（如同一句在多个任务中被复检验证）
- `weight_source` 必须标 `derived` 且注明来源任务
- 加权公式见 `qc_signal_ledger.py`

## 四、权重来源字段（derived / default）

- `default`：本任务自身产生的证据，权重仅在本任务生效
- `derived`：跨任务涌现的间接证据，必须注明来源任务 ID 列表，否则自动降级为 `default`
- 任何 `derived` 权重未注明来源的，按 `default` 处理，不计加权
- 严禁将 `default` 伪装成 `derived`；发现则相关信号整体降级到 `UNVERIFIED`

## 五、兑现规则

| 等级 | 可兑现结论 |
|:---:|:---|
| UNVERIFIED | 不能产生任何「已达标」结论 |
| SELF_TEST | 不能产生「已达标」结论，只能产生「待复验」 |
| RERUN | 可产生「已达标」，但权重低于 CROSS_TASK |
| CROSS_TASK | 可产生「已达标」，且获得额外加权 |

## 六、边际递减与防刷原则

1. 同一个 check_item 的多次 SELF_TEST 累积分值按 `1 * log2(1 + count)` 计算，永远低于一次 RERUN（4 分）。
2. 同一 check_item 的同一次 RERUN 只计一次，重复提交不叠加。
3. 任何阶段的权重必须可以通过字段回溯来源，不能匿名。

## 七、与四层质检清单的映射

| 质检层 | 典型条目 | 最低可兑现等级 |
|:---:|:---|:---:|
| 用词层 | 禁用词清零、加粗清零 | RERUN |
| 句式层 | 短句占比 ≥ 30%、连接词密度 ≤ 3 次/千字 | RERUN |
| 内容层 | 第一人称、事实锚点 | RERUN |
| 可量化终审 | 数值指标 | RERUN |

> SELF_TEST 级只能用于「待复验」，不能作为最终通过依据。