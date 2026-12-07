> **历史索引（原貌保留）**：这是 2026-12-08 完整项目导入公开仓之前，私有开发仓首页在导入时点的原貌。
> 内容未改写，仅把相对链接按本文件所在目录做了换算。其中「这里是 AI--boom 主产品仓库」等表述、
> 以及指向私有仓及其 CI 运行的链接，均为当时语境，对外不可访问。现行首页见 [README](../../README.md)。

# AI 闪光点 · 完整产品 / AI Flashpoint · Full product

这里是 **AI--boom 主产品仓库**，管理完整产品内容、调研、产品方案、UI/VI、技术架构、建设规划、独立离线 App 和交付记录。公开的 DSH 插件在独立仓库维护。

This repository owns the complete product, research, design, architecture, delivery planning and standalone offline application. The public DSH plugin has a separate repository and release cycle.

| 仓库 / Repository | 归属 / Ownership |
| --- | --- |
| [AI--boom](https://github.com/KratosLee-6/AI--boom) | 完整产品、规划、建设、独立 App / Full product, planning, implementation and standalone app |
| [dsh-plugin-spark](https://github.com/KratosLee-6/dsh-plugin-spark) | Spark 插件源码、DSH 接口、配套 Studio、插件测试与公开说明 / Plugin source, DSH integration, companion Studio, tests and public documentation |

**先读 / Start here:** [产品总览与建设路线](../../05_建设规划/26-产品总览与建设路线.md) · [仓库边界](../../REPOSITORY-SCOPE.md) · [当前 App 说明](../../app/README.md) · [产品架构方案](../../app/PRODUCT-ARCHITECTURE-v1.3.md)

## Windows 桌面版截图 / Desktop screenshots

| 首页 · 灵感花园 | 碰撞台 · Skill 融合 |
|---|---|
| ![首页](../../app/docs/screenshots/desktop-shell-home.png) | ![碰撞台](../../app/docs/screenshots/r3-collision-1440.png) |

当前产品版本为 **0.7.2**（唯一版本源：[app/VERSION](../../app/VERSION)）。2026-10-24 的发布记录、安装包信息与算法复用验收见 [CHANGELOG 0.6.0](../../CHANGELOG.md#060--2026-10-24--正式版对应公开仓库迭代-v110)；历史 0.5.0 发布说明仅作历史留档。

## 2026-09-25 审查修复收官 + M0 发布地基 / Audit fixes closed + M0 release foundation

**双轴代码审查修复全部落地**：按 Matt Pocock 双轴方法对 lightpack / app / app.fusion 审查发现的 P0×4（扫描器并发串台、分发物口径分裂、`~` 归一化缺失、owner 缺失反刷失效）+ P1×8 + P2×9 已全部修复，附 25 条新回归（[修复记录](../../07_代码审查/2026-09-25-修复记录.md)、[两轴报告](../../07_代码审查/2026-09-24-standards轴.md)）。

**M0 发布地基**（[34 号迭代路线](../../05_建设规划/34-正式版迭代路线.md) · [35 号 M1 执行清单](../../05_建设规划/35-M1执行清单.md)）：`app/VERSION` 单一版本源、`build.py --public-seed` 公开构建脱敏通道（`verify_build.py --public` 断言产物无私有内容）、`CHANGELOG.md`、**lightpack 230+ 断言首次进 CI**、CI 产出 `offline-app-public` 可分发包工件。

**发布回执**：`84500ca`（40 文件主提交）→ [App CI run 36145604005](https://github.com/KratosLee-6/AI--boom/actions/runs/36145604005) 三作业通过；`022f192`/`87fdc77`（CI 环境修复：Windows 输出编码、runner 依赖）→ [lightpack CI run 36146678741](https://github.com/KratosLee-6/AI--boom/actions/runs/36146678741) 全绿。完整回执见[开发日志](../../06_开发日志/2026-09-25-审查修复收官与M0发布地基.md)。

**当前版本：[0.5.0 正式版](../../app/RELEASE-v0.5.0.md)**（2026-09-25，机主指定版本号）——首个可分发正式版：审查修复全落地、性能达标、干净环境六步验收通过、分发包 + git tag `v0.5.0`。迭代路线与后续节点见 [34 号文](../../05_建设规划/34-正式版迭代路线.md) · [35 号 M1 执行清单](../../05_建设规划/35-M1执行清单.md)。

## 2026-09-24 架构图集更新 / Architecture update

新增[五张当前架构图](../../05_建设规划/archify-artifacts/index.html)：本机运行架构、完整包 Skill 碰撞流程、逐题证据审查时序、数据边界与融合验收状态。图集以当前工作区为依据，附[来源、哈希与独立图表验收](../../05_建设规划/archify-artifacts/README.md)；2026-09-17 愿景原图与原入口保持归档，不再当作当前实现。

[为什么现在是这个架构](../../05_建设规划/33-当前架构决策与演进边界.md)：逐项解释本地优先、模块化单体、规则与模型分工、证据独立、存储限制和插件边界，并列出后续升级的进入条件。[本次主线与架构交付回执](../../06_开发日志/2026-09-24-Skill碰撞主线与架构交付.md)单独记录提交、校验和 CI；下文「未发布」是图稿编制时状态，不替代后续回执。

**发布回执**：主线源码与图集已随 `1398a0e` 推送到 `master`；[本次 CI](https://github.com/KratosLee-6/AI--boom/actions/runs/35994012383) 三项作业通过，主 App / 融合浏览器分别 33 / 61 通过。随后补记的文档提交不改变该代码验收基线。

**状态边界**：碰撞对象是 Skill，模型只是分析后端。电工 × 画语实验包可下载，但原实验融合 4/6、最佳非融合 5/6，收益未证明；独立人工意见不自动完成验收。通用构建、隔离执行、持久任务与原生交付仍待建设。图稿编制阶段没有变更运行时，本次源码交付同时收录此前尚未提交的主线实现与测试；插件未变更，不能借用旧 CI 作新回执。

## 2026-09-21 产品更新 / Product update

**v1.4.0 审计修订：完整材料、可解释方向、模型方案与异常恢复。** 本轮完成双轴审计整改，补充 3 项 Python 与 5 项浏览器回归，并记录 4 张合成材料实机截图。读取失败明确阻断，证据查看保留焦点，发送回执丢失按请求编号恢复。

**Audit revision:** package-aware model fusion gains explicit read failures, stable evidence-review focus, and lost-acknowledgement recovery. New regression tests and four real-interface captures document the change. Screenshots use synthetic fixtures and a mock model; real-model usefulness remains unverified.

[功能、界面与截图 / Features and screenshots](../../app/docs/UPDATE-2026-09-21.md) · [审计与测试 / Audit and validation](../../app/docs/AUDIT-2026-09-21.md) · [启动说明 / Run the App](../../app/RELEASE-v1.4.0.md) · [发布回执 / Delivery receipt](../../06_开发日志/2026-09-21-融合审计修订发布回执.md)

已发布代码 `1037203`：Windows、Ubuntu、浏览器 CI 全部通过（运行 `35607544657`）。 / Published code: all three CI jobs passed; the receipt binds results to the exact commit.

![模型融合方向 / Model-fusion directions — synthetic test content](../../app/docs/screenshots/audit-2026-09-21/directions-desktop.png)

## 内容导航 / Contents

| 目录 / Directory | 内容 / Content |
| --- | --- |
| [00_调研](../../00_调研/) | 调研计划、产品结构与研究资料 / Research and product exploration |
| [01_市场调研](../../01_市场调研/) · [02_竞品](../../02_竞品/) · [04_市场空白](../../04_市场空白/) | 市场、竞品、机会 / Market, competitors and opportunities |
| [03_技术架构](../../03_技术架构/) | 技术边界与架构辨析 / Architecture analysis |
| [05_建设规划](../../05_建设规划/) | 产品总纲、建设路线与历史交互原型 / Product plans, delivery gates and historical prototypes |
| [app](../../app/) | 独立离线 Web App、设计规格、构建与测试 / Standalone offline web app, design, build and tests |
| [lightpack](../../lightpack/) | 终端分发与扫描实验 / Terminal distribution and scanning experiments |
| [shanguangdian](../../shanguangdian/) | 早期采集与页面构建代码 / Earlier collection and page-building code |
| [skillhub-skill](../../skillhub-skill/) | 其他技能资产；不是 DSH Spark 插件 / Other skill assets, separate from the DSH Spark plugin |
| [06_开发日志](../../06_开发日志/) | 交付与决策记录 / Delivery and decision records |

## 当前状态 / Current state

- 独立 App 的已记录交付是 **离线 Web v1.3.0**，见[发布记录](../../app/RELEASE-v1.3.0.md)。TypeScript/React/Tauri/SQLite 是后续产品化方案，不是已经完成的迁移。本轮已支持真实双 Skill 导入与离线声明比较；Windows、Android、iOS 原生安装包尚未交付。
- Spark 插件单独到 **v0.2.1**。插件的核心、浏览器和宿主验证只证明插件范围；它的版本号、SQLite 和 CI 结果不能用于宣称主 App 已完成相同能力。
- 历史方案保留当时语境；当前归属和实施顺序以新的产品总览为准，历史“已跑通”记录不自动成为今天的全产品验收。

**人工验收纠偏（2026-09-20）**：当前 v1.3.0 的声明比较未达到用户预期的技能包融合目标。后续优先实现完整包理解、模型辅助的目标驱动组合和实际产物验收，见 [纠偏规划](../../05_建设规划/28-Skill包语义融合与验收重规划.md)。该次调研没有接入模型或宣称融合已实现；后续底座实施状态见本页末尾更新。

**Manual acceptance correction:** v1.3.0 does not meet the intended package-synthesis goal. Complete package understanding, model-assisted composition and task-level validation now take priority; no model integration was performed in this research turn.

The standalone app's recorded delivery is offline Web v1.3.0. Native packages and the proposed framework/storage migration remain pending. Spark v0.2.1 is a separate plugin release; its evidence does not certify the full product. Historical documents retain their original context.

## 本地运行 / Run locally

Windows 可使用 [启动脚本](../../app/启动闪光点.cmd)，或直接打开 [单文件离线版](../../app/闪光点-离线版.html)。长期使用建议保持固定的本地服务地址；先查看 App README 中的数据与离线边界。

Use the Windows launcher or the self-contained offline HTML. Prefer a stable local server address for ongoing use; read the app's storage/offline limits first.

在仓库根目录执行 / From the repository root:

```sh
node --test app/runtime.test.cjs app/app.test.cjs app/storage.test.cjs
python app/verify_build.py
```

构建命令为 `python app/build.py`，依赖与 seed 说明见 [App README](../../app/README.md)。v1.2.1 已完成数据恢复迭代，详见发布记录。

Build with `python app/build.py`; prerequisites and seed behavior are documented in the app README. See the v1.2.1 release record for the completed recovery iteration.

**联网融合底座（2026-09-20）**：已新增[目录/ZIP 清点、文本快照、模型调用与证据校验 CLI](../../app/fusion/README.md)，以及[真实上架包核查](../../00_调研/2026-09-20-电工与画语上架包核查.md)和[后续交付节点](../../05_建设规划/29-联网语义融合底座与交付节点.md)。两包关键教学正文尚未提供；底层通过合成测试与本机模拟接口测试，未调用真实推理模型，未接入 GUI，未验证融合价值。

**Online synthesis foundation:** package inventory/text snapshots, model transport and evidence-validation CLI are implemented. Real-provider, UI and synthesis-value acceptance remain pending; source corpora are missing from the inspected publication packages.

**源码定位纠正（2026-09-21）**：沿用户已提供路径的相邻源码目录，已找到电工正文与画语源 Skill/工具；先前上架包缺正文的结论不代表本机缺资料。后续输入以[完整源码定位补充](../../00_调研/2026-09-21-完整源码定位补充.md)为准，无需用户重复提供路径。 / Domain material and source implementations have now been located beside the supplied publication paths; the earlier package-only observation did not establish local absence.

**规则引导融合（2026-09-21）**：新增[可解释方向层](../../app/fusion/DIRECTION-RULES.md)，先用五类策略和明确计分提出探索方向，再要求模型采纳/调整/否决；不把分数当融合成功概率。[交互架构图](../../03_技术架构/diagrams/skill-fusion.html)由已安装的 Archify 生成，区分现有通路与规划，附[源图及验收](../../03_技术架构/diagrams/README.md)。真实模型质量、工作台接入、新包构建与价值对照仍待交付。 / The full product now has a deterministic directional prior and a validated interactive architecture artifact; actual model/value acceptance remains pending.

**2026-09-21 App 接入更新 / App integration:** 主产品已更新为 [v1.4.0](../../app/RELEASE-v1.4.0.md)，新增本机服务和 App「模型融合」操作链。当前交付状态以此更新与[接入目标验收](../../05_建设规划/30-App融合接入目标与验收.md)为准；此前 v1.3.0/CLI 段落保留历史语境。真实模型效果、新 Skill 执行和原生端尚未验收。

**2026-09-21 审计修订 / Audit revision:** 已完成融合增量的 Matt Pocock 双轴审查与整改，见[原始发现、复现、修复及测试记录](../../app/docs/AUDIT-2026-09-21.md)。本次不变更 DSH 插件仓库。
