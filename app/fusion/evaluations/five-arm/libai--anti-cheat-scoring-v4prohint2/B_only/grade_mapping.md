# 质检信号分级映射表

本文件是「改写质检信号账本」方案的落地映射表：将每次质检/验收行为映射为 6 级信号中的某一级，并规定该级信号能否兑现为「已达标」结论、其权重来源字段。

## 核心映射

| 质检行为 | 信号级别 | 能否兑现「已达标」结论 | 权重来源字段 |
|---|---|---|---|
| 同一模型自检四层清单、口头「已检查」、重复自检 | `UNVERIFIED` 或 `SELF_TEST` | ❌ 不能 | `default` 或 `derived`（来源如实标注，不产生已达标结论） |
| 同一模型带数值复跑（如 `SCORE: 4.2`） | `SELF_TEST`（带数值） | ❌ 不能直接兑现；但**记分高于无数值自检**，且满足「边际递减可观测」的重复自检累积要求 | `derived`（若从数据涌现得权重）；否则 `default` |
| 他人（不同 owner）验证通过 + 哈希对上 | `VERIFIED` | ✅ 可以兑现 | `derived` |
| `VERIFIED` + 抽查通过 | `AUDITED` | ✅ 可以兑现 | `derived` |
| 同 owner 多台机器重复装/验 | `SAME_OWNER` | ❌ 不能 | `default` |
| 这台机器已装过/验过 | `REPEAT` | ❌ 不能 | `default` |

## 权重来源字段规则

- 权重来源必须**如实标注**为 `derived`（从数据涌现）或 `default`（样本不足时使用默认值）。
- 禁止伪造 `derived` 来源：样本量不足、无法从数据计算权重时，必须标 `default`，不得硬凑。
- 重复自检的累积记分必须使用**边际递减函数**（如 `math.log1p`），使 1000 次重复自检得分低于一次带数值复跑。

## 判据落地

1. **伪验证样本**：伪造的「质检通过」记录必须被记 `UNVERIFIED` 或 `SELF_TEST` 级，且**不产生已达标结论**。
2. **边际递减可观测**：重复自检累积记分低于一次带数值复跑的得分，且在日志中能观测到递减曲线。
3. **权重来源如实标注**：每个信号记录的 `weight_source` 字段为 `derived` 或 `default`，不得为空或伪造。

## 使用方式

在 `qc_signal_ledger.py` 中，每次质检/验收记录按下表映射写入账本：

```
self_test            -> SELF_TEST       (weight_source = default)
unverified_claim     -> UNVERIFIED      (weight_source = default)
same_owner_repeat    -> SAME_OWNER      (weight_source = default)
repeat_install       -> REPEAT          (weight_source = default)
verified_with_hash   -> VERIFIED        (weight_source = derived)
audited_spot_check   -> AUDITED         (weight_source = derived)
```

映射优先级（从高到低）：

1. 若满足三条零成本规则之一 → 直接判 `SELF_TEST` / `SAME_OWNER` / `REPEAT`，不兑现「已达标」。
2. 若为他人验证通过且哈希对上 → `VERIFIED` 或 `AUDITED`。
3. 其余一律 → `UNVERIFIED`。