# AI 闪光点架构图集

更新日期：2026-09-24。入口：[当前架构与历史愿景](index.html)。

架构取舍见 [为什么现在是这个架构](../33-当前架构决策与演进边界.md)。本页及冻结图稿的「本轮未提交 / 未发布」保留编制时语境；随后按用户授权推进的源码与图集交付，以 [独立发布回执](../../06_开发日志/2026-09-24-Skill碰撞主线与架构交付.md) 为准，不回写原实验或图稿。

## 本次更新的范围

本次使用本机安装的 **Archify 2.17**，新增五张当前状态图。图中的「已实现」指本机工作区代码具备的能力，**不是本次已发布、线上旧进程已更新或产品验收通过**。完整材料碰撞仍以包含 `SKILL.md` 的目录 / ZIP、已选 Skill 正文及显式资源映射为输入；不是任意项目都已能自动融合运行。

2026-09-17 的五张愿景图及五份源稿保持原样；旧入口逐字节保存在 [index-2026-09-17.html](index-2026-09-17.html)。终端触碰、云同步、繁殖权和分账等历史设想不作为当前实现承诺，也不重写当时的校验声明。

## 五张图怎么读

| 当前图 | 回答的问题 | 不能据此推断 |
| --- | --- | --- |
| [运行架构](2026-09-24/runtime-architecture.html) · [源稿](2026-09-24/runtime-architecture.json) | 碰撞台、本机服务、模型端点、证据及下载如何连接 | Python 服务是执行沙箱；插件已接入主 App |
| [完整包碰撞流程](2026-09-24/skill-collision-workflow.html) · [源稿](2026-09-24/skill-collision-workflow.json) | 材料清点、整文件选择、授权、候选与后续验收的顺序 | 候选分析会自动生成可运行 ZIP |
| [证据审查时序](2026-09-24/evidence-review-sequence.html) · [源稿](2026-09-24/evidence-review-sequence.json) | 三个审查接口如何只读核对原件并返回独立意见 | 保存意见等于身份核验、人工验收或原评分更新 |
| [数据去向与边界](2026-09-24/data-boundaries.html) · [源稿](2026-09-24/data-boundaries.json) | 哪些数据进入内存、发往模型、保存在本机或下载 | 已云同步、迁移 SQLite 或实现持久后台任务 |
| [融合验收状态](2026-09-24/fusion-acceptance-lifecycle.html) · [源稿](2026-09-24/fusion-acceptance-lifecycle.json) | 候选、实验包、模型对照、人工意见与收益确认有何区别 | v0.1 可下载就代表融合有效 |

运行图里的颜色主要表示组件类型，不表示验收状态；状态以标题、泳道和结论卡片文字为准。流程图下方的「待接通」及虚线属于未来建设。状态图主线表示验收顺序，不是已经自动跑通的流水线。

## 与当前代码和证据对应

本次来源是**含未提交改动的工作区**。Archify 的提交证据机制只核查固定提交内的文件，不能把未提交实现冒称为 HEAD 中的能力。因此本次没有填造 `meta.repository`，另外提供 [工作区来源指纹与定位](2026-09-24/source-evidence.json)。其中 `base_commit` 仅标识基底，文件 SHA-256 才绑定这次读到的工作区内容。

| 图中事实 | 工作区依据 |
| --- | --- |
| 来源读取与上传：目录、ZIP、已选正文；只读且不执行材料 | [packages.py](../../app/fusion/packages.py)、[server.py](../../app/fusion/server.py) |
| 分类、缺失引用、逐项上下文选择、全量清单与明确预算阻断 | [context.py](../../app/fusion/context.py)、[engine.py](../../app/fusion/engine.py) |
| 规则先验、模型辅助提出方向、贡献、机制和流程 | [directions.py](../../app/fusion/directions.py)、[contract.py](../../app/fusion/contract.py)、[DIRECTION-RULES.md](../../app/fusion/DIRECTION-RULES.md) |
| 连接检查独立于发送范围 / 费用确认；同源会话令牌 | [server.py](../../app/fusion/server.py)、[fusion-ui.js](../../app/fusion-ui.js) |
| 三个审查接口、精确引文、原件与多层指纹、独立意见 | [reviews.py](../../app/fusion/reviews.py)、[逐题审查说明](../../app/docs/HUMAN-REVIEW-2026-09-24.md) |
| 已登记实验包与报告的完整性校验和下载 | [deliverables.py](../../app/fusion/deliverables.py)、[真实实验报告](../../app/docs/REAL-FUSION-2026-09-24.md) |
| localStorage 成品库；sessionStorage 只存任务 ID；服务任务在内存 | [storage.js](../../app/storage.js)、[fusion-ui.js](../../app/fusion-ui.js)、[server.py](../../app/fusion/server.py) |
| 主产品与独立插件的归属，以及后续验收门槛 | [仓库边界](../../REPOSITORY-SCOPE.md)、[产品路线](../26-产品总览与建设路线.md)、[后续迭代](../32-真实融合闭环与插件协同迭代.md) |

源文件日后变化时，指纹会不再一致；应重新核查架构，而不是把旧指纹当作新实现的背书。指纹清单不包含密钥、私有 seed、原始用户包或逐题回答正文。

## 仍未跨过的产品门槛

- 电工 × 画语 v0.1 已有独立实验 ZIP 和下载入口；它不是通用新包构建器。原实验共 6 题 × 7 组 = 42 份回答，模型判融合 4/6、最佳非融合 5/6，**融合收益未证明**。
- 下一步先由实际审阅者核对 A01 / A05 及对照来源，决定修改机制或否决方向，再冻结新包、新题与隔离执行授权。本次没有新模型调用、改评分或代填人工结论。
- `human_acceptance` 与 `value_verified` 仍为 `false`；单题配对意见只作独立记录。通用构建、授权隔离执行、持久任务、SQLite、原生安装包和云同步均不画成已落地能力。
- DSH 插件独立仓库、独立发布；拟评审对接基线固定为 `68d1d947165a865755330f2d36820f1c6647e2f9`。本次没有跨仓库改动、插件发布或新插件 CI。
- 已打开的旧 App 服务没有被本次重启。图集更新不升级旧进程，也不恢复已丢失的内存任务。

## 图表交付验收

[验收汇总与哈希](2026-09-24/acceptance-manifest.json)分别记录源稿 / HTML 的 SHA-256、字节数、确定性回执、自动浏览器检查和图像目视复核。每图的 `*.delivery.json`、`*.visual-check.json`、`*.visual-check.html` 与四张 PNG 都在同一日期目录。

| 图名 | 确定性验收 | 自动浏览器 | 图像目视复核 | 视觉修正轮数 |
| --- | --- | --- | --- | --- |
| runtime-architecture | 9/9 showcase；0 errors / 0 warnings | passed | passed | 0 |
| skill-collision-workflow | 9/9 showcase；0 errors / 0 warnings | passed | passed | 0 |
| evidence-review-sequence | 9/9 showcase；0 errors / 0 warnings | passed | passed | 2 |
| data-boundaries | 9/9 showcase；0 errors / 0 warnings | passed | passed | 2 |
| fusion-acceptance-lifecycle | 9/9 showcase；0 errors / 0 warnings | passed | passed | 2 |

自动检查：浅色 1440×900、1600×1000、1920×1080、2048×1320；额外检查 1440×900 与 2048×1320 深色；所有受检视口无页面横向或纵向溢出。20 张最终截图均使用图像查看工具检查节点、标签、线条、卡片与大屏留白。目视复核是 AI 对图像的检查，不是领域专家 / 用户产品验收；也没有冒称点击测试过每个查看器菜单或所有导出格式。

自动回执原有的 `visualReview: pending` 保持不变；目视结果单独记录于汇总，不篡改自动证据。主要视觉修正是时序纵向间距、数据流分栏及验收状态结论区；未改查看器、隐藏溢出或降低字体大小来伪造通过。

静态图集入口另做 [390 / 768 / 1440 宽度检查](2026-09-24/gallery-check.json)：52 处本地链接 / 图片路径有效，5 张图和 10 个下载链接齐全，没有横向溢出或页面脚本错误。入口是可纵向滚动的目录页，不套用单张图的首屏高度门槛；[桌面截图](2026-09-24/gallery-1440x900.png)与[手机截图](2026-09-24/gallery-390x844.png)单独留存。交付前五份冻结源稿的复核结果见 [最终校验](2026-09-24/final-validation.json)。

历史文件与旧入口的原始 SHA-256 见 [历史基线](2026-09-24/history-baseline.json)。本轮不重跑 App / 插件工程测试、不调用模型；图表通过不能替代这些验收，也不产生提交、推送或远端 CI 回执。

## 后续怎样更新

1. 先核对当前工作区与冻结实验，明确哪些事实变化；保留旧日期目录。
2. 按图类型编辑 JSON；workflow 新稿继续使用 schema v2；其他类型按现有 schema。
3. 每次修改运行 Archify `validate <type> <spec> --quality showcase --json`，通过后冻结源稿；`deliver <type> <spec> <html> --quality showcase --json` 生成最终 HTML。
4. 对成功交付的同一 HTML 运行 `visual-check <html> --json`，再查看实际截图。不要对失败交付后残留的旧 HTML 冒做新验收。
5. 更新独立来源 / 验收清单、图集入口与路线状态注记；仍按主 App、实验收益与插件三个范围分别下结论。

这些命令的 CLI 为本机 `C:/Users/Admin/.codex/skills/archify/bin/archify.mjs`，由 Node 调用。本次未升级 Skill，也没有启动常驻预览服务。
