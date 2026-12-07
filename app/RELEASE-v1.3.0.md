# v1.3.0 · 真实双 Skill 的离线声明比较
# Real two-Skill import and offline contract comparison

2026-09-20 · AI--boom 主产品交付。DSH 插件仓库未改动。

此前 B 侧只有三个固定能力方向，结果只套用 A 的标题。现在 A/B 均可导入真实 Markdown 文本、查看解析预览并从本地技能库选择。分析读取两边的声明：候选衔接、缺失输入、约束、依赖、步骤线索与引用行号都来自本次文本。

Previously, B was a fixed template direction. Both slots now accept real imported documents. The deterministic comparison uses their declared inputs, outputs, constraints, dependencies and steps, with source line references.

## 交付内容 / Delivered

- 对称 A/B 选择器、文件/粘贴导入、解析预览、显式人工补充、交换方向。
- A 输出与 B 输入的同名声明比较；缺失信息明确保留为未决项。
- 可展开的组合 Skill 草稿、验收清单、Markdown 导出和复制。
- 保存为待处理草稿，双 parent、来源 ID、SHA-256 和未执行状态一起保留。
- 相同内容去重；来源编辑另存新版本；备份校验来源内容及组合引用版本。
- 导入失败、配额失败、跨窗口冲突及迟到文件读取保护；保留既有取消、静音导航、减少动态效果与离线更新保护。

Imported source snapshots and combination drafts remain local. Content fingerprints and both parents survive backup/restore; new versions do not mutate prior lineage. Failed or cancelled imports preserve existing records and editable input.

## 开始使用 / Start

[打开离线版](闪光点-离线版.html) → 碰撞台 → 导入 Skill A → 解析预览 → 导入 Skill B → 碰一碰。

[详细使用说明](docs/SKILL-COLLISION-v1.3.0.md) · [原创示例 A](examples/evidence-collector/SKILL.md) · [原创示例 B](examples/outline-writer/SKILL.md) · [测试与截图](docs/TESTING-v1.3.0.md)

示例是可供人工/Agent 执行的指令文本，并未由本 App 执行。未自动读取用户已安装的技能目录，也未把原有 1,154 条普通资料自动标记为 Skill。

## 验证与产物 / Verification and artifacts

- Node：44/44 PASS。
- 本地 Edge：32/32 浏览器场景 PASS。修正截图滚动位置后，相关 21 项重跑 PASS。
- 独立 HTML 内嵌资产及缓存摘要：PASS。
- 构建：`python app/build.py --reuse-seed`，保留原有 1,154 条内置资料。
- 独立 HTML SHA-256：`c6a19897021827d6631f987d332c9feb0ea396fd3d75280fc8106667b83a0652`
- 缓存摘要：`0b17a00f9acde52f`

## 明确边界 / Explicit limits

当前是**声明比较**：同名不等于语义、字段格式或运行环境兼容。没有模型推理、自动冲突理解、技能执行或“验证成功”的结论。解析器支持有界的常见标题和简单文件头，不是完整 YAML/Markdown 验证器；未知内容保留在原文，允许人工补充。

This release is contract comparison, not semantic synthesis or execution. Matching names do not certify compatibility. The parser is intentionally bounded. Model adapters, runtime validation and native packages remain pending.

版本号不代表整份 v1.3 架构方案完成：当前仍是 JavaScript 离线 Web App + LocalStorage；TypeScript/React/Tauri/SQLite 迁移及 Windows/Android/iOS 原生包尚未交付。R2 的大资料量性能和真机出口仍待验证。

升级前导出备份并关闭旧标签。源 Skill 新建版本后旧来源仍保留。下载单份草稿不包含完整来源文件，迁移整个工作区请使用完整备份。旧版 App 不具备新的来源完整性校验，回退前请额外保存当前备份。
