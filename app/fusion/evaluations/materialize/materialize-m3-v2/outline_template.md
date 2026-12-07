# 信号增强的事实核查提纲模板

> 本模板由 `signal_outline_generator.py` 生成。模板中的每一条提纲项都附带**来源标注**和**验证状态**，确保提纲内容可追溯、可核查。

---

## 0. 元数据区

| 字段 | 值 |
|------|----|
| 提纲主题 | `<TOPIC>` |
| 生成时间 | `<TIMESTAMP>` |
| 输入证据条数 | `<EVIDENCE_COUNT>` |
| 已核实条目数 | `<VERIFIED_COUNT>` |
| 待核实条目数 | `<UNVERIFIED_COUNT>` |
| 综合可信度评分 | `<OVERALL_SCORE>` |
| 信号分级分布 | `<SIGNAL_DISTRIBUTION>` |

---

## 1. 总体可信度摘要

**综合可信度评级**: `<OVERALL_LEVEL>`（取 6 级信号分级：`SELF_TEST / SAME_OWNER / REPEAT / UNVERIFIED / VERIFIED / AUDITED` 中的最高级作为整体评级）

**关键事实可信度分布**:

- AUDITED 级: `<N>` 条
- VERIFIED 级: `<N>` 条
- UNVERIFIED 级: `<N>` 条
- REPEAT 级: `<N>` 条
- SAME_OWNER 级: `<N>` 条
- SELF_TEST 级: `<N>` 条

---

## 2. 提纲主体（按主题层级展开）

#### 1. `<OUTLINE_TITLE_1>` [可信度: `<LEVEL>` | 评分: `<SCORE>`]

- **核心论点**: `<ARGUMENT>`
  - 来源: `<SOURCE_ID>` → `<SOURCE_LOCATION>`（如 `evidence.001` 第 2 段）
  - 验证状态: `<VERIFICATION_STATUS>`（已核实 / 待核实 / 自证 / 同主体重复）
  - 信号类型: `<SIGNAL_TYPE>`
  - 关键数据/引用: `<QUOTE_OR_DATA>`

- **支撑论点 A.1**: `<SUB_ARGUMENT>`
  - 来源: `<SOURCE_ID>` → `<SOURCE_LOCATION>`
  - 验证状态: `<VERIFICATION_STATUS>`
  - 信号类型: `<SIGNAL_TYPE>`

- **支撑论点 A.2**: `<SUB_ARGUMENT>`
  - 来源: `<SOURCE_ID>` → `<SOURCE_LOCATION>`
  - 验证状态: `<VERIFICATION_STATUS>`
  - 信号类型: `<SIGNAL_TYPE>`

#### 2. `<OUTLINE_TITLE_2>` [可信度: `<LEVEL>` | 评分: `<SCORE>`]

- **核心论点**: `<ARGUMENT>`
  - 来源: `<SOURCE_ID>` → `<SOURCE_LOCATION>`
  - 验证状态: `<VERIFICATION_STATUS>`
  - 信号类型: `<SIGNAL_TYPE>`

- **支撑论点 B.1**: `<SUB_ARGUMENT>`
  - 来源: `<SOURCE_ID>` → `<SOURCE_LOCATION>`
  - 验证状态: `<VERIFICATION_STATUS>`
  - 信号类型: `<SIGNAL_TYPE>`

#### 3. `<OUTLINE_TITLE_3>` [可信度: `<LEVEL>` | 评分: `<SCORE>`]

- **核心论点**: `<ARGUMENT>`
  - 来源: `<SOURCE_ID>` → `<SOURCE_LOCATION>`
  - 验证状态: `<VERIFICATION_STATUS>`
  - 信号类型: `<SIGNAL_TYPE>`

（更多主题层级...）

---

## 3. 待核实信息清单（Unverified Items）

> 以下条目在 `evidence` 中存在但**未能完成可信度跃迁**，需在写作前补充验证。

| 编号 | 原始内容摘要 | 当前信号级别 | 来源 | 待验证问题 |
|------|------------|---------------|--------|-----------|
| UV-001 | `<CONTENT>` | `<SIGNAL>` | `<SOURCE>` | `<QUESTION_1>`；`<QUESTION_2>` |
| UV-002 | `<CONTENT>` | `<SIGNAL>` | `<SOURCE>` | `<QUESTION_1>` |
| UV-003 | `<CONTENT>` | `<SIGNAL>` | `<SOURCE>` | `<QUESTION_1>`；`<QUESTION_2>`；`<QUESTION_3>` |

**申诉纪律提示**: 任何信号级别低于 `UNVERIFIED` 的条目，若被引用至正式写作，必须：

1. 在文中显式标注 `[待核实·信号级别: <SIGNAL>]`；
2. 在文末"局限性"小节给出完整说明；
3. 不得在标题或结论性语句中作为唯一论据使用。

---

## 4. 补充问题清单（Follow-up Questions）

针对 `UNVERIFIED` 及以下条目自动生成的补充问题，供下游研究使用：

1. `<QUESTION>` — 关联证据: `<EVIDENCE_REF>`
2. `<QUESTION>` — 关联证据: `<EVIDENCE_REF>`
3. `<QUESTION>` — 关联证据: `<EVIDENCE_REF>`
4. `<QUESTION>` — 关联证据: `<EVIDENCE_REF>`

---

## 5. 信号级别跃迁记录

> 展示本次生成中信号级别发生变化的条目，遵循 A 的"权重涌现"原则：数据的真实价值决定升级路径。

| 证据 ID | 旧信号级别 | 新信号级别 | 跃迁依据 |
|---------|-----------|-----------|----------|
| `<EVIDENCE_ID>` | `<OLD>` | `<NEW>` | `<REASON>` |
| `<EVIDENCE_ID>` | `<OLD>` | `<NEW>` | `<REASON>` |

---

## 6. 写作使用约束

1. **可信度优先**: 提纲中标注为 `AUDITED` 或 `VERIFIED` 的论点可直接作为正式论据；标注为 `UNVERIFIED` 及以下的论点需配合 `[[复述自证据]]` 模式使用。
2. **来源标注不可省略**: 每一条论点必须保留 `SOURCE_ID` 与 `SOURCE_LOCATION`，下游写作模板据此完成引用。
3. **同主体自刷防御**: 标记为 `SAME_OWNER` 或 `SELF_TEST` 的论点不可作为独立证据使用；必须配合独立来源才能升级。
4. **重复证据处理**: 标记为 `REPEAT` 的条目仅作为佐证使用，不计入论点多样性统计。
5. **零成本规则应用**: 提纲中不存在"无来源即默认可信"的占位条目；任何空白都将以 `[需补充证据]` 显式标注。

---

## 7. 附注与生成器版本

- 生成器版本: `signal_outline_generator.py v1.0`
- 信号分级算法来源: 父技能 A（防刷信号计分）
- 提纲组织模式来源: 父技能 B（事实核查提纲）
- 模板版本: `outline_template.md v1.0`
