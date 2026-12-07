# 闪光点 · 本地版 0.7.2

> **2026-09-25 发布回执（覆盖下方所有「尚未发布」标注）。** 此前 09-21~09-24 的全部本地增量（Skill 融合会话对照与下载、任务刷新恢复、材料覆盖与上下文审查、Jev 预读代理、preread 评测）已随 `84500ca` 提交至 `master`，CI run 36145604005 三作业通过（含 fusion 全部测试）。同批落地：双轴代码审查修复（P0×4/P1×8/P2×9 + 25 条回归）、`app/VERSION` 单一版本源、`--public-seed` 公开构建脱敏通道、CHANGELOG。下文旧段落中的「尚未发布、无 CI 回执」字样保留历史语境，以本条为准。当前基线见 [34 号路线](../05_建设规划/34-正式版迭代路线.md) 与 [35 号 M1 执行清单](../05_建设规划/35-M1执行清单.md)。

> **2026-09-24 本地增量：Skill 融合真实会话对照与下载。** 碰撞台是唯一 Skill 融合入口，新增已构建实验包的 ZIP/证据下载。电工 × 画语的 42 个独立会话已完成：有局部复练差异，但未达到冻结的整体收益门槛；不是人审通过。见[完整结果、机制与使用边界](docs/REAL-FUSION-2026-09-24.md)。下列旧版本与旧入口名称保留历史语境；本轮未发布、没有新 CI 回执。


> **2026-09-21 当前版本：v1.4.0。** 模型融合已接入 App：通过启动脚本运行本机服务，在「模型融合」完成材料挂载、方向、请求审查、模型调用与方案保存。见 [启动与使用说明](RELEASE-v1.4.0.md)。以下旧版本段落保留历史语境。
> **Current: v1.4.0.** App integration is delivered; real-provider quality and runnable fused-Skill validation remain pending.

> **2026-09-24 本地迭代：融合任务刷新恢复。** 同一标签页刷新后可查询仍在本机服务中的原任务，找回未保存方案；不自动重新调用模型。仅保存任务编号，不缓存材料、密钥或发送授权。服务重启后不能恢复。见[使用边界与验证记录](docs/UPDATE-2026-09-24.md)。尚未发布，不复用旧版 CI 回执。

> 本目录属于 AI--boom 完整产品。DSH 插件在独立的 [dsh-plugin-spark](https://github.com/KratosLee-6/dsh-plugin-spark) 仓库，版本与测试分别验收。 / This is the standalone app, independent of the DSH plugin.

当前交付见 [v1.3.0 发布说明](RELEASE-v1.3.0.md)、[双 Skill 使用说明](docs/SKILL-COLLISION-v1.3.0.md)与[测试证据](docs/TESTING-v1.3.0.md)。碰撞台两侧都可以导入或选择真实 Skill；按声明比较候选衔接，生成带双方来源、行号、约束和验收清单的草稿。普通资料不会自动升级成 Skill。

Both slots now accept imported Skill documents. Deterministic declaration comparison produces an unverified draft with two source snapshots, line references and a verification checklist. This release does not add model inference, Skill execution, framework migration or native packages.

首次使用：在碰撞台分别点击“导入 Skill A / B” → 选择文件或粘贴 → 解析预览 → 导入。也可以使用[两份原创示例](docs/SKILL-COLLISION-v1.3.0.md)。没有规范声明的 Skill 可以在预览中人工补充；不凭空推断兼容性。

使用 [启动脚本](启动闪光点.cmd) 或 [单文件离线版](闪光点-离线版.html)。长期使用固定本地地址；升级前导出备份并关闭旧标签。恢复保护页不会自动覆盖旧数据；导入备份需确认替换。设置页可导出最近的恢复前快照，重要备份请另存文件。

Use the launcher or standalone HTML. Export a backup and close old tabs before upgrading. Restoration requires confirmation; export the pre-replacement snapshot from settings when needed, and retain important backup files outside the browser.

仓库根目录验证 / Verify from repository root:

```sh
node --test app/runtime.test.cjs app/app.test.cjs app/storage.test.cjs app/skills.test.cjs
python app/build.py --reuse-seed
python app/verify_build.py
```

构建需 Pillow 12.3.0；`--reuse-seed` 固定使用随附快照，无参数构建刷新可用工作区资料。浏览器测试依赖锁定于 app/package-lock.json，复现方法见测试证据。用户运行构建后的页面不需要这些开发工具。

Build requires Pillow; browser-test dependencies are locked separately and are not runtime dependencies of the built app.

当前仍是离线 Web 交付，Windows/Android/iOS 原生包、框架与 SQLite 迁移、真实双 Skill 碰撞和重测接入尚未交付。下一节点见[产品总览](../05_建设规划/26-产品总览与建设路线.md)。

Native packages, framework/SQLite migration, true two-Skill composition and retest integration remain future milestones.

---

## v1.2 及更早的历史说明（不代表当前完整验收）

### 闪光点 · 本地版 1.2

> 仓库归属：这是 AI--boom 主产品的独立 App。完整规划见[产品总览](../05_建设规划/26-产品总览与建设路线.md)。DSH 插件在独立的 [dsh-plugin-spark](https://github.com/KratosLee-6/dsh-plugin-spark) 仓库；插件版本与测试不代表本 App 的交付状态。
>
> This is the standalone product app. The DSH plugin has a separate repository, version and acceptance evidence.

当前版本说明以 `RELEASE-v1.2.md` 为准。打开 `闪光点-离线版.html` 可运行内嵌资源版本；长期使用建议启动本目录的本地服务，保持相同地址保存数据。

本轮完成：事件委托、有限长度音频与取消、资料分批渲染、搜索焦点保留、可取消碰撞状态、蓝白视觉重构。新用户音效默认关闭，已有用户保留偏好；导航不播放声音。

验证：`node --test app/runtime.test.cjs app/app.test.cjs`。构建：在仓库根目录运行 `python app/build.py`（需要 Pillow 及工作区资料）。仓库未包含的私有源数据不是构建必备：构建器可复用随附的 seed 快照。

手机通过局域网 HTTP 打开页面不等于已支持离线 PWA 安装，通常需要 HTTPS。Windows、Android、iOS 原生安装包尚未交付。碰撞目前为规则模板，重测为示例数据。

从 1.1 升级需关闭所有旧应用标签后重开。备份、原生化与后续节点见 `ITERATION-PLAN-v1.2.md`。

---

## 以下为 v1.1 历史说明（非当前验收结论）

这是根据当前工作区调研与“闪光宝宝 / 碰撞台”原型收敛出的可运行首版。它是一个无第三方依赖的本地 PWA：

- 双击 `index.html` 即可体验全部界面；
- Windows 双击 `启动闪光点.cmd`（或运行 `启动闪光点.ps1`），这样可以启用浏览器的离线缓存与“安装到桌面”；
- iOS / Android 可在同一局域网访问后“添加到主屏幕”；
- 成品定稿、碰撞结果、筛选状态等写入浏览器 LocalStorage；
- 蓝白未来感界面、碰撞汇合 / 闪光动效，以及完全离线的 Web Audio 短音层；
- 设置页支持导出 / 导入 JSON，数据不会自动上传。

## 当前闭环

1. 今日成品：看今天最值得处理的产出、状态和整理路线。
2. 成品库：搜索、筛选、打开详情、标记为已定稿。
3. 碰撞台：挑选本地成品，模拟与公开能力库碰撞，留下可执行下一步。
4. 换代重测：展示环境指纹与“没变 / 变了 / 新解锁”的诚实口径。
5. 设置：离线开关、迁移、重置演示空间，以及 Tauri 跨端落地说明。

## v1.1 视觉与交互

- 冰白画布、深海蓝结构、电光蓝 / 青色反馈，品牌符号统一为轨道与中心闪光；
- 碰撞台按“聚焦 → 汇合 → 闪光 → 结果浮现”组织状态，支持减少动效；
- 顶部“声场”开关与设置页共用本地偏好，选择、碰撞、保存分别播放短提示音；
- 详细设计约束见 `DESIGN-SPEC.md`。

## 下一步原生化

当前前端已经把交互和视觉语言锁定。下一阶段可用 Tauri v2 包成 Windows `.msi`、Android `.apk` 和 iOS 工程，并将 LocalStorage 替换为 SQLite + FTS5；界面层无需重写。

## 完整包与模型融合底座 / Package-aware synthesis foundation

新增 [fusion 命令行模块](fusion/README.md)：完整目录/ZIP 清点与可读文本快照、明确缺口、请求预览、显式端点调用、A/B/C 方案契约与证据校验。它尚未接入 App 界面，现有离线双 Skill 声明比较不会自动变成模型融合。真实供应商与融合价值尚待验收。

The new CLI foundation is separate from the current GUI declaration comparator. It reads package material and validates unexecuted model proposals; real-provider and task-value acceptance remain pending.

> **2026-09-21 审计修订 / Audit revision：** 已按 Matt Pocock 双轴流程审查融合增量并整改读取完整性、路径检查、焦点状态和发送回执恢复问题。见[审计与测试记录](docs/AUDIT-2026-09-21.md)。

**功能与界面更新 / Features and UI:** [本轮功能说明、四张真实界面截图与新增测试](docs/UPDATE-2026-09-21.md)。截图全部来自合成测试，无真实模型效果声明。
# 2026-09-24 P0 本地增量

[材料覆盖与上下文审查](docs/P0-2026-09-24.md)：复用已有来源、修订分类、整文件选择、逐项预算、缺口和回执；[A 向首组任务](../05_建设规划/31-P0材料审查与A向首组实验.md)已预先定义。真实模型、独立新 Skill 和融合收益尚未验收；此增量尚未发布，不复用旧 CI。
# 2026-09-24 补充：碰撞台是 Skill 融合主入口

「碰一碰」沿用已选 A/B，把材料审查、方向探索、后端分析和新 Skill 方案放在同一碰撞台。独立的「模型融合」导航已合并；旧 `#fusion` 链接兼容进入碰撞台。原声明匹配保留为明确的离线初检，不代表能力融合完成。

默认是**自由探索**：选两个 Skill → 审查材料与发送范围 → 确认模型连接、材料发送和费用 → 查看有来源依据的候选方向 → 选择值得验证的方向，再定义具体任务与验收。用户不需要提前知道会碰出什么，也不需要预先承诺服务对象或任务。

「偏好或限制（选填）」可以留空；有想法时再填写偏好场景、产物形式或限制，最多 6000 个字符。留空会在后端、完整请求及导出结果中明确记为 `intent_mode: explore`，不会偷偷补入通用目标或电工任务；填写后为 `focused`，仍需根据材料发现候选。超限时中文提示并定位输入框，不读取材料、不发送模型、不截断文字。材料配置 JSON 可以省略 `goal`；导入仅填写表单，不自动读取或发送，无效配置不覆盖当前表单。

旧本机服务需要在当前任务结束后重启，才能支持自由探索；页面会明确提示，不要求用户编造目标。协议更新后请重新读取材料并审查请求，历史方案与实验回执不会自动改写。

结果直接展示方向 / 问题、双方贡献、新机制、执行流程、待构建产物和验收条件。当前输出为待验证方案，不是已构建的新包。详见 [Skill 融合机制与界面说明](docs/SKILL-FUSION-2026-09-24.md)。历史版本和测试记录的原始范围保持不变。

## 2026-09-24 补充：完整文件夹 / ZIP 碰撞入口

碰撞台新增独立的「完整包碰撞（文件夹 / ZIP）」入口，不需要先导入两份单文件 Skill。A/B 可以各自选择文件夹、ZIP 或填写本机路径，支持混用；已有材料配置和关联资源映射仍可直接复用。选择操作只记录文件集合，点击「读取完整材料清单」后才向本机服务提交所选正文。替换材料会撤销旧请求预览和发送授权；选择句柄不写入资料库。

目前接受的是**含可读 `SKILL.md` 的完整 Skill 包**：根目录入口、实现代码、知识资料、模板、依赖声明、样例与测试一起清点。ZIP 可包含一层共同外目录；不支持任意无入口项目、RAR/7z，也不会伪造 `SKILL.md`。包外项目资源可通过显式关联映射纳入，不隐式扫描上级目录。浏览器选择文件夹只提供文件集合，不能证明原目录权限或链接状态；需要保留本机目录读取约束、清点大型依赖树时，优先使用本机路径或既有映射。

选择目录最多 256 个文件；单个读取文件上限 2 MB，每个包累计读取内容上限 16 MB，上传 ZIP 本身另有 16 MB 上限。超限阻断，不靠截断或自动扩大模型预算继续。已知敏感路径仅保留排除记录；目录选择会在正文读取前排除 `.env` 等路径，ZIP 在本机服务内检查并排除。自定义文件仍可能含敏感内容，发送模型前必须审查。二进制与缺失引用继续作为明确缺口；上传 ZIP 不解压到磁盘，包内脚本和测试均不会自动执行。

**完整材料理解不等于落地成功。** 通用闭环仍需要：选择候选 → 生成代码/适配器/模板和依赖清单 → 审查并授权隔离运行 → 用同一任务比较 A、B、机械拼接、融合及移除 A/B 的结果 → 人工验收后发布带证据的新包。当前新增的是整包输入入口，不是通用运行沙箱、自动构建器或新的融合收益证明；已有实验下载保持原验证标签。

## 2026-09-24 补充：逐题证据与独立审查意见

碰撞台后端区域新增「逐题证据与人工审查」。先显式刷新历史证据，选择任务，再左右对照融合、A 单独、B 单独、机械拼接、仅模型、移除 A、移除 B 的原始回答；同时查看冻结题目、评分规则、模型理由/引文、实际提供文件及来源行号窗口。当前登记的是电工 × 画语 v0.1 的六题、七组、42 份既有回答，**不是当前表单中新材料的运行结果**。本地没有完整原件时不显示伪造或模拟替代项。

填写两侧连续原文短引、理由和审查意见，并明确勾选对照确认后，后端重新核对来源与指纹。通过后可另存成品库或导出审查 JSON；修改意见会撤销旧回执，更换题目/组别前需保存或明确放弃。未保存表单仅在当前页面内存中，刷新会丢失；成品库记录按现有本机存储/备份机制保留。

审查记录绑定题目、两份回答、协议、证据报告与下载 ZIP 的 SHA-256，不改写原评分、原始实验或实验包。它仅证明用户填写了一份单题配对意见，**不核实审阅者身份、不代表领域专家/整批人工验收，更不自动证明融合收益**。来源窗口外的引用、会话自述的读取记录及真实执行效果仍需另行核实。旧服务需保留已有任务结果后再重启，页面不会代为结束运行中的任务。

本轮没有新增模型调用、构建 v0.2 或执行原包脚本；本机 Docker 引擎未运行，不绕过隔离要求改在宿主机执行。下一步先由实际审阅者核对 A01/A05 与相关对照，再决定修订机制、新包与新实验协议。历史结论仍为融合 4/6、最佳非融合 5/6，收益未证明。

实现范围、真实材料只读检查、合成截图与本地回归结果见 [逐题证据与人工意见闭环回执](docs/HUMAN-REVIEW-2026-09-24.md)。未提交、推送或获得新 CI，工程测试不替代产品验收。
