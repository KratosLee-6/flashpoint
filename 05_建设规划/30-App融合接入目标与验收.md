# App 融合接入目标与验收 / App fusion integration goal

设定日期：2026-09-21。归属：AI--boom 完整产品。用户目标：持续迭代，直到融合流程接入 App。

Goal: deliver an operable App flow from complete Skill inputs to reviewed, saved model proposals. Product and plugin work remain separate.

## 本轮目标 / Scope

用户无需命令行即可在 App 内填写两个 Skill 的本机目录/ZIP、关联共享资源、检查规则方向和请求全文、选择模型并确认发送、查看 A/B/C 方案、保存或导出结果。启动本机服务后其余操作在 App 内完成。

App integration is distinct from certifying arbitrary Skill combinations or automatically producing a runnable new Skill. Model quality and task-level value need separate real-provider and domain evaluation.

## 节点与完成条件 / Gates

| 节点 | 可执行交付 | 验收标准 | 当前状态 |
| --- | --- | --- | --- |
| G1 材料接入 | A/B 主根 + 显式文件/目录挂载 | 不隐式扫描父目录；冲突/越界/超限拒绝；保留来源与缺口 | 已实现，合成测试与真实目录本地清点通过 |
| G2 本机服务 | 回环 App host + 准备/预览/作业接口 | 同源与会话校验；只服务列明的 App 静态文件；不公开源目录 | 已实现，真实 HTTP 集成测试通过 |
| G3 App 操作链 | 模型融合工作区 | 材料、预算、方向、完整请求、明确发送操作、A/B/C 方案 | 已实现，浏览器链路通过 |
| G4 状态与保存 | 重复发送保护、取消、错误、保存/导出 | 取消后丢弃迟到结果；假引用不成功；保存失败能恢复；密钥不持久化 | 已实现，故障与回归测试覆盖 |
| G5 可复现交付 | 启动脚本、v1.4.0 说明、架构图、CI | 本地与远端检查通过后发布主产品提交 | 已完成：实现提交 ada0709 的 Windows、Ubuntu、browser CI 全部通过 |

这些完成条件针对可检验的行为，不承诺任意两种 Skill 必然产生有价值的新能力。

## 验收方法 / Evidence method

- Python：原有包/规则测试 + 本机 HTTP 服务测试，使用合成材料与模拟供应商。
- Browser：App 原有 32 项回归 + 新融合浏览器套件；新套件使用真实生产服务接口与本机模拟模型。
- Build：复用既有 seed，检查单文件嵌入与缓存指纹；不把私有 seed 放入截图。
- Archify：新版 [App 架构](../03_技术架构/diagrams/app-fusion.html)独立交付；保留前一版 CLI 阶段图和回执。
- Real source inventory：电工 9 项、画语与关联资源 20 项；只读本地快照，没有外部模型调用。

The test model is explicitly synthetic. Tests establish integration and failure behavior, not semantic quality. Real-source snapshots stay in a Git-ignored local directory.

## 已知边界与下一目标 / Remaining product gates

1. 真实模型验收：由用户选择端点、模型和源文本发送范围后，执行真实模型任务；目前没有配置或调用真实供应商。
2. 大包理解：当前预算超限会停止，尚无自动检索/摘要。压缩第三方库可能显著扩大上下文，须审查挂载范围并保留依赖缺口。
3. 新 Skill 构建与效果验证：把已审查方案落实为必要脚本/资源/测试；同任务五基线比较及分别移除 A/B。当前只生成与保存方案。
4. 长期产品化：持久任务、原生密钥库、多人服务及 Windows/Android/iOS 原生安装包；现阶段为本机 Web App + Python 服务。

The next product goal is real-model and task-level validation, followed by candidate construction. These are not concealed prerequisites for operating the current proposal flow, and are not claimed as completed by integration tests.

操作指南：[v1.4.0 发布说明](../app/RELEASE-v1.4.0.md)。

## 完成回执 / Completion receipt

2026-09-21：App 接入工程目标完成并推送至 AI--boom/master。实现提交 `ada07098f00109ec4088bb7497811ff8ca6aa1ea`，GitHub Actions run `35595438759`，三个作业全部 success（最后作业于 2026-09-21 11:43:41 UTC 完成）。该回执仅确认上述 G1–G5 的工程接入范围。真实模型、候选执行与价值验收仍按下一目标推进。
