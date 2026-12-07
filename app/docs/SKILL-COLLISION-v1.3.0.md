# 双 Skill 碰撞使用说明 / Two-Skill collision guide

本功能读取两份用户明确导入的真实 Skill 文本，比较其中的声明并生成组合草稿。它不调用模型、不执行技能、不运行代码块、不访问引用链接。 / This feature reads two explicitly imported Skill documents and compares declared contracts. It does not call a model, run skills or follow referenced files and URLs.

## 立即体验 / Try it

1. 打开碰撞台，点击 **导入 Skill A**，选择本地 `SKILL.md` 或粘贴原文。
2. 点击 **解析并预览**。缺少输入、输出或约束时，可以展开补充声明，每行一项。检查后导入。
3. 用 **导入 Skill B** 加入第二份文件。两侧下拉框现在都是已导入的本地技能库；同一份内容不能与自己碰撞。
4. 点击 **碰一碰**，查看 A → B 同名声明、未决事项、组合草稿和验收清单。交换 A/B 可改变候选流程方向。
5. 选择 **保存组合草稿** 或 **导出 SKILL.md 草稿**。保存为“待处理”，不会自动标记执行成功。

Import A and B, review parsed declarations, then compare. Swap direction to explore a different workflow. Saved results remain unverified drafts with two parents; exports contain Markdown instructions and an acceptance checklist.

可使用两份原创示例：[本地证据整理](../examples/evidence-collector/SKILL.md) → [证据驱动提纲](../examples/outline-writer/SKILL.md)。它们分别声明输出和输入 `evidence.json`，适合验证首条流程。示例需要人工或 Agent 宿主执行，App 不会执行它们。

Two original example skills declare an `evidence.json` handoff. They are instructional examples, not evidence of a workflow executed by the app.

## 能识别什么 / Parsing contract

- 名称：简单 `name:` 文件头，或一级 Markdown 标题。简介：简单 `description:`、缩进多行值，或正文首段。
- 声明标题：`Inputs / 输入`、`Outputs / 输出`、`Constraints / 约束 / 限制`、`Steps / Workflow / Instructions / 步骤 / 工作流 / 执行步骤 / 调用流程`、`Dependencies / Requirements / 依赖 / 依赖项 / 依赖安装`。
- 每类最多 6 行声明，每行最多 280 字符。超出部分保留在完整原文中，但不参与规则比较，并显示警告。
- 单份文本上限 180,000 字符和 256,000 UTF-8 字节。代码块保留在来源中，不作为输入输出声明解析。
- 不提供完整 YAML、复杂 Markdown 表格、脚本依赖解析或语义提取。说明性长文没有规范章节时会报告缺失，允许人工补充。

The parser handles a deliberately bounded metadata and heading subset, not the entire YAML or Markdown specification. Unrecognized content stays in the source snapshot. Manual additions are explicitly labeled and included in its fingerprint.

## 规则与依据 / Rules and evidence

仅比较 A 输出与 B 输入的规范化文本是否同名：Unicode NFKC、去掉包裹整项的反引号、合并空白。保留大小写、下划线、通配符和标点的意义。名称一致也不保证字段、格式或运行环境兼容。

结果列出双方声明的原文行号、B 未满足的输入、两边的约束与依赖、原始步骤线索、建议执行顺序及验收清单。约束被并列呈现供人工检查，当前不自动推断语义冲突或互补性。

Matching names are candidate handoffs only. The generated draft retains line citations, missing inputs, both sides' constraints and dependencies, source steps and verification tasks. Semantic conflict detection and deep synthesis remain pending.

## 来源、版本和备份 / Provenance and backups

导入保存完整文本和 SHA-256。相同内容不重复入库；“创建新版本”保存新编号，不改原快照。组合草稿的双 parent 和来源指纹随备份导出；恢复时校验来源存在、内容与指纹一致、组合引用版本一致。

SHA-256 用于内容一致性检查，不是作者签名或可信认证。原版本仍在本地库；可按需要归档，但组合结果继续引用旧来源。下载的草稿只有引用 ID 和指纹，不包含所有来源文件；跨设备迁移请使用完整备份，或同时携带原始 Skill。

Source snapshots are immutable through the app's edit flow. Backups preserve both parent records and validate their fingerprints. A digest is an integrity check, not publisher authentication. A draft export alone is not a full source bundle.

## 后续 / Next

后续可增加可确认的结构化提取、模型辅助的互补/冲突分析、人工修订和执行验收。严格离线的语义分析需要另行交付本地模型适配与资源检查。本次没有宣称上述能力已经完成。
