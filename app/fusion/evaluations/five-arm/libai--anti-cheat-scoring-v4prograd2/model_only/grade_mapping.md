# Grade Mapping — 质检信号等级与记分映射

本文件定义 `qc_signal_ledger.py` 使用的等级判定阈值、权重标签与折价规则。所有等级名、字段名必须与账本实现逐字对齐；未列出的等级一律映射为 `UNVERIFIED`。

## 1. 等级定义

| 等级 | 含义 | 是否可产生达标结论 | 权重标签 |
|---|---|---|---|
| `VERIFIED` | 带数值复跑或独立取证，结果可复核 | 是 | `derived` |
| `SELF_TEST` | 仅执行方自检声明，无复跑数值 | 否 | `default` |
| `UNVERIFIED` | 无任何有效质检证据 | 否 | `default` |
| `FALSIFIED` | 证据与复跑结果冲突 | 否 | `default` |

## 2. 等级判定规则

1. 单一 `SELF_TEST` 信号不改变原等级，也不产生 `VERIFIED`。
2. 存在至少一条带 `rerun_value` 且与声明一致的信号，可提升候选等级至 `VERIFIED`。
3. 若任一带 `rerun_value` 的信号与声明值不一致，候选等级至少为 `FALSIFIED`。
4. 没有有效信号时，等级为 `UNVERIFIED`。

## 3. 记分折价

- 等级基础分：
  - `VERIFIED`: 10
  - `SELF_TEST`: 3
  - `UNVERIFIED`: 0
  - `FALSIFIED`: -5
- 边际递减：
  - 同等级第 1 条信号计 100% 基础分。
  - 第 2 条计 60%。
  - 第 3 条计 30%。
  - 第 4 条及以后计 10%。
- 判定单条 `VERIFIED` 的最低分阈值为 7 分；低于该阈值不得记为已达标。
- 所有 `SELF_TEST` 信号合计后强制除以 2，再与最终分相加。

## 4. 权重来源标注

- `derived`: 由有效复跑结果推导。
- `default`: 配置或人工兜底值。
- 未标注来源的权重在落盘时一律写为 `default`。

## 5. 与验收结论的关系

- 达标结论只能在等级为 `VERIFIED` 且最终分 ≥ 7 时写 `PASS`。
- 其余情况写 `NOT_PASS`，并保留等级、分数、最高权重来源字段。
- 不允许用多次 `SELF_TEST` 累加冒充 `VERIFIED`。