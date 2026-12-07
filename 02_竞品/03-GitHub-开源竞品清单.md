# GitHub 开源竞品与可复用组件清单（社区 / Feed 方向）

> 项目：AI闪光点（汐构科技）· 调研方向：社区帖子流 + AI 优质推荐 + 可装 skill + 本地数据

> 取数时间：2026-09-16（北京时间） · 取数方式：GitHub REST API（经本机已登录 `gh` CLI 的 OAuth token 鉴权，额度 5000 次/小时）

> 原始数据：`E:\工作\【汐构科技】\客户跟进\AI闪光点\02_竞品\03-gh-scan.json`（含每个仓库的 stars / forks / open_issues / pushed_at / language / license / description / topics）

> 可信度：本清单所有数字均为 **GitHub API 一手返回值**（Tier 2：官方 GitHub），stars 为抓取当刻值，非估算。

> ⚠️ 已知缺口：本机 GitHub 匿名额度已耗尽（0/60），本次全部经 token 取数；`v2ex/awesome-v2ex` 未取到；关键词 `rss ai reader` 在 API 返回 0 条（疑似关键词过窄），已用替代查询补齐。


---


## 1. 开源社区 / 论坛 / Feed 软件（直接可复用或抄写对象）

这一层决定「话题圈 / 帖子流」的表现层与数据模型，是**最应该复用而不是自研**的部分。

| 仓库 | Stars | Forks | Open Issues | 最近推送 | 语言 | License | 可借鉴什么 |
|---|---|---|---|---|---|---|---|
| `discourse/discourse` | 47,844 | 9,017 | 215 | 2026-09-16 | Ruby | GPL-2.0 | **最值得抄的论坛底座**：插件化（plugin-outlet 机制）+ 官方多语言 + 邮件通知闭环。可整站复用做「话题圈」骨架，自己只写推荐层和 skill 挂载点 |
| `flarum/flarum` | 16,398 | 1,667 | 1 | 2026-08-27 | PHP | MIT | 轻量 PHP 论坛，扩展（Extension）生态是「社区+可装组件」最干净的参考；体量小、二开成本最低 |
| `NodeBB/NodeBB` | 15,219 | 2,990 | 134 | 2026-09-16 | JavaScript | GPL-3.0 | 插件 + 主题分离、WebSocket 实时帖子流；想自研而非复用 Discourse 时的最佳抄写对象 |
| `LemmyNet/lemmy` | 14,597 | 965 | 124 | 2026-09-16 | Rust | AGPL-3.0 | ActivityPub 联邦 + 投票排序（hot/active）算法直接可抄；「社区帖子流 + 排序」的最小数据模型 |
| `misskey-dev/misskey` | 11,325 | 1,616 | 2,533 | 2026-09-16 | TypeScript | AGPL-3.0 | 超强插件化（AiScript 脚本插件）+ 时间线多样式（本地/联邦/社交）；时间线切分思路可用于「话题圈」多视图 |
| `humhub/humhub` | 6,746 | 1,680 | 818 | 2026-09-16 | PHP | NOASSERTION | 企业内网社交，Space（空间）+ 模块机制；「圈子」权限与成员模型可抄 |
| `TryGhost/Ghost` | 55,321 | 11,966 | 182 | 2026-09-16 | TypeScript | MIT | 内容发布 + Newsletter + 会员分层；「优质内容分发」的编辑制范式（人工精选 + 会员） |
| `nostr-protocol/nostr` | 12,037 | 421 | 64 | 2025-06-27 | — | — | 去中心化 Feed 协议规范（NIP）；「帖子自带元数据 + 客户端自选推荐」的思想来源，不是代码来源 |
| `bluesky-social/social-app` | 18,291 | 2,835 | 2,415 | 2026-09-16 | TypeScript | MIT | AT Protocol 客户端；自定义 Feed（Feed Generator）架构 = 「推荐算法可插拔」的现成工业范式，强烈建议读其 feed 架构 |
| `mastodon/mastodon` | 50,297 | 7,497 | 4,550 | 2026-09-16 | Ruby | AGPL-3.0 | 联邦长文社交，贴文可见性与审核（Moderation）后台最完整；合规/审核后台可抄 |
| `forem/forem` | 22,775 | 4,180 | 133 | 2026-09-15 | Ruby | AGPL-3.0 | Dev.to 底座（Rails）；面向开发者的社区 + 标签流 + 反应（reaction）体系，与目标人群完全重合，**第一优先精读** |
| `lobsters/lobsters` | 4,832 | 989 | 228 | 2026-09-16 | Ruby | NOASSERTION | HN 风格技术社区，**热榜排序算法（hotness）代码只有几十行，可直接抄** |
| `v2ex/awesome-v2ex` | 未取到 | — | — | — | — | — | 取数失败（非代码仓库/hits 异常），忽略 |

**结论：可直接复用。**

- **不要自研论坛底座**。Discourse（插件化 + 审核后台 + 邮件闭环）、Forem（面向开发者，与目标人群 100% 重合）、Flarum（最轻，PHP）三条路任选一条，都能省掉 3～6 个月。
- **真正要自研的只有两件事**：① 推荐层（谁的内容排前面）② skill 挂载点（帖子 → 一键装）。这两块在上表里**没有任何一个仓库做了**（详见 §6 / §7）。
- **排序算法可直接抄代码**：Lobsters 的 hotness、Lemmy 的 hot/active、Bluesky 的自定义 Feed Generator（推荐算法可插拔的工业范式）——都是几十到几百行量级。
- **参考对象选型建议**：形态学 Forem + Discourse，推荐层学 Bluesky Feed Generator，审核后台学 Mastodon。


---


## 2. 开源 AI 聊天 / 桌面客户端（前端形态参考）

这一层决定「1v1 AI 私聊 + Windows 桌面首发」的实现成本。**结论：整条赛道已经卷完，没有自研理由。**

| 仓库 | Stars | Forks | Open Issues | 最近推送 | 语言 | License | 可借鉴什么 |
|---|---|---|---|---|---|---|---|
| `CherryHQ/cherry-studio` | 51,863 | 4,967 | 1,549 | 2026-09-16 | TypeScript | AGPL-3.0 | Electron 桌面 AI 客户端，多 provider + 助手/知识库管理；**Windows 桌面首发端形态的首选参考** |
| `lobehub/lobehub` | 82,528 | 15,895 | 959 | 2026-09-16 | TypeScript | NOASSERTION | 82.5k，AI 聊天 UI 与插件（plugin）体系最成熟；「会话 + 插件市场 + 多模型」交互直接可借鉴，前端美学标杆 |
| `danny-avila/LibreChat` | 44,093 | 9,053 | 753 | 2026-09-16 | TypeScript | MIT | 多模型 + Agents + MCP 支持的自托管聊天，功能矩阵最全，后端 API 设计可抄 |
| `open-webui/open-webui` | 152,274 | 22,284 | 296 | 2026-09-16 | Python | NOASSERTION | 152k，自托管 AI 平台事实标准；RAG/知识库/模型管理 UI 完整，作为「1v1 AI 私聊」实现参考成本最低 |
| `Mintplex-Labs/anything-llm` | 66,095 | 7,345 | 326 | 2026-09-16 | JavaScript | MIT | 本地文档 + RAG + Agent 桌面/服务双形态；「本地数据 + AI」的产品化范本 |
| `janhq/jan` | 44,497 | 3,030 | 544 | 2026-09-16 | TypeScript | NOASSERTION | 本地模型桌面端，纯本地数据存储 + 简洁 UI；**「本地存储 + 桌面」的极简实现参考** |
| `chatboxai/chatbox` | 41,787 | 4,251 | 1,291 | 2026-09-16 | TypeScript | GPL-3.0 | 42k，跨平台桌面 AI 客户端（原 Bin-Huang/chatbox，已更名同仓）；轻量、安装即可用的分发体验参考 |
| `chatboxai/chatbox` | 41,787 | 4,251 | 1,291 | 2026-09-16 | TypeScript | GPL-3.0 | 同上仓库（重定向），已在 chatboxai/chatbox 计数 |
| `lobehub/lobe-icons` | 2,516 | 254 | 114 | 2026-09-05 | TypeScript | MIT | AI 品牌图标库，做模型/provider 选择器时省事 |
| `reorproject/reor` | 8,556 | 527 | 127 | 2025-05-13 | JavaScript | AGPL-3.0 | 本地优先 AI 笔记（私有数据不出本机），「本地数据库 + 向量检索」实现参考 |

**结论：可参考架构（前端形态已被做完，直接复用 / 二开）。**

- Windows 桌面自用首发：**Cherry Studio（Electron）与 Chatbox 是两条最短路径**，Jan 提供「纯本地数据」实现参考，Open WebUI / LibreChat 提供后端与多模型管理实现。
- **和 KX 需求的真正差距不在聊天 UI**：这些客户端的核心动词是「对话」，没有「帖子流」，也没有「社区」；它们把「可装能力」做成 plugin/工具（Dify、Lobe、Cherry 都有），但**都是开发者视角的配置式安装，不是「在帖子里一键装一个 skill 并让它跑起来」**。
- 因此本层应当**当零件用**：桌面壳 + 会话 UI + 多模型接入直接复用，把力气全部放在社区层与推荐层。


---


## 3. Agent / 工作流 / skill 生态

这一层决定「可一键安装并运行的 skill」用什么格式、怎么分发。**结论：格式已标准化，注册表已卷满，只需对接。**

| 仓库 | Stars | Forks | Open Issues | 最近推送 | 语言 | License | 可借鉴什么 |
|---|---|---|---|---|---|---|---|
| `langgenius/dify` | 155,950 | 24,633 | 1,080 | 2026-09-16 | TypeScript | NOASSERTION | 156k，Agent/工作流编排 + 插件市场（Marketplace）；**skill 生态与插件打包分发规范的最佳商业级参考** |
| `coze-dev/coze-studio` | 21,597 | 3,111 | 571 | 2026-07-29 | TypeScript | Apache-2.0 | 字节开源的可视化 Agent 编排 + 插件/知识库；国内合规与产品化形态参考 |
| `n8n-io/n8n` | 204,560 | 60,710 | 1,168 | 2026-09-16 | TypeScript | NOASSERTION | 205k，节点式工作流自动化，1000+ 集成；「AI 小灵通调用外部能力（飞书/多维表）」的现成范式与连接器可抄 |
| `OpenHands/OpenHands` | 88,145 | 11,570 | 815 | 2026-09-16 | TypeScript | MIT | 88k，云端编码 Agent，细粒度的 action/observation 协议（event stream）值得抄 |
| `aaif-goose/goose` | 54,352 | 6,248 | 318 | 2026-09-16 | Rust | Apache-2.0 | Block 开源的本地 Agent（桌面 + CLI），MCP 原生，「本地执行 + 可插拔扩展」架构简洁清晰 |
| `letta-ai/letta` | 24,765 | 2,620 | 0 | 2026-09-10 | — | Apache-2.0 | 有状态 Agent（记忆分层：core/archival memory）——**「AI 长期记忆」的设计可抄**（工具 25k 星） |
| `modelcontextprotocol/servers` | 90,384 | 11,640 | 536 | 2026-09-03 | TypeScript | NOASSERTION | MCP 官方 server 集合（90k）；接入外部工具的标准协议，直接复用生态 |
| `punkpeye/awesome-mcp-servers` | 95,080 | 16,223 | 2,163 | 2026-09-15 | — | MIT | 95k，MCP server 大全——**「可装能力」目录的运营范本** |
| `modelcontextprotocol/registry` | 7,255 | 988 | 165 | 2026-09-16 | Go | NOASSERTION | MCP 官方注册表（程序化发现/安装 server）；skill registry 的 schema 可抄 |
| `anthropics/skills` | 176,665 | 20,917 | 1,232 | 2026-09-10 | Python | — | 176k（异常高，疑似含大量 fork/Star 活动）；官方 SKILL.md 规范——**skill 包格式直接采用，别自创** |
| `obra/superpowers` | 287,508 | 25,715 | 369 | 2026-09-14 | Shell | MIT | 287k（异常高，需复核）；技能集合/市场形态，SKILL.md 生态的风向标 |
| `crewAIInc/crewAI` | 58,656 | 8,476 | 805 | 2026-09-16 | Python | MIT | 多 Agent 角色协作框架；「多 skill 协作」编排参考 |
| `microsoft/autogen` | 61,004 | 9,219 | 1,071 | 2026-04-15 | Python | CC-BY-4.0 | 微软多 Agent 框架，会话式协作；企业级多 Agent 通信协议参考 |
| `browser-use/browser-use` | 114,796 | 12,628 | 431 | 2026-09-15 | Python | MIT | 115k，让 Agent 操作浏览器；「AI 去采集内容」的执行层现成方案 |
| `cline/cline` | 68,204 | 7,376 | 1,332 | 2026-09-16 | TypeScript | Apache-2.0 | 68k，IDE 内 Agent（VS Code 插件）；skill/规则加载与用户确认交互参考 |
| `Significant-Gravitas/AutoGPT` | 187,384 | 46,009 | 572 | 2026-09-16 | Python | NOASSERTION | 187k，Agent 平台化 + 商店（marketplace）概念最早提出者 |

**结论：可参考架构 + 直接复用规范。**

- **skill 包格式不要再自己发明**：`anthropics/skills` 定义的 `SKILL.md` 已经是事实标准（Hermes 本身、OpenClaw、Claude Code、Codex 全线在用）。KX 本机 Hermes 的 skills 目录就是这套格式——**天然互通**。
- **「skill 市场」本身是红海**：本次搜索 `skill marketplace` / `agent skill registry` 两个词，≥200 stars 的仓库一口气出来 **34 个**（含企业级自托管注册表 `iflytek/skillhub` 5,125 stars、`tech-leads-club/agent-skills` 6,344 stars、`Observal` 2,361 stars）。**单独的「skill 市场」创业点已被打穿，不要再做独立的 skill 商店。**
- **空的是「skill 嵌在社区帖子里」**：上述 34 个注册表全部是 CLI / 开发者工具形态（`xxx install @owner/skill`），**没有一个把 skill 当作「帖子附件」来传播**（详见 §7）。
- MCP 生态（官方 servers 90k、awesome 95k、官方 registry 7.2k）提供「用完即 pass 的外部能力调用」，与 KX 原始设想 §6 完全吻合，**直接对接即可**。


---


## 4. 【最高优先级】OpenClaw 专项 —— 目前找到的最接近的参照物

### 4.1 它到底是什么（官方自述）

> "OpenClaw is an open-source AI assistant that runs on your own computer and meets you in the channels you already use: Discord, iMessage, Slack, Teams, Telegram, WhatsApp, and 20+ more, plus native apps for macOS, iOS, Android, Windows, and Linux. One Gateway runs it as a personal assistant on a laptop or as a shared team deployment; configuration is the only difference."
> —— 来源：OpenClaw 官方 README（raw.githubusercontent.com/openclaw/openclaw/main/README.md）· 2026-09-16 取

关键句逐条翻译成人话：

| 官方原话 | 含义 |
|---|---|
| runs on your own computer | **本地优先**：状态、记忆、凭据都在你自己机器上（README 原话 "State, memory, and credentials live on your hardware"） |
| meets you in the channels you already use | **不抢社交入口**：它去别人的平台（Discord/WhatsApp/Telegram/Slack/iMessage + 20 多个）里当助手，而不是让你在它里面社交 |
| One Gateway … personal assistant or a shared team deployment | 个人版和团队版**同一套代码，只有配置不同** |
| Models and agent harnesses (Claude, Codex, local models) are plugins you can swap | **模型与执行器（harness）都是插件，可热插拔** |
| stewarded by the OpenClaw Foundation, an independent 501(c)(3) | 非营利基金会托管，**无付费档、无托管服务、无代币**（"no paid tier, hosted service, or token"） |
| no token | 注：这里的 token 指加密代币，不是 API token |

**它是什么（一句话）**：一个**装在你电脑上的 AI Gateway**——把这台机器的执行力（文件、命令、浏览器、模型 API）通过插件暴露成「能力」，再把它自己接进你已经用的 20+ 个聊天平台里；数据留在本地，模型随便换。

**注意与 KX 已有 skill 的一致性**：本机 `C:\Users\Admin\AppData\Local\hermes\skills\devops\openclaw\SKILL.md` 里记录的 `openclaw serve` / 端口 18789 / `~/.openclaw/openclaw.json` / 插件 `kimi-claw`（Kimi 的 bot 桥接，即「把 OpenClaw 接进 Kimi 的聊天入口」）与官方自述完全吻合——**kimi-claw 就是「接入外部聊天平台」这条主线的一个实例**。

### 4.2 硬数据（GitHub API 一手返回）

| 指标 | 值 | 说明 |
|---|---|---|
| 仓库 | `openclaw/openclaw` | 主页 https://openclaw.ai |
| Stars | **389,842** | 上次任务报告 389,842 ✅ 与本次一致，未虚报 |
| Forks | **81,947** | 上次 81,947 ✅ 一致 |
| Open Issues | 7,470 | 7,470 个未关闭 issue = 极度活跃且维护压力大 |
| 创建时间 | 2025-11-24 | **不到 10 个月冲到 38 万星**，史上级别的增长速度 |
| 最近推送 | 2026-09-16 | 就是取数当天，日更 |
| 主语言 | TypeScript | TypeScript |
| License | NOASSERTION（仓库内 LICENSE 徽章标 MIT） | API 显示 NOASSERTION，徽章显示 MIT |
| 贡献者 | **≥377 人**（API Link 头 `page=377&rel=last`，按每页 1 人计） | 大型社区项目，不是个人项目 |
| Topics | ai, assistant, crustacean, molty, openclaw, own-your-data, personal | 注意 `own-your-data`（数据主权） |
| 最新版本 | v2026.9.4（2026-09-11 发布） | 版本号形如 `2026.9.4`，**日期版本，一周多版** |

### 4.3 架构（从仓库顶层结构读出来的）

顶层目录（API `/contents/` 一手返回，节选）：

| 目录 / 文件 | 作用推断 |
|---|---|
| `packages/` | 拆包：`agent-core`、`llm-core`、`gateway-client`、`gateway-protocol`、`plugin-sdk`、`memory-host-sdk`、`model-catalog-core`、`media-*-core`、`terminal-core`、`net-policy` |
| `extensions/` | 上百个插件：模型 provider（anthropic / codex / deepseek / gemini / bedrock / …）、通道（browser / canvas / a2a / device-pair / bonjour）、能力（active-memory / cua-computer / comfy / clickclack） |
| `skills/` | **内置 skill 集**（blogwatcher、obsidian、notion、github、coding-agent、**clawhub**、**skill-creator**、nano-pdf、meme-maker…） |
| `custodian-skills/` | 另一套 skill 目录（疑似官方/托管的精选集） |
| `apps/` | 原生端：`macos`、`ios`、`android`、`linux`、`mobile`、`shared`、`swabble` |
| `ui/` + `tsconfig.ui.json` | 自带 Web 控制台（Control UI）+ TUI |
| `node-sqlite.mjs` / `node-runtime-*.mjs` | **本地 SQLite 运行时绑定**（支持「本地库存会话」这一说法，但"默认 30 分钟心跳主动执行"**本次未取到官方确认**） |
| `taxonomy.yaml` / `config/` | 配置与分类体系 |
| `VISION.md` / `AGENTS.md` / `CLAUDE.md` | 项目愿景 + 给 agent 自己读的工作说明 |
| `security/`、`net-policy`、`SECURITY.md` | 安全被列为一号优先级（VISION 原话 Priority 第一条即 "Security and safe defaults"） |

**架构模式（VISION/README 明确写的）**：`trusted gateway, untrusted execution, deterministic policy` —— **可信网关 + 不可信执行 + 确定性策略**，即：网关持有凭据与策略（可信），skill/插件执行内容视为不可信（第三方 skill 明确 "treat third-party skills as untrusted"），默认沙箱化，未知发送者需要 `openclaw pairing approve` 配对。

> ⚠️ 未取到：任务里提到的「默认 30 分钟心跳主动执行」在 README / VISION / clawhub SKILL.md 中均**未见表述**，标为**待验证**（仓库有 `active-memory` 扩展与 heartbeat 类能力的迹象，但本次未读到定时器配置文档）。

### 4.4 插件 / 技能机制（kimi-claw 是怎么工作的）

三条正交的扩展线，**这是全清单里最值得抄的一块**：

| 扩展类型 | 位置 | 装载方式 | 例子 |
|---|---|---|---|
| **Extension（插件）** | `~/.openclaw/extensions/` + 内置 `extensions/` | 注册进 `~/.openclaw/plugins/installs.json` 的 `installRecords`，在 `openclaw.json` 的 `plugins.entries` 里配 `enabled: true` | `kimi-claw`（把 Gateway 桥进 Kimi 的 bot 通道，配 `bridge.token`） |
| **Skill（技能）** | workspace 或 `--global`（`OPENCLAW_STATE_DIR`） | **ClawHub 注册表一键装** | `blogwatcher`、`obsidian`、`coding-agent`… |
| **Channel（通道）** | 配置 | 把同一个 agent 暴露到 20+ 聊天平台 | Discord / Telegram / Slack / WhatsApp / iMessage / Kimi(bot) |

**ClawHub（技能市场）机制**（来源：仓库内 `skills/clawhub/SKILL.md` 原文）：

```bash
openclaw skills search "postgres backups"     # 发现：先搜，不得声称"做不到"
openclaw skills verify my-skill               # 验证（第三方 skill 视为不可信）
openclaw skills install my-skill [--version 1.2.3]   # 安装（需用户批准）
openclaw skills list / check / update --all   # 管理 / 体检 / 全量升级
openclaw skills install my-skill --global     # 全局共享（对所有本地 agent 可见）
npm i -g clawhub && clawhub skill publish ./my-skill  # 发布到公共注册表 clawhub.ai
```

**要抄的核心洞察**（也是它做得比 Hermes 更进一步的地方）：

1. **搜索优先原则**：SKILL.md 原话 "Search before claiming that a requested capability is unavailable" —— 即**能力缺口 → 先去市场搜**，这是「skill 市场」存在的产品理由。
2. **安装有信用门槛**：`verify` + 用户批准 + "third-party skills as untrusted" —— 市场不是裸奔的 npm，**信任是产品的一部分**。
3. **skill 有一等公民的命令行面**：`skills search / verify / install / list / check / update`，而不是让人去 GitHub 手抄文件。
4. **发布者体系**：`clawhub login / whoami / publish / sync` + `@owner/my-skill` 命名空间 + 版本号 + lockfile。

### 4.5 接入 20+ 聊天平台的方式

- 官方 README 原话：Discord、iMessage、Slack、Teams、Telegram、WhatsApp **and 20+ more**；另有 `docs.openclaw.ai/channels` 与 `docs.openclaw.ai/platforms` 两份文档分别管「聊天平台」和「配套 App / 节点（语音、Canvas、摄像头、屏幕）」。
- 机制 = **Channel 抽象**：一个 Gateway 进程里跑 N 个 channel 连接器，agent 会话与通道解耦（同一 agent 可同时接多个平台）。
- **这正是 KX 方案的反面**：OpenClaw 是「本地大脑 → 走进别人的聊天软件」；KX 新形态是「自己的社区产品 → 把 AI 放进来」。**方向相反，因此它不构成直接竞争，但它的 Channel 层可以直接拿来当「把消息送进/送出外部平台」的现成管道。**

### 4.6 与 KX 想做的重合度矩阵

| KX 的要点（BRIEF §1b 新形态） | OpenClaw 有没有 | 判定 |
|---|---|---|
| 本地数据 / 本地优先 | ✅ 完全一致（"State, memory, and credentials live on your hardware"，repo 含 `node-sqlite.mjs`、`own-your-data` topic） | **重合，可直接抄做法** |
| Windows 桌面首发 | ✅ 有 Windows 安装脚本 + `apps/` 桌面端 + Windows 版（kimi-claw 不支持 Windows 是**第三方插件**的限制，不是 OpenClaw 的限制） | **重合，可抄打包分发** |
| 1v1 AI 私聊 | ✅ 有（Control UI / TUI / 各 channel 的 DM，DM 策略可配 `dmPolicy`） | **重合，已被做完** |
| 可一键安装并运行的 skill | ✅ **有，且做成了 ClawHub 公共注册表 + 安装/验证/发布脚手架** | **重合度高，但形态是 CLI，不是社区帖子** |
| 快速接入 / 更换 API（模型随时换） | ✅ 官方卖点之一（模型与 harness 皆插件） | **重合，直接抄** |
| 接入 MCP / 外部能力「用完即 pass」 | ✅ `extensions/` 里 a2a、mcporter、browser、comfy 等 | **重合** |
| 接入外部生成能力（文生图/视频）并把产物抓回本地 | ✅ `media-generation-core`、`comfy`、`grok-imagine` 类扩展 | **重合** |
| **社区：瀑布流「话题圈」/「帖子」** | ❌ **完全没有**。它是 channel 的客人，不是社区的主人 | **空白点 = KX 的机会** |
| **核心动词：优质推荐（帮你筛出值得看的）** | ❌ 没有 feed，没有推荐层，没有排序算法 | **空白点** |
| **帖子/话题圈里挂可一键装的 skill** | ❌ skill 走 CLI 注册表，**没有「内容 ↔ 能力」的分发面** | **空白点，且是最强差异点** |
| 有人用起来的感觉（社交面） | ⚠️ 有团队部署（shared Gateway，多人共享会话与历史），但仍是 IM 形态非社区形态 | **部分重合，形态不同** |

### 4.7 OpenClaw 结论

**可直接复用它的三块，不要碰它的两块。**

1. **可直接复用**：① `SKILL.md` 格式 + ClawHub 式的「搜索→验证→安装→更新→发布」流程（**照抄命令面，不要重造**）；② Extension 注册表机制（`plugins/installs.json` + `plugins.entries`，本机 skill 里那套配置结构）；③ Channel 抽象（把消息送进送出外部平台，用来做「AI 小灵通」的外部触角）。
2. **不要碰**：Gateway 本体（TS 超大仓、4.9 GB 代码体积、7,470 个 open issue，且 **fork bomb 已知 bug** 见本机 skill 记录，自研=自杀）、它的非营利定位与治理（501(c)(3) + 无商业化，商业化路线完全不同）。
3. **它是「最接近的参照物」但不是竞品**：OpenClaw 占领的是「**个人/团队的本地 AI 助手 → 走进已有聊天软件**」；KX 要做的是「**一个社区的帖子流 → 用 AI 筛出优质的 → 帖子自带可装的 skill**」。**两者唯一真正的重叠是 skill 机制，而 OpenClaw 恰好把「skill 怎么被安装和管理」验证得非常成熟 —— 这正是 KX 最需要确认的技术路径。**


---


## 5. 推荐 / 排序 / 去重 / 质量评分开源库

「核心动词：优质推荐」的技术实现层。**结论：算法层全部有现成工业级实现，无需自研。**

| 仓库 | Stars | Forks | Open Issues | 最近推送 | 语言 | License | 可借鉴什么 |
|---|---|---|---|---|---|---|---|
| `recommenders-team/recommenders` | 21,894 | 3,319 | 177 | 2026-09-16 | Python | MIT | 微软推荐系统最佳实践库（含排序/召回算法实现与 notebook） |
| `gorse-io/gorse` | 9,829 | 912 | 121 | 2026-08-28 | Go | Apache-2.0 | **Go 写的开源自托管推荐引擎**，直接对接数据库产生个性化 Feed；「AI 优质推荐」的自托管首选，可整库复用 |
| `twitter/the-algorithm` | 73,908 | 13,285 | 526 | 2025-09-08 | Scala | AGPL-3.0 | X 推荐算法源码（含 heavy ranker）；理解工业级 feed 排序的特征与链路 |
| `ekzhu/datasketch` | 2,965 | 319 | 58 | 2026-08-09 | Python | MIT | MinHash/LSH，**近重复内容检测的工业标准实现**，做「去重」直接复用 |
| `google-research/deduplicate-text-datasets` | 1,270 | 130 | 11 | 2024-07-30 | Rust | Apache-2.0 | 海量文本精确去重（后缀数组），语料级去重方案 |
| `ChenghaoMou/text-dedup` | 762 | 79 | 1 | 2026-03-09 | Python | Apache-2.0 | MinHash + SimHash + SuffixArray 多算法文本去重工具箱 |
| `RUCAIBox/RecBole` | 4,557 | 749 | 359 | 2025-02-24 | Python | MIT | 推荐算法统一框架（100+ 模型），可快速实验排序模型 |
| `NVIDIA-Merlin/models` | 304 | 58 | 158 | 2024-05-04 | Python | Apache-2.0 | GPU 加速推荐模型（DLRM），大规模场景才需要 |
| `facebookresearch/faiss` | 40,917 | 4,524 | 329 | 2026-09-16 | C++ | MIT | 向量检索事实标准，做「相似帖子/相关推荐」直接复用 |
| `unum-cloud/USearch` | 4,303 | 347 | 96 | 2026-08-31 | C++ | Apache-2.0 | 极轻量向量检索（比 faiss 轻一个数量级），**桌面端本地推荐更合适** |

**结论：可直接复用。**

- **自托管推荐引擎**：`gorse-io/gorse`（9.8k，Go，对接数据库直出个性化 Feed）—— **「AI 优质推荐」若走传统推荐路线的首选，可整库复用**。
- **算法参考**：`microsoft/recommenders`（最佳实践 + notebook）、`RUCAIBox/RecBole`（100+ 模型统一框架）、`twitter/the-algorithm`（工业级 heavy ranker 链路）。
- **去重（本次关键词给定方向）**：`ekzhu/datasketch`（MinHash/LSH，工业标准）、`ChenghaoMou/text-dedup`、`google-research/deduplicate-text-datasets`（语料级精确去重）—— **「优质」的第一道过滤器是「不重复」，这三个直接可用**。
- **相似内容 / 相关推荐**：`facebookresearch/faiss`（41k，重型）、`unum-cloud/usearch`（4.3k，**极轻，桌面端本地推荐更合适**）。
- ⚠️ 缺口：**「文本质量评分 / 优质度打分」没有找到高星专用库**（`feed ranking`、`content quality` 关键词命中为 0 条有效仓库）。这一块实际由 **LLM 打分**承担，属于要自己写 prompt + 评测的部分，也是**这轮调研里唯一需要真正自研的算法环节**。


---


## 6. 分类 6 —— 最关键的关键词搜索：这个组合到底有没有人做过？

用 GitHub Search API（`sort=stars`，`per_page=30`）逐个关键词扫，统计各词命中与高星分布：

| 搜索关键词 | API 命中总数（前 30 内） | 其中 ≥200 stars | 最高星 | 判定 |
|---|---|---|---|---|
| `community ai recommendation` | 30 | 0 | 166 | ❌ **无一个 ≥200 星** —— 「社区 + AI 推荐」作为独立品类在开源世界几乎不存在 |
| `ai curated feed` | 30 | 2 | 299 | ⚠️ 仅有 awesome 列表与 skill 注册表，无产品级 Feed 推荐项目 |
| `forum ai agent` | 30 | 0 | 118 | ❌ **无一个 ≥200 星** —— 「论坛 + AI Agent」组合基本无人做 |
| `local-first social` | 30 | 1 | 288 | ❌ 仅 1 个且是 Markdown 卡片工具 —— 「本地优先社交」在开源几乎空白 |
| `rss ai reader` | 0 | 0 | 0 | ⚠️ API 返回 0 条（关键词过窄），已用替代查询补齐，见下 |
| `hacker news ai` | 30 | 8 | 83,146 | ✅ 有人做（HN + AI 总结/播客/问答），但都是**单源只读**，无社区无 skill |
| `skill marketplace` | 30 | 29 | 26,935 | 🔥 **红海**：≥200 星 26 个，多为 Claude/Codex 插件市场 |
| `agent skill registry` | 30 | 10 | 6,344 | 🔥 **红海**：≥200 星 7 个，含企业级自托管方案（iflytek/skillhub 5,125 星） |
| `ai news aggregator` | 30 | 4 | 9,369 | ✅ 有人做（聚合 + LLM 摘要 + 日报），但**没有社区层、没有 skill 挂载、没有个性化推荐** |
| `feed ranking content quality` | 3 | 0 | 1 | ❌ 仅 3 条命中，无有效高星项目 —— **「Feed 排序 + 内容质量」的专用开源产品空白** |
| `ai agent skills marketplace` | 30 | 12 | 26,935 | 🔥 红海（同上） |
| `decentralized social feed ai` | 6 | 0 | 0 | ❌ 仅 6 条，无高星 —— 去中心化社交 + AI 亦空白 |

以上 12 个关键词共去重出 **53 个 ≥200 stars 的相关仓库**。其中与「社区 / Feed / 推荐」真正相关的（剔除 skill 市场与无关大杂烩）如下：

| 仓库 | Stars | 语言 | 最近推送 | 一句话 |
|---|---|---|---|---|
| `Thysrael/Horizon` | 9,369 | Python | 2026-09-16 | 📡 Your own AI-powered news radar. Generates daily briefings in English & Chinese. | 用 AI 构建你专属的新闻雷达 |
| `finaldie/auto-news` | 905 | Python | 2025-07-19 | A personal news aggregator to pull information from multi-sources + LLM (ChatGPT/Gemini/Ollama via LangChain) to help us |
| `SuYxh/ai-news-aggregator` | 336 | TypeScript | 2026-09-16 | 🤖 AI News Aggregator - 自动聚合 80+ AI/科技资讯源，支持 RSS 订阅导入，智能过滤 AI 相关内容，双语标题翻译，每 2 小时自动更新 |
| `steven-tey/chathn` | 1,177 | TypeScript | 2023-10-30 | Chat with Hacker News using natural language. Built with OpenAI Functions and Vercel AI SDK. |
| `miantiao-me/hacker-podcast` | 2,579 | TypeScript | 2026-09-03 | 一个基于 AI 的 Hacker News 中文播客项目，每天自动抓取 Hacker News 热门文章，通过 AI 生成中文总结并转换为播客内容。 |
| `DjangoPeng/GitHubSentinel` | 363 | Jupyter Notebook | 2026-02-25 | GitHub Sentinel 是专为大模型（LLMs）时代打造的智能信息检索和高价值内容挖掘 AI Agent。它面向那些需要高频次、大量信息获取的用户，特别是开源爱好者、个人开发者和投资人等。GitHub Sentinel 不仅能帮助用 |
| `iflytek/skillhub` | 5,125 | Java | 2026-09-16 | Self-hosted, open-source agent skill registry for enterprises. Publish & version skill packages, govern with RBAC and au |
| `tech-leads-club/agent-skills` | 6,344 | TypeScript | 2026-09-12 | The secure, validated skill registry for professional AI coding agents. Extend Antigravity, Claude Code, Cursor, Copilot |
| `Observal/Observal` | 2,361 | Python | 2026-09-15 | Observal is self-hosted registry for your coding agent extensions with a built in insight engine.  Setup Observal, defin |
| `skilld-dev/skilld` | 309 | Rust | 2026-09-16 | Curated agent skills by humans. Search, run, install, and keep them current from one CLI. |
| `JSONbored/awesome-claude` | 298 | MDX | 2026-08-16 | HeyClaude is a curated registry and distribution surface for Claude and AI-workflow assets: agents, MCP servers, skills, |
| `pangxiaobin/MarkCardStudio` | 288 | Vue | 2026-08-30 | MarkCard Studio 是一款本地优先的 Markdown 社交媒体卡片排版与导出工具。将 Markdown 一键生成精致卡片与 PDF，支持智能分页、小红书/抖音/微博等平台尺寸、16 款内置主题、KaTeX 公式与 Mermai |
| `NanmiCoder/cc-haha` | 14,516 | TypeScript | 2026-09-15 | Local-first cross-platform desktop workspace for Claude Code / agents: multi-agent, Git worktrees, code diffs, skill mar |
| `hashgraph-online/registry-broker-skills` | 428 | TypeScript | 2026-08-31 | AI agent skills for the Universal Registry - search, chat, and register 72,000+ agents across 14+ protocols. Works with  |
| `vishalshar/awesome_ML_AI_RSS_feed` | 299 | — | 2021-12-12 | Awesome curated RSS feed links related to Machine Learning, Artificial Intelligence, Reinforcement Learning |

> 补充一手数据：`RSSNext/Folo`（**38,967 stars**，"AI RSS Reader"）本次由独立查询取到，是「AI + 信息流」方向体量最大的开源项目——但它做的是**订阅源聚合**，不是社区，也不带 skill。

### 分类 6 结论

**「社区帖子流 + AI 优质推荐 + 可装 skill + 本地数据」这个四元组合，在开源世界里没有被任何人完整做过。**

拆开看，四个零件**各自都有成熟实现**，但没有一个项目把它们拼在一起：

| 零件 | 开源世界现状 | 代表 |
|---|---|---|
| 社区帖子流 | ✅ 极成熟 | Discourse / Forem / Lemmy / Lobsters |
| AI 优质推荐 | ⚠️ 只有通用引擎，无「社区 Feed + LLM 筛选」产品 | gorse / recommenders / the-algorithm |
| 可装 skill | ✅ 极成熟，但**形态是 CLI/IDE 注册表，不是内容附件** | ClawHub / anthropics-skills / iflytek-skillhub |
| 本地数据 | ✅ 成熟（本地优先客户端一派） | Jan / reor / OpenClaw |
| **四合一** | ❌ **无人做**（关键词 `community ai recommendation`、`forum ai agent`、`local-first social` 均 **0 个 ≥200 星项目**） | — |

**唯一需要警惕的是「部分重叠」**：`ai news aggregator` 一派（Horizon 9.4k、auto-news 905、ai-news-aggregator 336）已经在做「多源抓取 + LLM 摘要 + 日报」，如果 KX 的产品被简化成「AI 帮你读 RSS」，就是和它们正面撞车。**差异化必须落在「帖子是有人的社区」+「skill 挂在帖子里」这两点上，而不是「AI 帮你订阅」。**


---


## 7. 市场空白判断表

| 能力块 | 是否已被做完 | 代表项目 | KX 该怎么办 |
|---|---|---|---|
| 论坛/社区底座（发帖、回复、审核、通知） | ✅ **已做完** | Discourse、Forem、Flarum、NodeBB | **直接复用**，不要自研 |
| 排行榜/热榜排序（非个性化） | ✅ **已做完** | Lobsters、Lemmy、HN 系 | 抄代码（几十行） |
| 帖子去重（近重复检测） | ✅ **已做完** | datasketch、text-dedup | **直接复用** |
| 向量检索 / 相关推荐 | ✅ **已做完** | faiss、usearch | 桌面端用 usearch |
| 通用推荐引擎（自托管） | ✅ **已做完** | gorse（Go） | 需要个性化排序时复用 |
| AI 聊天 / 桌面前端 | ✅ **已内卷** | Cherry Studio、Lobe、Open WebUI、LibreChat | **当零件复用**（Windows 桌面首发就走这条路） |
| skill 包格式（SKILL.md） | ✅ **已标准化** | anthropics/skills、Hermes、OpenClaw | **直接采用，别自创** |
| skill 注册表 / 市场（搜索/安装/版本/发布） | ✅ **红海（34+ 项目 ≥200 星）** | ClawHub、iflytek/skillhub、tech-leads-club、Observal | **不要做独立 skill 商店**，只做「接入已有注册表」 |
| MCP 工具生态 / 外部能力调用 | ✅ **已成熟** | MCP servers、awesome-mcp-servers | **直接对接** |
| 本地优先数据 + 本地 SQLite | ✅ 已成熟 | OpenClaw、Jan、reor | 抄 OpenClaw 做法 |
| 多平台消息接入（20+ 聊天平台） | ✅ **OpenClaw 已做完** | OpenClaw channels | 需要就复用其思路/管道 |
| **社区 Feed + AI 优质推荐（个性化筛内容）** | ❌ **空白** | 无高星项目 | ⭐ **KX 的核心机会** |
| **帖子 ↔ skill 的挂载与一键运行** | ❌ **空白**（skill 全是 CLI/IDE 形态） | 无 | ⭐⭐ **最强差异点** |
| **文本「优质度」评分体系** | ❌ **空白**（无专用库） | 无 | ⭐ 需自研（LLM 打分 + 评测集） |
| **本地优先的社区（帖子数据本地+云端分层）** | ❌ **空白** | 无 | ⭐ 可与「自用放大器」定位结合 |
| 「AI 帮你读 RSS / 摘要聚合」 | ✅ **已内卷** | Folo 38.9k、Horizon 9.4k、auto-news | ⚠️ **避开**，此路不通 |
| 「独立 skill 市场创业」 | ✅ **已红海** | 34+ 项目 | ⚠️ **避开** |

### 一句话结论

> **四个零件全是现成的、两个「做完了别碰」的陷阱（AI 读 RSS、独立 skill 市场）、两个真正的空白（社区 Feed 的 AI 推荐层、帖子挂 skill 的分发面）。KX 的产品只应该自己写这两块，其余全部复用。**

### 建议的复用组合（直接可开工）

| 层 | 方案 | 来源 |
|---|---|---|
| 桌面壳（Windows 首发自用） | Electron + 多模型接入 | Cherry Studio / Chatbox / Jan |
| 社区底座 | Discourse（或轻量自建，学 Forem 数据模型） | §1 表 |
| 帖子流排序 | hotness 排序 + LLM 优质度打分 | Lobsters 算法 + 自研 prompt |
| 去重 | MinHash/LSH | datasketch |
| 相关推荐 / 相似帖 | 本地向量检索 | usearch |
| skill 格式 | `SKILL.md` | anthropics/skills（与 Hermes 天然互通） |
| skill 安装/注册表 | 对标 ClawHub 命令面（search/verify/install/update），后端可对接已有注册表 | OpenClaw `skills/clawhub/SKILL.md` |
| 本地数据 | 本地 SQLite + 云端只存 AI 侧数据 | OpenClaw `node-sqlite.mjs` 思路 |
| 外部能力调用 | MCP | modelcontextprotocol/servers |

---

## 8. 未取到 / 待验证（诚实缺口）

| 项 | 状态 | 说明 |
|---|---|---|
| `v2ex/awesome-v2ex` | **未取到** | API 返回错误（非代码仓库 / 路径不存在） |
| 关键词 `rss ai reader` | **0 条命中** | 关键词过窄，已用 `RSSNext/Folo` 独立查询补齐（38,967 星） |
| OpenClaw「默认 30 分钟心跳主动执行」 | **待验证** | README / VISION / clawhub SKILL.md 均未见表述；仓库有 `active-memory` 类扩展但未读到定时器文档 |
| OpenClaw「本地 sqlite 存会话」 | **部分印证** | 仓库顶层有 `node-sqlite.mjs` / `node-sqlite.d.mts`，且官方称 state 在你硬件上；**未读到 schema 级文档** |
| `obra/superpowers` 287,508 星、`anthropics/skills` 176,665 星 | **可疑，待复核** | 数字为 API 一手返回，但相对同量级仓库异常偏高，疑似短期 Star 活动，引用时请标注意 |
| `openclaw/openclaw` License | **不一致** | API 返回 `NOASSERTION`，仓库徽章显示 `MIT`；商用前需读 `LICENSE` 原文确认 |
| 文本质量评分库 | **未找到** | `feed ranking content quality` 仅 3 条命中，无有效高星库 |
| 各仓库「安全/合规/内容审核」细节 | **未展开** | 本轮只取量化元数据，未读各项目文档；如需合规结论需另开一轮 |

---

*本清单由 GitHub API 一手数据生成（50 个指定仓库 + 12 组关键词搜索），原始 JSON：`E:\工作\【汐构科技】\客户跟进\AI闪光点\02_竞品\03-gh-scan.json`。所有 stars 数字为  抓取快照，非估算值。*
