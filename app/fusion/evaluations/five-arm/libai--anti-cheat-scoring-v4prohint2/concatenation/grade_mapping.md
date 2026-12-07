# 分级记分映射表（信号账本的地面真值）

> 本表定义：一个「质检信号」在不同可信度层级下的折价规则。
> 配套实现：`qc_signal_ledger.py`（落盘与判定分离），`delivery_report_template.md`（交付格式）。

## 一、可信度分级

| 等级 | 标签 | 含义 | 能否产生「已达标」结论 |
|---|---|---|---|
| `UNVERIFIED` | ⚠️ | 声称已检查，但无任何可验证证据（口头声明、裸打勾） | ❌ |
| `SELF_TEST` | 🧪 | 自己跑一遍自己写的检查，未与外部证据交叉验证 | ❌ |
| `REPEAT` | 🔁 | 同一检查重复执行，但未换判据或未引入新证据 | ❌ |
| `VERIFIED` | ✅ | 带数值复跑：脚本重跑 + 数值一致 + 未改断言核对通过 | ✅ |
| `AUDITED` | 🏆 | VERIFIED + 独立主体验证（如人工抽查、第三方工具） | ✅ |

### 关键规则

1. **只有 `VERIFIED` 及以上才能产生「已达标」结论**。
2. `SELF_TEST` 和 `UNVERIFIED` 是「自我声明的别名」——不产生达标结论，也不累积分数。
3. `REPEAT` 是「同一证据换了件衣服」——不产生达标结论，且**在同一轮尝试内不重复计分**。

## 二、折价规则

### 原则：边际递减

> 重复自检的累积得分**永远低于**一次带数值复跑。

```
一次 VERIFIED = 1.0 分（线性）
一次 SELF_TEST = 0.0 分（不计分）
一次 UNVERIFIED = 0.0 分（不计分）
同轮内 REPEAT = 0.0 分（不计分，且不拉开差距）
```

### 数学表达

```python
import math

def _log_decay(n: float) -> float:
    """对数衰减：刷 N 次 SELF_TEST 也只得到 ~0 分，因为 floor(0) = 0。
    
    这里保留接口：如果未来要允许 SELF_TEST 获得极低权重，
    用 log1p 压到 0 附近；当前版本直接返回 0.0。
    """
    if n <= 0:
        return 0.0
    return math.floor(math.log1p(n) * 0.1)  # 当前权重 0，结果恒为 0

def grade_score(signal_grade: str, repeat_count: int = 0) -> float:
    """返回该信号的折价分数（当前版本只对 VERIFIED 及以上计分）。"""
    grade = signal_grade.upper()
    if grade == "VERIFIED":
        return 1.0
    if grade == "AUDITED":
        return 1.5
    if grade in ("SELF_TEST", "UNVERIFIED", "REPEAT"):
        return 0.0
    raise ValueError(f"未知信号等级: {signal_grade}")
```

## 三、权重来源标注

| 来源 | `source` 字段 | 含义 | 何时出现 |
|---|---|---|---|
| **derived** | `"derived"` | 从实际数据中涌现（例如：多个任务里 VERIFIED 信号确实预测了最终人工通过） | 样本量足够，权重有统计意义 |
| **default** | `"default"` | 冷启动预设，无足够数据支持 | 样本量不足，或首次运行 |

**强制规则：**

- `source` 必须显式标注，**不允许省略**。
- 一旦 `source == "default"`，结论必须写「基于预设权重，非数据涌现」——不得暗示有数据支撑。
- 数据充足后可从 `default` 迁移到 `derived`，但**必须**在账本中记录迁移时间与样本量。

## 四、判定与落盘分离

> 同步信号账本的结构设计（见 `qc_signal_ledger.py`）：

| 环节 | 职责 | 时长 |
|---|---|---|
| **判定** | 根据证据给当前信号定级（UNVERIFIED / SELF_TEST / VERIFIED / AUDITED） | 即时，无状态 |
| **落盘** | 把已判定信号写入账本（去重、累积、算分） | 幂等，可重复 |

**禁止**：在判定阶段就写账本；或在落盘阶段重新判定。每一轮质检结束时，先做完所有判定，再统一落盘一次。

## 五、成功判据的映射

| 判据 | 本表对应规则 |
|---|---|
| 伪验证样本被记 `UNVERIFIED` 或 `SELF_TEST` 且不产生达标结论 | 第一条「只有 VERIFIED 及以上产生达标」 |
| 重复自检累积记分低于一次带数值复跑 | 第二条「折价规则：边际递减」 |
| 权重来源字段如实标注 `derived` 或 `default` | 第三条「权重来源标注」 |
| 基线在任一判据上不达标而融合方案达标 | 第四条「判定与落盘分离」 |
