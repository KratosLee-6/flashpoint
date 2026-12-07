# 规则方向层 / Directional rule prior

状态：已接入 `prepare → preview → run` 命令行链路；尚未接入工作台 UI。规则是低成本、可解释的探索提示，不是语义理解、创新评分或成功预测。属于 AI--boom 主产品。

> **2026-09-24/25 注（双轴审查后的现状更正，原文保留作历史）**：
> ① 工作台 UI **已接入**（`app/fusion-ui.js` 渲染 `02 / DIRECTIONS` 面板，
> 含 `priority_points`、`score_breakdown` 与证据）；
> ② 包快照现为 **schema v4**（非本文 §版本指纹 所写 v2）；
> ③ 测试规模现为 **170 项**（非 §实证 所写 43 项；`python -m pytest app/fusion` →
> 170 passed / 2 skipped / 268 subtests，2026-09-25 实跑）。

Status: implemented in the CLI preparation/model pipeline, not yet in the workspace UI. Rules are cheap, explainable exploration hints, not semantic understanding or predictions of novelty and success.

## 数据流 / Data flow

```text
完整包快照 + 用户目标 + 已核实缺口
  → 文字线索与出处（非已验证能力）
  → 五类策略的双向匹配
  → 解释性计分、按方向保留有限候选
  → 将线索、依据、阻塞和完整文本一起交给模型
  → 模型逐项采纳/调整/否决，并提出 A/B/C 或拒绝该方向
  → 检查来源、建议 ID、阻塞状态、五基线与移除父能力的评测计划
```

The deterministic stage runs before the model. The model receives full supported source text alongside the hints, must review each suggestion, and may reject all of them. A rule miss is not evidence of incompatibility. The program validates the response contract; it does not establish semantic correctness.

## 第一版算法 / Initial heuristic

版本 `direction-rules-v1`，实现位于 `directions.py`。不训练新模型，不请求网络，不执行包中代码。

1. 按固定中英文词表识别知识、练习、教学、反馈、评价、视觉表达、生成、记录、校验九类文字线索。
2. 为每条线索保留文件、原始指纹、行号、原文与来源类型。可执行代码中出现某个词、甚至某个函数名，仍只证明静态出现，不能证明运行成功。
3. 明确的否定/占位词所在行不计为正向支持，单列供模型复查；测试/夹具目录不计为生产线索；超过 1500 字符的单行不参与便宜的线索扫描，但完整原文仍在模型输入中。
4. 分别尝试 A 作为任务方、B 作为贡献方，以及相反角色；双方都出现所需线索才创建规则建议。
5. 稳定排序，同一方向最多两项、总计最多六项；没有命中时返回 `needs_semantic_exploration`。重复堆砌词语不增加分数。

Bilingual lexical matching provides a deliberately limited prior. Every hint remains tied to exact source lines. Explicit placeholder/negative lines and test fixtures are excluded from positive support. Repetition does not inflate scores. Missing matches fall back to semantic exploration, not an automatic rejection.

| 策略 / Strategy | 双方线索 / Signals | 中间层提出的问题 / Question |
| --- | --- | --- |
| teaching-transfer | 知识/练习 × 教学/反馈 | 能否迁移讲解或反馈方法？ / Can teaching methods improve the target task? |
| visual-explanation | 知识/练习 × 视觉表达 | 应设计什么知识到图解的中间表示？ / What representation bridges knowledge and visual material? |
| feedback-loop | 练习/生成 × 评价/校验 | 哪种评价应该触发哪种后续调整？ / Which feedback maps to which adjustment? |
| tracked-learning | 评价/练习 × 记录 | 历史事件怎样改变下一次输出？ / How should history affect subsequent output? |
| grounded-artifacts | 生成/视觉表达 × 知识/校验 | 怎样构建有来源约束的新制作任务？ / How can artifacts retain source constraints? |

这五类策略是首批可调整假设，不是完整的创新方法分类，也未经过真实用户效果标定。初期聚焦知识、教学与内容制作。陌生领域、隐喻、复杂否定、图片/PDF 和动态代码可能漏检或误检，应由后续理解层处理。

The five strategies are an initial, uncalibrated product hypothesis. They focus on knowledge, learning and content workflows, not arbitrary domains. Metaphors, complex negation, unsupported media and dynamic code can evade or confuse the lexical prior.

## 计分规则 / Priority points

```text
priority_points
  = 4（双方线索门槛满足）
  + 2～4（每方最佳出处 1～2 分）
  + 0 或 2（目标中出现策略关键词）
  - 0 或 3（存在人工确认的材料缺口）
  - 0 或 1（存在未解析的字面文件引用）
```

每方出处：reference 正文或函数/类声明为 2，入口指令及其他支持文本为 1；这只区分检查线索的位置，并不宣称代码实现比文字 Skill 更有效。取每方最佳出处，不按出现次数累加。每项加减分以 `score_breakdown` 输出；并列时按稳定的策略/角色顺序排序。初始权重是工程选择，后续需要真实任务数据校准。

Each parent's strongest source location contributes 1–2 points. This ranks inspection hints, not the effectiveness of code versus instruction-only Skills. Points are not probabilities, similarity measures or capability ratings. All terms are exposed, ties are stable, and weights require later calibration.

已知缺口触发 `blocked_materials`，不因高分消失；未解析的字面引用是可见的核查项，尚不能确定它是否影响目标任务。模型如果沿用受阻建议，不能把它改成无阻塞候选。模型可提出独立方案，但须给出双方证据、解释偏离规则的原因，最终仍需人工/任务审查。

Audited material gaps remain blockers for adopted suggestions. Literal unresolved references stay visible as review items. An independent model proposal requires evidence and a rationale; semantic review still decides whether it genuinely avoids a dependency.

## 模型与程序的分工 / Model and program responsibilities

新增输出字段：

- `direction_reviews[]`: 对每个建议 ID 恰好回应一次 `adopt | adapt | reject` 和原因；拒绝全部也合法。
- `candidates[].direction_id`: 指向相同方向中已采纳/调整的建议，或者 `independent`。不允许假 ID、重复回应、使用已否决建议或将 A 向建议标为 B 向。
- `evaluation[].baselines`: A 单独、B 单独、机械拼接、相同模型只拿目标、融合五组。
- `ablation_checks[]`: 分别移除 A、B，说明将用什么任务检查预期损失。这是评测计划，不是已经发生的收益。

Every hint requires one review. Candidates link to an accepted hint of the matching orientation or explicitly depart from it. The contract now includes a model-only baseline and separate A/B removals. These remain evaluation plans, not measured benefits.

包快照升级为 schema v2。规则政策、提示词和输出契约均参与版本指纹，源内容、目标或政策变化后须重新准备并查看请求。程序会重新计算规则结果，防止改分后只重算外层哈希就绕过检查。指纹是完整性机制，不是签名认证。

Packet schema v2 binds the policy, prompt and output contract. Changes invalidate old prepared inputs. Recalculation detects altered scores even if the outer hash is recomputed. These hashes provide consistency, not publisher authentication.

## 本地使用 / Local use

```powershell
python -m app.fusion prepare --a "C:\Skills\A" --b "C:\Skills\B" --goal "明确用户和任务" --out app/.fusion-runs/rules/packet.json
python -m app.fusion directions --packet app/.fusion-runs/rules/packet.json --out app/.fusion-runs/rules/directions.json
python -m app.fusion preview --packet app/.fusion-runs/rules/packet.json --out app/.fusion-runs/rules/request.json
```

前三步均无网络。`run` 仍需用户指定真实端点与模型，本轮没有调用外部模型。

All three commands are offline. `run` still requires an explicitly configured endpoint/model; no real provider was called in this iteration.

## 实证与下一步 / Evidence and next gates

合计 43 项 Python 测试（24 项既有＋19 项方向层）覆盖双边要求、无匹配、否定/占位、测试夹具排除、词边界、中英命中、重复防加分、目标变化、策略限额、版本与改分、模型否决、假 ID、阻塞保留、五基线、移除父能力，以及规则进入模拟模型请求的完整链路。

43 Python tests cover extraction/ranking limits, provenance, version changes, model reviews/rejections, blockers, baseline requirements and mock-provider integration. They do not validate real-model understanding or product usefulness.

2026-09-21 本地实际读取电工 v1 源包 9 个文件与画语教师版 4 个文件，得到 6 个策略/角色匹配，经方向限额保留 5 个建议。单次本机 prepare 样本约 0.753 秒（含读取、指纹和重复校验），不是跨设备性能承诺。由于该单根输入尚未关联画语共享实现，五项均保留材料核查状态；原文与结果只存放在 Git 忽略目录。

A local source-package smoke run read 9 electrician files and 4 teacher-Skill files, matched 6 strategy/role combinations and retained 5 hints. One local preparation sample took about 0.753 seconds, not a general latency guarantee. Shared source integration remains incomplete and visibly blocked; private snapshots stay ignored by Git.

后续依次建设多根资源关联、模型辅助能力画像、真实方案审查、候选新包、受控任务执行与贡献对照。实时重算目前由 `prepare` 显式触发；文件监听、增量缓存、从真实评测数据调整权重尚未实现。政策先版本化迭代，不做未经验证的自动自我强化。

Next: multi-root source linkage, model-assisted profiles, real proposal review, package construction and task/ablation evaluation. On-demand recomputation works today; watchers, incremental caches and evidence-calibrated weights remain future work.
