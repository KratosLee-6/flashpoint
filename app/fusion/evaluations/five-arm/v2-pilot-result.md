# V2 试点结果：五臂全量首跑 + deepseek-flash 执行载体验证（2026-11-13）

> 48 号文批次 V2 试点 · 任务复用 V1 第①对切片（manifest-consent-gate，判分器 sha256
> `ef598424…` 冻结不变，参照包同）· **只报告，不宣称**。

## 背景

- 机主 2026-11-13 指示执行载体换 deepseek 最领先的 V4.1-flash（1017）——经账户模型清单
  核对，公开名为 **`deepseek-flash`**；探针全通（产品路径 0.9s，json_mode 正文干净，
  无 deepseek-chat 的 `<|endoftext|>` 污染前科）。
- 试点目的：①验证 flash 五臂全链执行力；②拿首个完整五臂数据看区分形态。
- 判分器生成仍用 v4-pro（flash 生成判分器 3 次「输出不完整」——冻结资产用强模型写，
  执行臂用 flash 的双模型口径由此定型）。

## 结果（五臂 × n=3，全部 graded，无超时无崩溃）

| 臂 | 材料 | 得分 |
|---|---|---|
| A_only | 母包 A（consent-default-deny）全文 | **0/7 ×3** |
| B_only | 母包 B（package-permission-design）全文 | **0/7 ×3** |
| concatenation | A+B 拼接，无桥接 | **0/7 ×3** |
| model_only | 仅任务语句 | **0/7 ×3** |
| **fusion** | 融合机制 + **父包证据引文**（V1 修复注入） | **7/7 满分 ×3** |

- 单次耗时 90–242s（flash）；五臂同批、判分器同冻结 sha、泄漏守卫全程生效。
- **首个完整五臂分层**：四材料臂全零、融合臂全满分——在「唯一变量=材料形态」纪律下，
  该任务的判别信号在五臂形态下成立且比 V1 双臂形态（fusion 2/5 vs mo 0/5）更干净。
- 诚实边界：①切片任务（非全量任务），判别条件三件套（V1 verdict）适用；②n=3 试点
  规模；③flash 与 v4-pro 的 fusion 稳健性差异（3/3 vs 2/5）是采样内观察，不下结论。

## 消耗

- flash 15 次（五臂×3）+ v4-pro 判分器生成 1 次（另 3 次不完整输出计费如常）
- 留档：`consent-default-deny--package-permission-design-v2pilotflash/`

## 放量口径（随本试点定型，写入 48 号文）

- 执行载体：**deepseek-flash**（机主 2026-11-13 指示）；判分器生成：v4-pro
- 3 包对 × 5 臂 × n=5 = 75 次 flash + 判分器生成 3 次 v4-pro + 碰撞（带证据引文质量闸）
- MiniMax 对照列降级为按对可选（2325s 长尾定性，48 号文风险段）
