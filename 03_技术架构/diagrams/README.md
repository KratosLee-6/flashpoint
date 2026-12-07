# AI--boom 规则引导融合架构 / Rule-guided fusion architecture

更新日期：2026-09-21。这里是主产品架构，不是 DSH 插件架构。图中实线表示当前 CLI 数据通路；虚线表示待建设的工作台接入、候选包构建与任务验收。模型适配器已实现，但真实模型质量尚未验收。

Updated 2026-09-21. This is the full-product architecture, not the DSH plugin. Solid links represent the current CLI path; dashed links are planned integration/build/evaluation stages. The adapter exists, but real-model quality is unverified.

- [打开独立交互架构图 / Interactive HTML](skill-fusion.html)
- [查看可编辑图形源 / Typed specification](skill-fusion.architecture.json)
- [查看 SVG 导出 / SVG export](skill-fusion.export.svg)
- [规则层算法与限制 / Rule algorithm and limits](../../app/fusion/DIRECTION-RULES.md)

## 图中节点对应什么 / Implementation mapping

| 图中模块 / Node | 当前状态 / Status | 实现或待交付内容 / Source or next deliverable |
| --- | --- | --- |
| 离线工作台、本地资料库 | 既有 / Existing | app/app.js、app/storage.js；尚未与 Python 融合链路连接 |
| Skill 与相关资料、资料快照 | 已实现部分 / Partial | app/fusion/packages.py；目录/ZIP 的支持文本及文件清单，图片/PDF 解析、多根关联待实现 |
| 规则方向层 | 本轮实现 / Implemented this iteration | app/fusion/directions.py；文字线索、五策略、可解释计分、限额、版本指纹 |
| 模型综合判断 | 调用与约束已实现 / Transport and contract | app/fusion/engine.py；真实端点/模型配置与质量验收待完成 |
| 方案与来源校验 | 已更新 / Updated | app/fusion/contract.py；回应规则、引用与阻塞检查、五基线及分别移除 A/B 的计划 |
| 候选新包构建 | 规划 / Planned | 将选定方案落实成必要脚本、模板、资源与测试；不得把建议当运行结果 |
| 任务与贡献评测 | 规划 / Planned | 同任务比较五基线，移除双方贡献，检查正确性、收益与成本 |
| 可交付的新能力 | 条件性目标 / Conditional | 通过限定任务验收后交付，允许拒绝没有收益的组合 |

本图仅展示一条清晰主路径。失败处理、取消、模型否决和人工修订是流程的一部分，没有为了画全所有回路而增加交叉连线。完整规则说明见上面的算法文档。

The diagram emphasizes one main path. Rejection, failures, cancellation and human revision remain part of the design without adding every loop to this component map.

## Archify 安装 / Installation

用户指定项目：`https://github.com/tt-a1i/archify`。

- 固定来源提交 / Pinned commit: `5289f6867f048a7450ec5718f58459613a84cf41`
- 安装版本 / Installed version: `2.17.0-dev.1`，development channel
- 本机位置 / Local path: `C:\Users\Admin\.codex\skills\archify`
- 使用 Codex skill-installer 的 Git 模式安装；ZIP 下载中断后改用该受支持方式。没有运行 npm install 或远端安装脚本。
- `doctor` 通过；安装后更新检查返回 `silent/current`，未自动更换版本。下一回合可自动识别该技能，本轮已直接使用它的本地命令。

Installed using the Codex skill installer at the pinned revision. The ZIP transport was interrupted; the supported Git fallback succeeded. No package install scripts were executed. Doctor passed and the update check did not change the installed version.

## 验收 / Acceptance

### 确定性产物 / Deterministic delivery

`deliver` 成功，showcase **9/9** 检查通过，**0 errors / 0 warnings**。

- specification SHA-256: `407c85bf7691c1446a124f439a1888a46361d8c9e3227c27bcd8db624d0e71ff`，5179 bytes
- HTML SHA-256: `efa6f4d9e9db8a4b8d3542d92d85920e5c653e0df5154dec45fb50c827aaaad8`，810581 bytes
- [完整交付回执 / Delivery receipt](skill-fusion.delivery.json)

### 浏览器证据 / Browser evidence

`visual-check`: **passed**。1440×900、1600×1000、1920×1080、2048×1320 桌面尺寸通过容纳检查，并保留两端尺寸的浅/深色截图。该命令证明有界浏览器行为，不等于感知美观评价。

- [自动检查 / Automated receipt](skill-fusion.visual-check.json)
- [截图总览 / Contact sheet](skill-fusion.visual-check.html)
- [补充交互检查 / Supplementary checks](skill-fusion.interaction-check.json)：聚焦/关闭、搜索到规则节点、SVG 下载、无外部网络请求、无页面错误、原 HTML 未改变。

### 图像审阅 / Perceptual review

`visual_review: passed`。Agent 通过图像查看工具实际检查了 1440×900 浅色、2048×1320 深色截图：主路径清晰、标签未遮挡、无无关节点穿线，桌面页面没有明显下部空白带。这个结论来自图像审阅，与自动回执中保留的 `visualReview: pending` 分开记录，不修改机器回执冒充人工批准。

An image-capable agent inspected the light and dark endpoint captures. The perceptual review is separate from automated evidence; its receipt's pending flag was not rewritten.

## 本地重建 / Rebuild

在仓库根目录、已安装上述固定版本的环境中：

```powershell
node "$env:USERPROFILE/.codex/skills/archify/bin/archify.mjs" validate architecture "03_技术架构/diagrams/skill-fusion.architecture.json" --quality showcase --json
node "$env:USERPROFILE/.codex/skills/archify/bin/archify.mjs" deliver architecture "03_技术架构/diagrams/skill-fusion.architecture.json" "03_技术架构/diagrams/skill-fusion.html" --quality showcase --json
node "$env:USERPROFILE/.codex/skills/archify/bin/archify.mjs" visual-check "03_技术架构/diagrams/skill-fusion.html" --json
```

请以 JSON 为源重新生成，不手工改已经绑定指纹的 HTML。本目录 `.gitattributes` 保持回执绑定文件的字节不被跨平台换行转换改变。保留 [Archify 许可](ARCHIFY-LICENSE.txt)及[第三方说明](ARCHIFY-THIRD-PARTY-NOTICES.md)。图中不包含用户 Skill 正文、API 密钥或私有产品 seed。

Regenerate from JSON rather than editing the fingerprinted HTML. Attributes preserve exact artifact bytes across platforms. Required notices are retained; no user Skill corpus, API key or private product seed is embedded.


## 2026-09-21 App 接入后 / After App integration

新版：[交互架构图](app-fusion.html) · [源 JSON](app-fusion.architecture.json) · [交付记录](app-fusion.delivery.json) · [浏览器回执](app-fusion.visual-check.json)。此前 skill-fusion 图继续保留 CLI 阶段的历史状态。

App `fusion-ui.js` → `fusion/server.py` → `packages.py` / `directions.py` / `engine.py` / `contract.py` 已接通。方案经 App 保存到既有 browser storage；虚线仍指候选包构建与实际任务价值验证，不代表已交付。

Archify 固定版本与本目录许可不变。新版通过 9/9 showcase、0 errors / 0 warnings；浏览器四种桌面尺寸 passed。图像审阅另行记录：Agent 实际查看 1440×900 浅色图，标签清晰、主路径无遮挡；自动回执仍保持自己的 visualReview: pending。

spec SHA-256: `ebd5caff94c8516b2a308ea3aa4bfb93fffda97840060ea64c719ca9eda624a1` (5087 bytes).
HTML SHA-256: `a246e073c0e5040f52f8524f38d83a32b411bf86cb570b34d43481148a14ba94` (810500 bytes).

The new diagram documents App integration, not real-provider validation. The prior CLI diagram is preserved. Deterministic checks, automated browser evidence and image review are separate claims.
