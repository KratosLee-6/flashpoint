# 闪光点产品化决策：独立 App 与 Harness 扩展

日期：2026-09-18。状态：调研结论与实施建议；尚未迁移框架、构建原生安装包或运行 Harness 集成。

> 2026-09-20 实施注记：Web v1.3.0 已交付真实双 Skill 导入、声明规则比较、组合草稿与双来源备份验证。本文所提 TypeScript/React/Tauri/SQLite 迁移仍未实施；不能将同名版本号视为整份架构方案完成。详见 [发布记录](RELEASE-v1.3.0.md)。

## 1. 决策

以独立离线 App 为主线，按 Windows → Android → iOS 逐端交付。推荐 TypeScript + React + Tauri v2 + SQLite。另设可选的本地 MCP 适配入口，验证后再决定是否开发 Harness 专用 UI 插件。

这一选择依据当前可复用的 JavaScript 逻辑、CSS/SVG 设计、离线内容与回归用例，以及未来接入 TypeScript 插件生态的需求。不是声称 Tauri 对所有移动场景都是最佳方案。Windows/Android 技术验证失败时，先解决具体阻塞；只有确认关键原生交互或渲染需求无法满足，才重新评估 Flutter，不同时维护两套主界面。

HTML 是界面标记，现有产品还使用 JavaScript、CSS、Web Audio 和 Python 构建脚本。稳定性问题主要来自反复绑定事件、整页重绘、声音和异步任务生命周期、数据持久化边界。改成另一种语言不会自动解决这些问题。v1.2 已修复其中若干问题，实际证据和未测项见 RELEASE-v1.2.md。

## 2. 方案比较

| 方案 | 适合之处 | 本项目代价与限制 | 决策 |
| --- | --- | --- | --- |
| TypeScript + React + Tauri v2 | 复用 Web 界面与业务逻辑；提供桌面及移动原生包装；便于共享插件代码 | 三端 WebView 不同；Rust、平台 SDK、数据插件与签名都需验证 | 首选，先验证 Windows 最小闭环 |
| Flutter / Dart | 一套渲染体系覆盖移动与桌面，复杂自绘和手势可统一实现 | 当前 UI/动画大部分重写；MCP/TS 扩展还需协议边界 | 若改成移动优先且原生交互占主导，再评估 |
| Swift/SwiftUI + Kotlin/Compose + C#/WinUI | 各平台系统体验与能力集成直接 | 三套界面、平台测试和维护成本最高 | 当前不采用 |
| Electron + TypeScript | 桌面 Chromium/Node 环境相对统一，易嵌入本地工具 | 包体和运行资源较大；不能直接交付 iOS/Android App | 桌面工具宿主候选，不作为三端统一方案 |
| Harness 插件 | 借用现成 Agent、工具发现与社区入口 | 依赖宿主版本、安装环境与模型配置；不自动得到三端独立 App | 作为附加分发入口 |

TypeScript 是主要业务语言；React 是界面框架；Rust 仅承担 Tauri 原生边界与必要系统能力；SQLite 是本地数据存储。已有 Python 能力保持独立适配，不强行重写，也不把桌面 Python 子进程当成移动端可用的默认前提。

## 3. 已核实的 Harness 事实

研究基准：上游提交 `ddefc45fbc7f8e46dd73185e68295696d1297887`。以下为文档核验，并非本机集成通过。

- 官方定位是基于 Cordis 的智能体框架，采用“一切皆插件”。MIT 许可证；根包版本为 `0.1.6-alpha.2`，Node 要求 `^22.19.0 || >=24.0.0`。
- 根 README 明确写着“开发者预览”，未来有破坏兼容性的变更。
- 桌面实现是 Electron 包装完整 Web 应用。Web/CLI 与桌面宿主不能被等同于 iOS/Android 独立离线运行时。
- 工具插件通过 TypeScript 的 `apply(ctx)` 和 `ctx.tools.register(defineTool(...))` 注册；也有 UI 业务节点与 Chat renderer 扩展点，但这不意味着当前整套界面可直接作为插件粘入。
- MCP 客户端支持本地 stdio 和 Streamable HTTP；默认没有启用任何 MCP 服务器。适合先用小范围能力验证互通。
- 模型设置支持自定义 API 地址与协议。这为本地兼容推理服务提供接入可能，但模型工具调用、协议、内存和效果必须实测，不能据此承诺离线智能已完成。
- CONTRIBUTING 明确表示目前不接受外部 PR；鼓励独立插件仓库添加 `dsh-plugin` topic，通过 Discussions 反馈。因此当前没有“把产品代码提交到官方主仓就能落地”的可执行路径。

来源（固定到本次核查版本）：

- [README](https://github.com/deepseek-ai/deepseek-harness/blob/ddefc45fbc7f8e46dd73185e68295696d1297887/README.zh.md)
- [贡献规则](https://github.com/deepseek-ai/deepseek-harness/blob/ddefc45fbc7f8e46dd73185e68295696d1297887/CONTRIBUTING.zh.md)
- [运行时要求](https://github.com/deepseek-ai/deepseek-harness/blob/ddefc45fbc7f8e46dd73185e68295696d1297887/package.json)
- [桌面实现](https://github.com/deepseek-ai/deepseek-harness/blob/ddefc45fbc7f8e46dd73185e68295696d1297887/apps/desktop/README.zh.md)
- [工具教程](https://github.com/deepseek-ai/deepseek-harness/blob/ddefc45fbc7f8e46dd73185e68295696d1297887/docs/user/develop/basic/tool.zh.md)
- [扩展机制](https://github.com/deepseek-ai/deepseek-harness/blob/ddefc45fbc7f8e46dd73185e68295696d1297887/docs/cookbook/extension-cookbook.zh.md)
- [MCP 桥接](https://github.com/deepseek-ai/deepseek-harness/blob/ddefc45fbc7f8e46dd73185e68295696d1297887/packages/mcp/mcp-client/README.zh.md)
- [模型设置](https://github.com/deepseek-ai/deepseek-harness/blob/ddefc45fbc7f8e46dd73185e68295696d1297887/docs/user/guide/providers.zh.md)

## 4. 共享核心与数据边界

目标结构，以下目录尚未创建：

```text
packages/domain       记录与 Skill 类型、校验、检索、碰撞规则、来源追踪
packages/application  用例、取消、保存幂等、存储与模型接口
packages/ui           React 组件、设计 token、动效/音效生命周期
apps/desktop-mobile   Tauri 平台壳与 SQLite/文件能力适配
adapters/mcp          桌面本地 MCP 工具入口
adapters/harness      按需添加的宿主专用扩展
```

domain 不依赖 DOM、localStorage、Node 文件系统或 Harness；application 通过接口调用存储和模型。React 组件只调应用用例，动效完成回调不能决定业务是否成功。MCP 与 App 使用同一业务规则，避免两边碰撞结果漂移。

第一步迁移纯函数、校验和控制器，再替换界面和存储，保留 v1.2 回退入口。TypeScript 启用 strict，并在所有导入数据/协议入口执行运行时校验；类型检查不能替代数据校验。

旧数据位于浏览器 localStorage，原生壳不是同一 origin，不能假设可自动读取。采用显式“导出旧版备份 → 新版预览校验 → SQLite 事务导入”流程：保留 ID、来源关系、收藏和设置；冲突有确定策略；失败整体回滚；成功核对记录数和关键字段，旧备份继续可用。SQLite schema 有版本和迁移测试。首版不做 App 与插件同时直接写一个数据库文件；通过单一存储服务或显式导入导出共享，避免并发写入语义分裂。

现有 huayu-mcp 是另一项画作评测能力，源码依赖外部绝对路径及模型服务，不是通用闪光点离线 MCP。lightpack 是桌面分发实验，也不能直接充当手机安装器。它们可提供封装和验证经验，不能宣称已完成本方案。

## 5. 离线能力的交付定义

- 基础离线：冷启动、资料检索/编辑、双 Skill 规则碰撞、保存、备份恢复全部不请求外网；字体、图标、动画和依赖随安装包提供。
- 智能离线：另行安装并验证本地模型与推理运行时；报告模型/量化、硬件、耗时和结果质量。电脑本地模型可用不等于手机本地模型可用。
- 云模型：只能作为用户主动配置的可选增强；离线核心功能不能等待云请求。
- 离线安装：在断网干净机器验证，包括 Windows WebView2 前置依赖；若需打包运行时，应提供匹配的离线安装资源。不能把“开发机已有运行时”当作用户可安装的证据。

Docker 仅在需要固定 CI/构建依赖时使用。它不改善事件重复绑定、动画掉帧或系统音频中断，也不能替代 iOS 的 macOS/Xcode、签名和真机测试。终端用户运行 App 不需要 Docker。

## 6. 按验收结果推进的节点

不承诺所有平台在未知环境和资源条件下必然按某日完成。承诺每个节点都有可复现产物和出口检查，失败就停在该节点定位问题，不以截图或模拟器替代安装验收。

| 节点 | 可执行工作 | 必须拿到的结果 | 依赖与失败处理 |
| --- | --- | --- | --- |
| P0 工程与平台验证 | 盘点 Node/Rust/MSVC/WebView2；建立 TS 工程，制作一页 Tauri + SQLite 读写样例 | Windows 安装包；断网启动、写入、退出重启后数据仍在；明确运行时分发方式 | 工具链缺失就报告并补齐；此时不迁移全部 UI |
| P1 共享核心 | 抽出校验、检索、双 Skill 输入、可取消碰撞和保存用例；建立确定性测试 | 两个真实 Skill 输入可追踪来源；取消无迟到结果；重复保存仅一份；规则结果如实标注 | 未实现模型推理不得展示成智能分析 |
| P2 产品界面与迁移 | React 重建资料库/碰撞台/设置；统一组件状态；实现备份到 SQLite 事务迁移 | 键盘/触屏可用；导入失败不污染库；旧数据关系和偏好保留；动效可取消、音效不补播 | 旧版与备份保留用于回退；不直接清除旧库 |
| P3 Windows 候选版 | 打包全部资源；断网干净环境、升级和中断测试 | 可安装文件、哈希、源码版本、检查记录；搜索/碰撞/保存/恢复闭环；记录参考设备性能 | 未测项明确列出；签名证书未具备时明确内部测试包身份 |
| P4 生态验证 | 在私有仓库制作独立 MCP 包，用合成数据先暴露 search/get/collide 三个工具；固定 Harness 版本联调 | 宿主发现与调用成功，取消/错误传播正确；直接离线工具测试通过；若声称离线 Agent 调用，还需本地模型联调 | 先不开放任意文件写入；Harness 升级单独跑兼容测试；不会阻塞 App 主线 |
| P5 Android | 配置 SDK/JDK，验证 Tauri 插件，适配文件选择、软键盘、后台恢复和音频中断 | 可安装 APK 与真机离线测试、升级数据迁移记录 | 桌面子进程能力需替代或不提供；不能仅改视口就标记支持 |
| P6 iOS | 在 Mac/Xcode 构建签名，适配安全区、文件沙箱、后台中断及本地存储 | 真机签名构建与离线/升级验收；分发渠道另记 | 需要 macOS/Xcode、相应签名与设备；商店上架还受审核约束 |

启动顺序为 P0 → P1 → P2 → P3；P4 在 P1 核心稳定后可进行；移动端依次验证。每个节点记录通过/失败/未测、设备和版本、复现命令、产物及已知限制。UI 性能预算沿用 ITERATION-PLAN-v1.2.md，但必须实测，不能由框架名字推导“稳定 60fps”。

## 7. 社区发布路径

先在现有私有仓库验证适配能力。需要公开分享时，准备独立插件包、合成示例、使用说明、许可证和宿主兼容版本；公开制品不携带当前 seed、会话、客户资料、私有知识库或本机路径。独立仓库添加 dsh-plugin topic 是上游当前推荐的发现方式，公开发布与发帖在具体制品准备好后由用户确定。

社区反馈有助于发现使用问题，但反馈数量、官方采纳、PR 合并和上架时间均不属于我们可保证的验收节点。本次只做架构调研与记录，没有向上游发送消息或提交代码。
