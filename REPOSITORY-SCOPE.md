# 仓库归属与同步规则 / Repository ownership

生效日期 / Effective: 2026-09-20。依据：项目所有者明确要求完整产品与插件分仓。

> **2026-12-08 状态注记**：项目所有者决定将完整项目公开。本公开仓自此承载完整产品的快照——调研、架构、规划、日志、App、引擎与实验留档——**不含历史提交**；私有开发仓继续作为开发工作仓。下文第 4 条同步规则针对的是公开**插件**仓（dsh-plugin-spark），继续有效。个别服务器与收款的运营交接文档不属于公开内容。
>
> The complete project is published here as a snapshot (no commit history); rule 4 below still applies to the public plugin repository.

## 唯一归属 / Source of truth

| 内容 / Content | 权威位置 / Owner |
| --- | --- |
| 全产品愿景、用户流程、商业与市场研究 / Product vision, journeys and research | AI--boom |
| 完整 App 的 UI/VI、动效、音效、组件与跨端设计 / Full-app design and interaction | AI--boom |
| 独立 App、数据迁移、Windows/Android/iOS、构建与分发 / Standalone app, migration, native packaging | AI--boom |
| 全产品建设顺序、验收与发布记录 / Product roadmap and delivery evidence | AI--boom |
| Spark 引擎、DSH 工具、插件存储与伴随 Studio / Spark engine, tools, storage and companion Studio | dsh-plugin-spark |
| 插件安装、兼容、测试、许可证、公开示例与贡献指南 / Plugin installation, compatibility, tests and public examples | dsh-plugin-spark |

`dsh-plugin-spark` 不是主产品目录的公开镜像，其伴随 Studio 也不是完整 App 的原生版本。主仓库不复制一套插件源码。版本、测试、问题与提交分别追踪；跨仓库能力以固定提交和明确的适配契约对接。

The plugin is not a public mirror of the full product. Its companion Studio is not a native build of the full app. Do not maintain a second plugin source tree here. Track releases, tests and commits independently; integrate through explicit contracts and pinned revisions.

## 同步规则 / Synchronization

1. 主产品新增代码、规划、设计和建设日志提交本仓库；插件新增功能与宿主兼容提交插件仓库。
2. 跨仓库事项在两边各记本仓库负责的工作和对方链接，避免复制整份路线图造成双重版本。
3. 插件审计原文保留在插件仓库；主产品只记录来源、影响和待验证适配项。插件的 80/11 测试结果不得写成主 App 的测试结果。
4. 公开插件仅使用合成示例及经确认可公开内容。不将主产品 seed、客户材料、商业资料、本地数据库、密钥或完整私有规划复制过去。
5. 跨端产品计划仅在主仓库维护；插件可以保留宿主兼容性和自身数据备份的计划。

Product changes belong here; plugin changes belong in the plugin repository. Cross-repository work uses links and scoped responsibilities, not duplicated plans. Keep plugin audit evidence with the plugin. Public plugin examples must not contain private product/customer data. Native product planning belongs here; host compatibility and plugin backup remain plugin concerns.

## 本轮整理 / This change

已保留原目录与历史文件，新增产品入口与建设总览；将插件路线图中的完整 App 跨端计划收归主产品路线，插件侧改为边界说明。此次不迁移运行数据、不合并 Git 历史、不改变两个远端或仓库可见性。

Existing files/history remain in place. The product gains a central index and roadmap; the plugin roadmap now covers plugin deliverables only. No runtime data, Git history, remotes or repository visibility are changed.
