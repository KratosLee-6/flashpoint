# 分级记分映射表（Grade Mapping）

> 本文件定义 `qc_signal_ledger.py` 中所有等级、权重来源、边际递减映射与折算关系。
> 它是「改写质检信号账本」的权威常量表；代码只按此表执行，不内嵌魔法数字。

---

## 1. 信号等级（Signal Grades）

| 等级 | 标签 | 含义 | 默认权重 | 可否产生「已达标」结论 | 备注 |
|---|---|---|---|---|---|
| `UNVERIFIED` | ⚠️ | 跑了但未经过真验证 | `0.0` | ❌ | 伪验证样本必落此级 |
| `SELF_TEST` | 🧪 | 同一台机器自己跑通 | `0.0` | ❌ | 自检降权；不奖励「自己跑自己」 |
| `SAME_OWNER` | 👤 | 同一个人多台机器跑通 | `0.0` | ❌ | 防止换机器刷数 |
| `REPEAT` | 🔁 | 这台机器已经装过 | `0.0` | ❌ | 防止反复装 |
| `VERIFIED` | ✅ | 真装到机器 + verify 通过 + 哈希对上 | `1.0` | ✅ | 可兑现的基准信号 |
| `AUDITED` | 🏆 | VERIFIED + 抽查通过 | `1.2` | ✅ | 抽查通过后加权 |

**一票否决规则**：任何 `UNVERIFIED`、`SELF_TEST`、`SAME_OWNER`、`REPEAT` 级信号均不得产生「已达标」结论，无论累积分数多高。

---

## 2. 权重来源（Weight Source）

| 来源 | 含义 | 判定方式 |
|---|---|---|
| `derived` | 从数据中涌现计算 | 样本量 ≥ 最小样本阈值，且至少有一个 VERIFIED/AUDITED 信号 |
| `default` | 回退到默认权重 | 样本不足或数据异常，不硬凑 |

**字段标注要求**：每次计算权重后，必须在结果中如实标注 `weight_source` 字段为 `derived` 或 `default`，不得省略或伪造。

---

## 3. 边际递减映射（Saturation Mapping）

**核心原则**：只封「权重」封不住「影响力」——系数再小，乘个无界的数照样压过去。必须叠加边际递减。

| 信号类型 | 映射函数 | 说明 |
|---|---|---|
| 真装 / 验证类（VERIFIED, AUDITED） | 线性 `n` | 真装保持线性，不递减 |
| 社交类（like, save, comment, share） | `log1p(n)` | 对数递减，刷 1000 个赞只得到 ~7 分 |
| 自检类（SELF_TEST） | 恒为 `0.0` | 零成本规则，结构上不可能漏判 |
| 同 owner 类（SAME_OWNER） | 恒为 `0.0` | 一票否决 |
| 重复类（REPEAT） | 恒为 `0.0` | 一票否决 |

**边际递减可观测判据**：重复自检累积记分必须低于一次带数值复跑（即 `sum(log1p(自检次数)) < 1 × 复跑数值`）。

---

## 4. 折算关系（Conversion Table）

| 原信号 | 折算后等级 | 折算条件 | 折算系数 |
|---|---|---|---|
| 自报通过，无 verify 数值 | `UNVERIFIED` | 缺少 `SCORE:` 输出 | `0.0` |
| 自报通过，有 verify 数值 | `SELF_TEST` | `terminal_id == owner == 本次执行` | `0.0` |
| 同 owner 多台机器 | `SAME_OWNER` | 该 owner 已有 VERIFIED | `0.0` |
| 已安装过 | `REPEAT` | `installed[]` 里有该包 | `0.0` |
| verify 通过 + 哈希对上 | `VERIFIED` | 真装 + 验证通过 | `1.0` |
| VERIFIED + 抽查通过 | `AUDITED` | 抽查机制通过 | `1.2` |

---

## 5. 已达标判定规则（Pass Criteria）

1. 至少存在一条 `VERIFIED` 或 `AUDITED` 级信号。
2. 不存在任何 `UNVERIFIED`、`SELF_TEST`、`SAME_OWNER`、`REPEAT` 级信号被错误地计入达标分数。
3. 最终得分 = Σ(等级有效信号 × 权重 × 映射系数)，其中无效等级映射系数为 `0.0`。
4. 伪验证样本必然被记 `UNVERIFIED` 或 `SELF_TEST` 级，且不产生已达标结论。

---

## 6. 字段真实性标注（Provenance Marking）

每次记录信号时，必须如实标注：

- `terminal_id`：终端标识
- `owner`：属主标识
- `pack_id`：包标识
- `grade`：信号等级（六选一）
- `weight_source`：`derived` 或 `default`
- `is_self_test`：是否自检
- `is_same_owner_existed`：是否同 owner 已有 VERIFIED
- `is_repeat`：是否重复安装

**禁止**：在缺少 verify 数值时标注为 `VERIFIED`；禁止将默认权重标注为 `derived`；禁止在样本不足时硬凑涌现权重。

---

## 7. 与 `qc_signal_ledger.py` 的接口约定

- `qc_signal_ledger.py` 中的 `GRADE_MAP`、`WEIGHT_SOURCE_MAP`、`SATURATION_MAP`、`CONVERSION_MAP` 必须与本文件完全一致。
- 任何等级、权重、映射关系的修改，必须同步更新本文件与代码中的常量表。
- 测试用例 `tests/test_signals.py` 必须覆盖本文件所有映射关系。
