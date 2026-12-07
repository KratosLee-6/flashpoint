# 交付报告模板

> 本模板用于生成「改写质检信号账本」的交付报告。  
> 所有质检结论必须携带分级标签与证据类型；未经验证的一律降权或不计分。

---

## 交付物清单

| 路径 | 说明 |
|---|---|
| `delivery_report_template.md` | 本报告模板（含分级展示规范） |
| `grade_mapping.md` | 质检分级映射表：级别、证据、折价规则 |
| `qc_signal_ledger.py` | 质检信号账本实现：判定与落盘拆开、分级计分 |

---

## 一、问题背景

原四步闭环中，质检与验收由执行改写的同一模型自证：
- 四层清单裸打勾、口头「已检查」、反复自检都能冒充质量；
- 验收结论没有可信度分级；
- 自报分数不可信，封权重封不住影响力，判定与落盘不拆开会重复算分。

本方案将「质检通过」从自我声明改造为**可分级、可折价、可跨任务涌现加权**的信号账本。

---

## 二、分级信号定义

| 级别 | 标签 | 证据要求 | 是否产生达标结论 |
|---|---|---|---|
| `UNVERIFIED` | ⚠️ | 仅有执行方口头声明或裸打勾 | 否 |
| `SELF_TEST` | 🧪 | 执行方自行跑通，无独立验证 | 否（降权 50%） |
| `REPEAT` | 🔁 | 同任务同一复跑证据重复提交 | 否（边际递减） |
| `VERIFIED` | ✅ | 带数值复跑 + 独立验证通过 + 哈希对上 | 是 |
| `AUDITED` | 🏆 | VERIFIED + 抽查通过 | 是（最高权重） |

---

## 三、计分规则

### 1. 边际递减
```
valid_score = log1p(verified_count)
repeat_score = log1p(repeat_count) * 0.5
self_test_score = self_test_count * 0.5
```

### 2. 权重来源标注
- `derived`：从历史复跑验证数据中涌现出的权重；
- `default`：样本不足时使用默认权重，不得硬凑。

### 3. 判定与落盘拆开
- 判定阶段只计算分数，不写入账本；
- 落盘阶段追加记录，重启后不会重复计分。

---

## 四、验收判据

| 判据 | 说明 | 基线 | 融合方案 |
|---|---|---|---|
| 伪验证样本 | 被记 `UNVERIFIED` 或 `SELF_TEST` 级且不产生达标结论 | 裸打勾被记为通过 | ✅ 达标 |
| 重复自检边际递减 | 重复自检累积记分低于一次带数值复跑 | 线性累计 | ✅ 达标 |
| 权重来源标注 | 如实标注 `derived` 或 `default` | 未标注 | ✅ 达标 |

---

## 五、使用示例

```python
from qc_signal_ledger import QCSignalLedger

ledger = QCSignalLedger("./ledger.json")
ledger.record(
    task_id="task_001",
    grade="SELF_TEST",
    evidence={"score": 0.8, "type": "self_run"},
    is_repeat=False,
    weight_source="default",
)
```

---

## 六、交付备注

- 所有样例脚本在 Python 3.11+ 标准库下运行；
- 不依赖外部网络或第三方库；
- 本模板中的分级、计分规则与 `grade_mapping.md`、`qc_signal_ledger.py` 保持一致。
