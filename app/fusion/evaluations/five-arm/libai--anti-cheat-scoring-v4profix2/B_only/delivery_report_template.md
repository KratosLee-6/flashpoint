# 交付报告

## 任务信息

| 字段 | 值 |
|---|---|
| 任务编号 | {{task_id}} |
| 生成时间 | {{timestamp}} |
| 执行终端 | {{terminal_id}} |
| Owner | {{owner}} |

## 质量信号分级

| 级别 | 判定依据 | 本次命中 | 可否计入「已达标」 |
|---|---|---|---|
| `SELF_TEST` | 同一终端既执行又验收 | {{self_test_flag}} | ❌ |
| `SAME_OWNER` | 该 owner 已有 VERIFIED 及以上记录 | {{same_owner_flag}} | ❌ |
| `REPEAT` | 该终端已存在同一任务记录 | {{repeat_flag}} | ❌ |
| `UNVERIFIED` | 无数值复跑或哈希比对 | {{unverified_flag}} | ❌ |
| `VERIFIED` | 带数值复跑 + 哈希对上 + 三者之一非零成本规则触发 | {{verified_flag}} | ✅ |
| `AUDITED` | VERIFIED + 抽查通过 | {{audited_flag}} | ✅ |

## 验收结论

| 项 | 值 |
|---|---|
| 本报告结论 | {{conclusion}} |
| 信号等级 | {{signal_grade}} |
| 权重来源 | {{weight_source}} |
| 累计得分 | {{cumulative_score}} |

## 复跑证据

| 项 | 值 |
|---|---|
| 复跑命令 | {{rerun_command}} |
| 数值输出 | {{numeric_output}} |
| 哈希（算法：{{hash_algorithm}}） | {{hash_value}} |

## 说明

- `SELF_TEST` / `SAME_OWNER` / `REPEAT` 三条零成本规则为结构性强否决，命中任一即不计入「已达标」。
- `UNVERIFIED` 仅表示「运行过但缺乏可验证证据」，不产生已达标结论。
- 权重来源字段如实标注：`derived`（数据涌现）或 `default`（样本不足时退回默认）。
- 判定动作与账本落盘分离执行，落盘前必须完成本模板填写。