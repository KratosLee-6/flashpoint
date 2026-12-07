# V1 切片扩量预注册登记（48 号文 · 批次 V1）

> **登记时间：2026-11-12** · 跑臂之前写死 · 依据 46 号文纪律与 988ee14（v2 批次）先例。
> 本文件是预注册契约：跑批后不允许回头修改判定口径；判分器 sha256 在跑臂前冻结。

## 双通道冒烟（2026-11-12 实测）

| 通道 | 模型 | 结果 |
|---|---|---|
| DeepSeek | deepseek-v4-pro | ✅ 固定 JSON 测试句干净返回（充值已到位） |
| DeepSeek | deepseek-chat + json_mode | ⚠️ 正文被 `<\|endoftext\|>` 污染——**跑批避开此组合** |
| MiniMax | MiniMax-M3.1-Flash | ✅ 1.3s |

## 判定（预注册，跑臂前写死）

- **judgment A**（判别性）：派生切片冻结判分器对 `derived_NE`（fusion 臂+切片，材料差异=plan 机制字段内的父包证据引文）与 `model_only` 臂判分存在区分 —— 具体口径：**若任一臂出现 score>0 的运行，其分布须集中在单一臂**；双臂全零 = 该包对「不判别」（如实入档，不算失败也不算成功）。
- **扩量判定**（48 号文 V1 通过条件）：≥5 包对中 judgment A 在 **≥3 对**复现（与 7b52436 难度校准诊断一致）；MiniMax 对照列方向一致或分歧可解释。
- **只报告不宣称**（41 号文纪律）；判分器非独立真值（46 号文 §3 披露口径）。

## 包对与状态

| # | 包对 | 判分期望的泄漏面 | 状态 |
|---|---|---|---|
| 1 | install-consent-gate（历史 cg 批次） | — | ✅ 已有：de 2/2 vs mo 0/2 |
| 2 | signal-delivery-audit-v2（历史 v2 批次） | — | ✅ 已有（988ee14） |
| 3 | isolation-honesty（历史 ih 批次） | — | ✅ 已有（judgment B 形态） |
| 4 | **consent-default-deny × package-permission-design**（本轮新对①） | 声明式清单字段→人话清单的翻译规则、默认拒绝/越界判定条件——只存在于两包证据引文 | 碰撞进行中（collide-cdp-ppd-20261112） |
| 5 | **flashpoint-defense-suite × sandbox-design-discipline**（新对②） | 防御控制矩阵与沙箱逃逸判据——只存在于两包证据引文 | 待第①对收口后跑 |

## 执行参数（与历史批次对齐）

- 端点/模型：`deepseek-v4-pro` @ `api.deepseek.com`（thinking=disabled，max_tokens 32768，timeout 1800）
- 驱动：`tools/five_arm.py --arms fusion,model_only --stage 1 --n 5 --orientation <C 或按碰撞结果>`（--arms 为 2026-11-12 新增，只过滤执行臂，纪律不变）
- 判分器：预写 + 可证伪性检查（空骨架必须 FAIL）+ sha256 冻结后跑臂；`--grader-file` 指定，不运行时生成
- 留档：`evaluations/five-arm/slice-v1-<对名>/{fusion,model_only}.json`（five_arm 结构）+ 判分器三件套入库
- MiniMax 对照：每对 fusion 臂 ×1（`--tag mmx`，订阅额度）

## 已知纪律重申

- 泄漏守卫：model_only 臂 plan 不得含 new_mechanism/workflow/contribution/ablation/gaps_to_fill（arm_plan 内置断言）；
- 鉴权/配额死亡不写留档（write_guard 内置）；
- 失败如实计 0 分，不重试到过；fix_rounds/grader_rounds 本轮 = 0（与 v2 批次口径一致）。
