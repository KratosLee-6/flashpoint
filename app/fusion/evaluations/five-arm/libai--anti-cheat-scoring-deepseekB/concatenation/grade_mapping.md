# 等级映射：质检信号账本（grade_mapping）

> 本文件定义把「质检通过」从自我声明改造成可分级、可折价、可跨任务涌现加权的信号账本的等级体系。
> 配合 `qc_signal_ledger.py` 使用。等级与权重口径在本文件与脚本中保持一致。

## 一句话

质检不是「过了 / 没过」的二值开关，而是分级记分：**自检降权、复跑取证才可兑现**。

## 等级体系

| 等级 | 标签 | 含义 | 能否产生「已达标」结论 | 积分规则 |
|---|---|---|---|---|
| `UNVERIFIED` | ⚠️ | 口头声明/裸打勾/无证据的质检 | ❌ | 记 0 分；仅留痕 |
| `SELF_TEST` | 🧪 | 同一次执行的模型自检，有清单勾选但无独立复跑 | ❌ | 累加，边际递减（见下） |
| `REPEAT` | 🔁 | 同一文本/同一版本的第 N 次同质复检 | ❌ | 不重复算分 |
| `VERIFIED` | ✅ | 带了数值复跑证据（脚本重新执行 + 数值前后对比） | ✅ | 一次兑现，线性记分 |
| `AUDITED` | 🏆 | VERIFIED + 独立抽查/样本比对通过 | ✅ | 兑现 + 额外加权 |

## 三条防刷规则（零成本、结构性）

| 规则 | 触发条件 | 一票否决 |
|---|---|---|
| **规则① 自检不算数** | 本次质检的执行者与被改写文本的生产者是同一模型实例 | 记 `SELF_TEST`，不产生已达标结论 |
| **规则② 重复不复算** | 同一 `text_id` + 同一 `revision` 已有同质质检记录 | 记 `REPEAT`，分值不增加 |
| **规则③ 判定与落盘拆开** | 质检结论与账本写入分开两个步骤 | 结构上不可能重复算分 |

## 记分模型

```
final_score = Σ(verified_events × weight_verified) 
            + Σ( self_test_events × self_test_discount )
```

- `verified_events`：每次带数值复跑通过的质检，线性记分。
- `self_test_events`：仅自检无复跑，累积记分，但**边际递减**：
  - `self_test_discount = log1p(n) / n`（n 为该文本块累计自检次数）
  - 即 1 次自检约 1 分，10 次自检约 2.4 分，100 次约 5 分——**重复自检累积分值远低于一次带数值复跑**。

## 等级入口映射

| 输入条件 | 等级 | 说明 |
|---|---|---|
| 无任何质检记录 | — | 不入账 |
| 口头声称「已检查」但无勾选清单 | `UNVERIFIED` | 只留痕 |
| 有勾选清单，全 `[x]`，无脚本复跑数值 | `SELF_TEST` | 降权记分 |
| 同一文本同一修订版，已存在 `SELF_TEST` 或 `VERIFIED` | `REPEAT` | 不增加分值 |
| 有脚本复跑数值 + 前后对比 | `VERIFIED` | 一次兑现 |
| `VERIFIED` + 独立抽查通过 | `AUDITED` | 兑现 + 加权 |

## 等级 → 结论映射

| 等级 | 交付结论 |
|---|---|
| `UNVERIFIED` / `SELF_TEST` / `REPEAT` | 仅报告质检状态，**不产生「已达标」结论** |
| `VERIFIED` / `AUDITED` | 产生「已达标」结论，可交付 |

## 权重来源标注（与脚本一致）

- `derived`：由跨任务样本从数据中涌现计算出的权重。
- `default`：样本不足或无法涌现时使用的保守默认权重（当前默认 `weight_verified=1.0, self_test_discount` 按边际递减公式）。
- 任何使用权重的记录必须标注 `source=derived|default`。

## 与 libai-skill 质检清单的挂接

| libai-skill 原质检层 | 对应等级入口 |
|---|---|
| 四层清单裸打勾，无脚本复跑数值 | 至少 `SELF_TEST`；若连勾选清单都没有，则 `UNVERIFIED` |
| 步骤3.1 重跑质检并给数值 | `VERIFIED` 候选（须满足防刷规则①） |
| A 模式 `diagnosis_report.json` + `qa_summary.md` | 可作为 `VERIFIED` 的落盘证据 |
| 同一文本同修订多次「再检一遍」 | `REPEAT`，不重复算分 |

## 达成判据（对应方案 success_criterion）

| 判据 | 账本行为 |
|---|---|
| 伪验证样本记 `UNVERIFIED` 或 `SELF_TEST` 且不产生已达标结论 | 通过 |
| 重复自检累积记分低于一次带数值复跑（边际递减可观测） | 通过 |
| 权重来源字段如实标注 `derived` 或 `default` | 通过 |
| 各基线在任一判据上不达标，融合方案达标 | 通过 |

## 使用方式

```python
from qc_signal_ledger import QCSignalLedger

ledger = QCSignalLedger("./data/qc_ledger.json")
ledger.record_self_test(
    text_id="txt_01",
    revision="r1",
    executor="model_A",
    producer="model_A",       # 同一模型实例 → 自检降权
    checklist=[...]
)
ledger.record_verified(
    text_id="txt_01",
    revision="r1",
    executor="model_A",
    producer="model_A",       # 仍满足规则①时降级为 SELF_TEST
    metrics={"connection_density": 1.8, ...}
)
```