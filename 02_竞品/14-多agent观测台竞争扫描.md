# 多 agent 统一观测台：竞品空白验证

> 调研日期：2026-09-16 · 项目：AI闪光点（汐构科技）
> 核心问题：**「在一个地方统一看见我自己所有本地 AI agent 的任务进度 / 产物 / 记忆」——这件事在 2026 年 9 月到底有没有人做成？**
> 规范：BRIEF §3。所有数字带来源 URL + 日期；取不到写「未取到」。Tier 1 = 官方文档 / 应用商店；Tier 2 = 官方 GitHub / 主流媒体；Tier 3 = 个人博客 / 论坛 / 未验证站点。

---

## 0. 一句话结论（先给答案）

| 维度 | 是否有人做成 | 判定 |
|---|---|---|
| **统一看「任务进度」** | **已有人做，且已成红海** | 部分被占 · 但**只覆盖 coding agents**，且**单厂商层面已被官方免费吃掉** |
| **统一看「完成产物」** | 少数产品做了（diff 卡 / 成本台账 / 工作树） | 部分被占 · 未做成「可归档、可检索、可评分」 |
| **统一看「记忆」** | **没有人做成** | **真空** · 现有产品是「给 agent 喂记忆」而非「给人看记忆」 |
| **面向「使用 agent 的个人」而非「开发 agent 的工程师」** | 极少数（AgentsRoom / MyAgens） | 近乎真空 · 主流产品全部卖给工程团队 |

**总结论：这不是真空，是「进度层红海 + 记忆层真空」的错位市场。**「多 agent 统一观测台」这个词已经被至少 **20 个 hits>200 stars 的开源项目 + 2 个商业产品 + 1 个第一方官方功能**占据——但它们全部锁死在「coding agent 的并行会话管理」这一狭窄定义上，且**厂商正在亲自下场把单厂商聚合免费化**。真正的空白不在「看见」，在「记忆可浏览 + 非编码 agent + 面向个人」。

---

## 1. Agent 可观测性 / 控制台类产品：全部是「给开发 agent 的工程师」用的

这是本报告最关键的一条区分（KX 任务里的加粗问题）。

| 产品 | 给谁用 | 主要卖点 | 能否同时看 Codex + Claude Code + Hermes | 许可 / 定价 | Tier |
|---|---|---|---|---|---|
| **Langfuse** | **开发 agent 的工程师 / 平台团队** | trace + 评测 + prompt 管理，一套循环 | **看 Codex ✅、Claude Code ✅**（官方插件，靠各家 hook）；**Hermes ❌ 未取到支持** | MIT 核心，自托管免费；Pro $199/月 | Tier 1（官方站）+ Tier 2（官方 GitHub） |
| **LangSmith** | **同上，且锁 LangChain / LangGraph 生态** | trace + 产线 eval + 托管部署 | **未取到**（无 coding agent 插件） | 闭源；Plus $39/座/月 | Tier 1 |
| **Helicone** | **工程师（最小改造成本）** | 换 base URL 即抓全量请求、成本、session | **未取到**（只看 HTTP 边界，看不到内部步骤） | Apache 2.0；**已于 2026-03 起进入维护模式，被 Mintlify 收购** | Tier 3（第三方对比文，待验证） |
| **AgentOps** | **工程师（多步 agent 框架）** | session 回放 + 每 agent 成本归因 | **未取到** | MIT，免费 5k events/月；Pro $40/月 | Tier 3（待验证） |
| **Braintrust** | **工程师（eval 优先团队）** | eval 为主，trace 服务于 eval | **未取到** | 闭源；Pro $249/月 | Tier 1（官网）+ Tier 3 |
| **W&B Weave** | **已有 ML 团队的工程师** | 蹭 W&B 控制台 | **未取到** | 闭源 | Tier 3 |
| **Arize Phoenix** | **工程师（OpenTelemetry 派）** | OpenInference 语义约定，Phoenix 与 Langfuse 可互读 trace | **未取到** | 开源（OTel 原生） | Tier 2 |
| **OpenLLMetry / Traceloop** | **工程师（OTel 用户）** | 自动埋点库，SDK 可接任意后端 | **未取到** | Apache 2.0 | Tier 2 |

**关键判读（这一条决定 KX 该不该跟）：**

1. **没有一个是给「使用 agent 的个人」的。** 全部产品语言是 trace / span / observation / eval / CI 门禁 / 企业合规 / seat 计费——卖的是「**你开发的那个 agent 上线后有没有变坏**」，不是「**我自己在跑的一堆 agent 现在到哪了**」。来源：Langfuse 官网「Used by 21 of the Fortune 50 / 100,000+ engineers build on Langfuse」· langfuse.com · 2026-09-16 抓取。

2. **跨厂商能力是「后加补丁」而非设计目标。** Langfuse 直到 **2026-05-26 才建 `Claude-Observability-Plugin` 仓库（23 stars）、2026-06-03 才建 `codex-observability-plugin`（30 stars）**，两者都靠各家自己的 hooks 读 transcript 再转成 trace。来源：`gh api repos/langfuse/Claude-Observability-Plugin`、`gh api repos/langfuse/codex-observability-plugin` · 取数日 2026-09-16。**两个仓库加起来 53 stars**——说明「用可观测平台看本地 coding agent」这个用法本身用户极少。

3. **Hermes Agent 在这些平台上「未取到」任何官方支持。** Langfuse 的 coding agents 指南只覆盖 Codex / Copilot / Cursor / Claude Code。所以「跨 Codex + Claude Code + Hermes 统一看」目前**没有任何现成产品能直接做到**。

---

## 2. 多 agent 客户端 / 管理器：hits>200 stars 全清单（红海实证）

按任务指定的 8 个搜索方向逐一扫（GitHub Search API，取数日 2026-09-16）。**同一界面管多个不同厂商 agent 的项目全部列出**：

| 项目 | Stars | 建仓 / 最后 push | 一屏管哪些 agent | 许可 |
|---|---|---|---|---|
| siteboon/claudecodeui（CloudCLI） | 13709 | 2025-06-25 / 2026-09-16 | Claude Code、OpenCode、Cursor CLI、Codex（**手机 / Web 远程**） | AGPL-3.0 |
| abhi1693/openclaw-mission-control | 4108 | / 2026-08-06 | OpenClaw 生态多 agent 编排台 | 未取到 |
| matt1398/claude-devtools | 3931 | 2026-02-07 / **2026-05-13** | 仅 Claude Code（看 session log / 工具调用 / token） | MIT |
| openclaw/acpx | 3259 | 2026-02-17 / 2026-09-16 | **任意 ACP agent**（无头协议客户端） | MIT |
| CoderLuii/HolyClaude | 2566 | 2026-03-22 / 2026-09-15 | Claude Code + 8 个 AI CLI | MIT |
| teneskirca/nodeterm | 1857（搜索索引） | —— / —— | 多 agent 无限画布终端 | **仓库 404，已不可访问** |
| kbwo/ccmanager | 1243 | 2025-06-07 / 2026-09-13 | **Claude Code、Gemini CLI、Codex CLI、Cursor Agent、Copilot CLI、Cline、OpenCode、Kimi CLI** | MIT |
| carlosazaustre/tenacitOS | 1249 | 2026-02-21 / **2026-02-21** | OpenClaw mission control | 未取到 |
| agentrq/agentrq | 1122 | 2026-03-24 / 2026-09-16 | 任意 ACP harness，**手机 / Web / 桌面** | Apache-2.0 |
| hoangsonww/Claude-Code-Agent-Monitor | 1006 | 2026-03-05 / 2026-09-13 | **Claude Code + Codex**（实时看板 + Kanban + 原生 App） | MIT |
| asheshgoplani/agent-deck | 906 | 2025-12-03 / 2026-09-15 | Claude、Gemini、OpenCode、Codex + **手机 conductor** | MIT |
| awizemann/scarf | 858 | 2026-03-31 / 2026-09-14 | **Hermes Agent 原生 App**（chat / dashboard / sessions / memory / cron / MCP） | MIT |
| 23blocks-OS/ai-maestro | 784 | 2025-10-10 / 2026-09-15 | Claude、Codex… + 记忆检索 / agent 间通信 | 未取到 |
| loocor/codmate | 669 | 2025-10-17 / **2026-03-31** | **Codex、Claude Code、Gemini CLI**（macOS 原生） | Apache-2.0 |
| ObservedObserver/async-code | 536 | 2025-06-06 / **2025-11-18** | Claude Code / Codex 并行 | Apache-2.0 |
| kzahel/yepanywhere | 525 | 2025-12-28 / 2026-09-16 | Claude + Codex 自托管 Web UI | MIT |
| zhikunqingtao/zhikuncode | 494 | 2026-04-06 / 2026-09-16 | Codex / Claude Code / Cursor 增强版 | MIT |
| formulahendry/acp-ui | 477 | 2026-01-31 / **2026-05-25** | 任意 ACP agent（桌面 / 移动 / Web） | MIT |
| cwinvestments/memstack | 422 | 2026-02-19 / 2026-09-07 | Claude Code + 记忆 + localhost 看板 | 未取到 |
| sharbelxyz/hermes-agent-mission-control | 400 | 2026-04-23 / 2026-07-26 | **Hermes Agent mission control** | 未取到 |
| agentclientprotocol/registry | 388 | 2025-12-17 / 2026-09-16 | **ACP 官方 agent 注册表（41 个 agent）** | Apache-2.0 |
| mcpware/cross-code-organizer | 379 | 2026-03-18 / 2026-09-13 | **Claude Code + Codex CLI 跨 harness 配置台（skills / memories / agents）** | 未取到 |
| amirlehmam/wmux | 379 | 2026-03-25 / 2026-09-15 | Windows 终端多路复用（AI agents） | MIT |
| OpenSource03/harnss | 374 | 2026-02-19 / 2026-08-10 | **Claude Code + Codex + 任意 ACP**（桌面，含 diff 卡 / git / MCP 面板） | MIT |
| JPeetz/Hermes-Studio | 353 | 2026-04-10 / 2026-07-03 | **Hermes Agent**（chat / memory / skills / 多 agent 编排） | 未取到 |
| puritysb/AgentDeck | 238 | 2026-02-20 / 2026-09-15 | 多 agent 物理控制器（Stream Deck / ESP32 / TUI） | MIT |
| clawdeckio/clawdeck | 451 | 2026-01-30 / **2026-04-26** | OpenClaw mission control | 未取到 |
| dreamwing/clawbridge | 232 | 2026-02-15 / **2026-03-18** | OpenClaw **手机**看板 | 未取到 |
| peintune/runjam | 227 | 2026-07-18 / 2026-09-04 | Claude Code、Codex CLI、Gemini CLI 桌面端 | MIT |
| grep 到但 <200 的同类 | — | — | Sma1lboy/rove 136、no1msd/seance 133、clawfleet/ClawFleet 174、Dicklesworthstone/vibe_cockpit 26 | MIT 等 |

**搜索方向覆盖度核对：**

| 方向 | 结果 |
|---|---|
| `claude code ui` | 49 个 hits>200，代表 = siteboon/claudecodeui 13709 |
| `codex ui` | 26 个，代表 = jakemor/kanna 684（代号 "A beautiful web-based UI for Claude Code & Codex"） |
| `agent manager` | 42 个，代表 = gastownhall/gastown 18081（multi-agent workspace manager） |
| `multi agent dashboard` | 11 个，代表 = abhi1693/openclaw-mission-control 4108 |
| `agent session viewer` | **1 个**，BlackBeltTechnology/pi-agent-dashboard 289 |
| `unified ai cli` | 9 个，代表 = peintune/runjam 227（"One desktop for all your AI coding Agent"） |
| `terminal agent multiplexer` | 4 个，wmux 379 / rove 136 / seance 133 / tlbx 110 |
| `ai coding agent cockpit` | **0 个** |

**方向性判断：**「一屏管多厂商 agent」这件事**已被反复实现约 20 次**，但清一色是 **开发者工具形态**（TUI / Electron 桌面 / Web UI / Stream Deck），卖点是**并行 + 状态 + 切换 + 成本**，没有一个是「个人 AI 生活 / 工作助手的总台」。

**两个可直接对标的商业产品（闭源，非开源阵营）：**

| 产品 | 定位 | 能力 | 定价 | 与 KX 定位的差距 | Tier |
|---|---|---|---|---|---|
| **AgentsRoom**（agentsroom.dev） | 「AI coding agents 的可视化驾驶舱」 | 桌面 App（macOS / Linux / Windows，v1.141.0）+ **iOS / Android 伴侣 App（端到端加密 relay）**；**14 个 provider**：Claude Code、Codex CLI、GitHub Copilot CLI、Antigravity CLI、OpenCode、Aider、Grok Build、Mistral Vibe、Kimi Code、Amp、oh-my-pi、Freebuff、Devin、Cursor；每个 agent 一张卡（角色 / 状态 / 实时输出）；**Remote Fleet 跨机器** | 免费 3 项目 / **Pro €6.99 每月** | **缺「记忆」层**（无本地可浏览记忆库）；**缺非编码 agent**；**缺产物归档 + 评分**；无本地文件 / 双链逻辑 | Tier 1（官方站） |
| **MyAgens**（myagens.com） | 「你的个人 AI 总部」 | 自托管 agent 舰队；6 后端（Claude Code / Antigravity / Codex / Cursor CLI / Ollama / Grok）；**记忆 + skills + 任务板跟着 agent 走、不跟模型走**；Telegram / Slack 遥控；心跳监控；Kanban 委派 | 未取到 | **记忆是「给 agent 用」不是「给人浏览」**；无本地库 / 双链；官网营销页，实现深度未验证 | **Tier 3（官网自述 + `gh api repos/gyorgysh/myagens` = 0 stars，未取到公开代码，待验证）** |

> AgentsRoom 的自我描述值得逐字看：「**AgentsRoom is the cockpit. The AI CLIs are the engines.**」——来源：agentsroom.dev/guides/getting-started · 2026-09-16 抓取。这与 KX 的「本地终端驾驶仓 + 手机只做展示 / 遥控」**几乎逐字重合**。这是本报告最重要的一个对标发现。

---

## 3. 各家 agent 自己的可观测面（聚合的原材料盘点）

**这一节回答「技术上到底能不能聚合」。结论：能，但每家都要单独逆向，且会随版本失效。**

| Agent | 会话 / 任务日志落盘位置 | 格式 | 有无导出命令 | 有无开放 API / MCP / SDK | 风险点 |
|---|---|---|---|---|---|
| **Claude Code** | `~/.claude/projects/<编码后的 cwd>/<session-uuid>.jsonl`；并列 `~/.claude/history.jsonl`（跨项目全部 prompt）、`~/.claude/sessions/*.json`（**在跑进程 ↔ session 注册表**）、`~/.claude/file-history/`（改前快照）、`~/.claude/projects/<项目>/memory/`（auto memory，**纯 Markdown**）。Windows = `%USERPROFILE%\.claude\projects\` | **JSONL 明文**（官方文档化） | ✅ `/export <file>`、`claude --resume`、`claude agents --json` | ✅ hooks 会给 `transcript_path`；`claude -p --output-format json` 返回 session id；有 Agent SDK | **默认 30 天自动清理**（`cleanupPeriodDays`）；transcript **未加密** |
| **Codex CLI** | `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`（**按日期，非按项目**）；Windows `%USERPROFILE%\.codex\sessions\`；另有 SQLite 索引 `~/.codex/sqlite/state_5.sqlite`（表 `threads`，含 provider / cwd / title / rollout_path）、`session_index.jsonl`、`memories_1.sqlite`、`goals_1.sqlite` | **JSONL，但官方未文档化格式** | ✅ 第三方 `codex-sessions export`；官方有 `[history]` 配置（只管 `history.jsonl`） | ✅ **插件 hook 系统**（Langfuse 用 Stop hook）；`CODEX_HOME` 环境变量可重定向 | transcript **无保留期设置**；limited 模式下部分事件**根本不落盘** |
| **Hermes Agent** | `~/.hermes/state.db`（**SQLite WAL**，表 `sessions` / `messages` / `session_model_usage` / FTS5 `messages_fts` + trigram）。Windows 本机实测 = `C:\Users\Admin\AppData\Local\hermes\state.db`，**实测 1,852,817,408 字节 ≈ 1.73 GB**（2026-09-16 23:40） | **SQLite（官方文档化 schema）** | ✅ `hermes sessions export --format jsonl\|md --redact`、`hermes sessions list` | ✅ MCP（客户端 + 可注册）、`api-server` 会话源、`acp` 编辑器集成源、HF Agent Trace Viewer 支持 | 单文件已 1.73 GB，需要 `optimize` / `prune`；**schema 版本 23，仍在演进** |
| **Kimi CLI**（Kimi Code） | 新版 `~/.kimi-code/sessions/<workDirKey>/<sessionId>/agents/main/wire.jsonl` + `state.json` + 顶层 `session_index.jsonl`；旧版 `~/.kimi/sessions/<work-dir-md5>/<session-id>/{context.jsonl,wire.jsonl,state.json}`；`KIMI_CODE_HOME` / `KIMI_SHARE_DIR` 可重定向 | **JSONL（官方文档化）** | ✅ **`kimi export <session_id>` → ZIP**（含全部会话文件 + 诊断日志） | 未取到独立 API；有 MCP 配置 `~/.kimi-code/mcp.json` | 新旧两套路径并存，聚合方要兼容两种 |
| **Cursor** | 三套并存：① `%APPDATA%\Cursor\User\globalStorage\state.vscdb`（SQLite KV：`composerData:*`、`bubbleId:*`、`checkpointId:*`、`messageRequestContext:*`、`composer.content.*`）；② `~/.cursor/chats/<id>/<uuid>/store.db`（SQLite：meta + blobs）；③ `~/.cursor/projects/<workspace>/agent-transcripts/**/*.jsonl` | **私有 SQLite KV，键名靠逆向** | ✅ **单会话** Export Session → `.md` | ❌ **未取到**官方 API / MCP | **无官方文档**；`state.vscdb` 实测 **1.24 GB**；session UUID 在各存储间**不通用** |
| **Aider** | `<repo>/.aider.chat.history.md`（**每个仓库一个 Markdown 累积文件**，以 `# aider chat started at <ts>` 分段）；`.aider.input.history`；`.aider.llm.history` | **Markdown（派生格式，保真度低于 JSONL）** | ✅ 文件本身即导出物 | ❌ 未取到 | 文件散落在各仓库根目录，需要**遍历磁盘**才能聚合 |

**横向对比（第三方实测，Tier 2）：** 一台装了 6 个 AI coding CLI 的机器上——**只有 2 个文档化了自己的日志路径，只有 1 个完整文档化了会话存储格式**。来源：Where Six AI Coding CLIs Store Your Session Logs · allaboutcoding.ghinda.com · 抓取于 2026-09-16。

### 3.1 有没有出现「agent 会话格式的统一标准」（MCP 之于工具那样的）？

**有 6 个正在打架的候选，全部 pre-1.0，全部只覆盖部分 agent。没有赢家。**

| 标准 / 协议 | 性质 | 覆盖 | 状态 | 来源 |
|---|---|---|---|---|
| **ACP（Agent Client Protocol）** | **活协议**（客户端 ↔ agent 的实时接口，最像「agent 界的 MCP」） | **41 个 agent**（含 Claude Agent 0.78.0、Codex 1.12.0、Cursor 2026.09.10、Kimi CLI 1.50.0、Gemini CLI 0.59.0、OpenCode、Copilot、Goose…）**Hermes 未列入注册表** | 有官方 registry + CDN 索引，hourly 自动更新 | `cdn.agentclientprotocol.com/registry/v1/latest/registry.json`· 实测 2026-09-16；`agentclientprotocol/registry` 388 stars |
| **AgentLog** | **文档格式**（会话交换交换格式，0.2.0 draft） | Claude Code ✅ 转换器已有；Codex / Cursor / Aider **planned** | Draft，Apache-2.0 | braintied/agentlog |
| **unfirehose/1.0** | 日志 schema（跨 harness） | Claude Code = 参考实现；**`uncloseai-cli`（Local Hermes）Supported、`Hermes Agent` Documented**；Codex / Aider / Cursor / OpenCode 未完成 | 未取到版本状态 | `@unturf/unfirehose-schema` |
| **Agent Session Protocol（ASP）** | 可移植 JSONL + `capi` CLI | **Claude Code + Codex 今天可用**，可跨 agent resume | 早期 | kevin-dp/agent-session-protocol |
| **agent-canonical** | canonical schema + 每 CLI dialects | **10 个**（claude-code / codex / opencode / cursor / gemini / qwen / kilo / goose / cline / copilot） | 早期 | baranovxyz/agent-canonical |
| **ATIF** | 轨迹交换格式（面向 SFT / RL） | 学术 / benchmark 导向，非本地观测 | RFC v1.7 | harbor-tau-wt RFC 0001 |

**判读：** 这个位置**确实有人在抢标准**（说明需求真实存在），但**抢了 2 年还没赢**——这正是聚合层成本居高不下的根因：**上游格式随时变，你的适配层随时坏**。

---

## 4. Obsidian 式本地知识库 × agent 记忆：被占得最满，但方向反了

| 项目 | Stars | 做了什么 | 方向 |
|---|---|---|---|
| YishenTu/claudian | 15335 | Obsidian 插件，把 Claude Code / Codex 嵌进 vault | 把 agent 放进库 |
| AgriciDaniel/claude-obsidian | 14997 | 自组织「第二大脑」，drop 任意源 → Claude 读 / 链 / 归档成纯 Markdown 图谱 | 把库喂给 agent |
| breferrari/obsidian-mind | 4641 | 自组织 Obsidian vault，给 Claude Code / Codex / Gemini CLI **持久记忆** | **给 agent 喂记忆** |
| eugeniughelbur/obsidian-second-brain | 4474 | Claude Code + 6 个 CLI 的持久记忆，纯 Markdown 存 Obsidian vault | **给 agent 喂记忆** |
| RAIT-09/obsidian-agent-client | 2410 | **通过 ACP 把 Claude Code / Codex / Gemini CLI 拉进 Obsidian** | 把 agent 放进库 |
| swarmclawai/swarmvault | 691 | 本地优先 LLM Wiki：知识图谱 + RAG + **agent 记忆库** | 混合 |
| itechmeat/open-second-brain | 409 | **Hermes Agent 的本地记忆**，住在 Obsidian vault，夜间「做梦」把重复纠正转成已确认偏好 | **给 Hermes 喂记忆** |
| willynikes2/knowledge-base-server | 178 | SQLite FTS5 + MCP + Obsidian 同步的持久记忆 | 给 agent 喂记忆 |
| loryoncloud/Memory-Like-A-Tree | 124 | 置信度生命周期 / 自动衰减 / **跨 agent 搜索** / Obsidian 同步 | 混合 |
| AndrewKochulab/jarvis-dashboard | 99 | **Obsidian DataviewJS 看板：实时监控 Claude Code 会话 + AI agent 舰队 + 30 天分析** | **人看 agent（唯一一个）** |

**判读（这条是 KX 的机会所在）：**
- 这个赛道的 **9/10 个产品方向是「把知识库当 agent 的长期记忆」**——即**agent 是读者，人是维护者**。
- 只有 1 个（jarvis-dashboard，99 stars）方向是「人透过 Obsidian 看 agent」——**而且它只是 DataviewJS 脚本，不是产品**。
- **「把多个不同厂商 agent 的记忆统一归集成一个可浏览、可携、双链的本地库（人是读者）」——hits>99 范围里没有人做成。**

---

## 5. 相似定位但已死 / 已转的产品（死因表）

「多 agent 观测 / 管理台」这个方向**留下了大量尸体**，死因高度重复。

| 产品 | 结局 | 日期 | **死因** |
|---|---|---|---|
| **Roo Code** | 归档仓库，退款，最后版本 2026-05-15 | 2026-05-15 | **赛道被自己人商品化**。原话：「tons of new harnesses arrived. Models improved, interfaces converged, **first-party tools became discount token ATMs**, and forks redistributed our work as fast as we shipped it」，以及「**Not because Roo Code failed, but because the world it served would cease to exist**」。3M 安装量照样关。 |
| **Gemini CLI + Code Assist（消费级）** | 2026-06-18 关停 | 2026-06-18 | **第一方合并**：Google 把资源并进 Antigravity CLI。原话：「we're unifying our efforts into Google Antigravity… a single product built for today's multi-agent reality」。 |
| **Codegen** | 独立服务 2026-01-09 停 | 2026-01-09 | **被收购吸收**（ClickUp），变成大平台的一个模块。 |
| **Dolphin** | 停新项目 2026-02-23 | 2026-02-23 | **底层范式变了**：原话「Our coding agent approach is obsolete with the rise of text-controlled remote computers (OpenClaw)」。 |
| **Tusk** | 2026-06-10 关停 | 2026-06-10 | **被大厂同类挤掉**，官方直接推荐用户迁去 Cognition Devin。 |
| **Brokk/Java** | 2026-07-01 停服务 | 2026-07-01 | **转向新栈**（重写成 Rust 工具）。 |
| **Helicone** | 2026-03 起维护模式 | 2026-03 | **被收购后冻结**（Mintlify 收购）。 |
| **Galileo** | 被 Cisco 收购 | 2026 | **被收购**（Tier 3，待验证）。 |
| **teneskirca/nodeterm** | 仓库 404 不可访问 | 2026-09-16 实测 | **未取到**（搜索索引仍显示 1857 stars，但 `gh api repos/teneskirca/nodeterm` 返回 404）。 |
| **OpenSource03/harnss** | 已被作者标注「等待大规模重写」 | 2026-08-10 最后 push | **单作者架构撑不住**（README 原话：pending a large rewrite to improve usability / performance into a more production ready app）。 |

**另有「僵尸率」实证**——按最后 push 日期看，这个方向大量项目在 2～4 个月内停更：

| 项目 | 最后 push | 停更时长（至 2026-09-16） |
|---|---|---|
| ObservedObserver/async-code | 2025-11-18 | ≈ 10 个月 |
| carlosazaustre/tenacitOS | 2026-02-21 | ≈ 7 个月（建仓当天即停） |
| dreamwing/clawbridge | 2026-03-18 | ≈ 6 个月 |
| loocor/codmate | 2026-03-31 | ≈ 5.5 个月 |
| clawdeckio/clawdeck | 2026-04-26 | ≈ 5 个月 |
| matt1398/claude-devtools | 2026-05-13 | ≈ 4 个月（3931 stars 照样停） |
| formulahendry/acp-ui | 2026-05-25 | ≈ 4 个月 |

> 对比仍在活跃的（claudecodeui / ccmanager / agent-deck / agentrq / AgentDeck 均 push 于 2026-09-13～16），可看出一个分野：**活下来的都是「只管 coding agents、不碰记忆、不碰个人生活」的窄工具**；**停更的多是「想当总台」的宽工具**。这是本节最重要的模式。

---

## 6. 结论（KX 决策用）

### ① 这个定位是真空、部分被占、还是已被占？

**部分被占，且正被两面挤压。不是真空。**

- **「统一看任务进度」= 已被占，且是红海。** 约 **20 个 hits>200 stars** 开源项目 + **AgentsRoom（免费 / €6.99 月）** + **MyAgens** + **Claude Code 官方 `claude agents` Agent View（v2.1.139，2026-05-11，免费内建）**。
- **「统一看记忆」= 真空。** 全库扫描里没有一个产品是「把多厂商 agent 的记忆归成一个**给人浏览**的本地双链库」。
- **「面向使用 agent 的个人」= 近乎真空。** 所有可观测性平台（§1）无一例外卖工程团队。

### ② 被占的话，占位者最接近的是谁，差在哪？

| 排名 | 占位者 | 重叠度 | **差在哪（这才是 KX 的缝）** |
|---|---|---|---|
| **1** | **AgentsRoom** | 最高：本地桌面驾驶舱 + 多厂商（14 个）+ 手机伴侣（E2E 加密）+ 免费 / €6.99 | **只有「运行 + 状态」，没有「记忆层」**；**只认 coding CLI，不认 Hermes 这类个人助理 agent**（14 个 provider 里没有 Hermes）；**没有「产物归档 + 检索 + 评分」**；**没有本地文件 / 双链逻辑** |
| **2** | **agent-deck**（906★） | TUI mission control + 成本 + 手机 conductor | 纯终端 TUI；无记忆浏览；无产物层 |
| **3** | **ccmanager**（1243★） | 8 个厂商 agent 一屏管 | 定位是 **git worktree 会话管理**，无「产物 / 记忆」概念 |
| **4** | **Claude Code Agent View** | **最危险的一个**：第一方免费给了「一行一个 session、按状态分组、peek + attach」 | **只覆盖自家**。但它证明了一件事：**单厂商的「统一看进度」会被厂商免费吃掉**——任何产品的单厂商价值终将归零 |
| **5** | **23blocks-OS/ai-maestro**（784★）+ **cross-code-organizer**（379★） | 跨 harness 的 skills / memories 配置台 | 管的是**配置**，不是**运行中的记忆内容** |
| **6** | **obsidian-mind**（4641★）/ **obsidian-second-brain**（4474★） | 把记忆做成 Markdown 库 | **方向反了**：是「库给 agent 读」，不是「人看 agent 的记忆」 |
| **7** | **scarf**（858★）/ **Hermes-Studio**（353★）/ **hermes-agent-mission-control**（400★） | Hermes 自己的 dashboard + memory 面板 | 单厂商（Hermes），且已是社区项目，**KX 做的话会直接撞上** |

**KX 能站住的缝只有一条，且必须是三条同时成立：** **跨厂商 × 含记忆（人可浏览）× 面向个人使用者**。缺任意一条就被上表某个占位者吃掉。

### ③ 如果基本是空的，为什么一直没人做？（最重要）

**不是「没需求」，也不是「技术难到做不了」，是三股结构性力量把这块地压住了。**

| # | 结构性原因 | 硬证据 | 对 KX 的含义 |
|---|---|---|---|
| **1** | **厂商故意不开放（最关键）**。各家只用 hook 让第三方「自己去读我的 transcript」，**没有任何一家提供跨厂商的会话读取 API** | Codex rollout 格式**官方未文档化**；Cursor 存在私有 SQLite KV，键名靠逆向；Claude Code 30 天默认自删且明文不加密；Aider 是散落各仓库的 Markdown。第三方实测：**6 个 CLI 里只有 2 个文档化了路径、只有 1 个文档化了格式** | 聚合层必须**逐版本逆向 6 套私有格式**。这不是一次性工程，是**永久维护税**——也是所有宽工具停更的直接原因（§5 僵尸率） |
| **2** | **标准在打架，且都没赢**。ACP / AgentLog / unfirehose / ASP / agent-canonical / ATIF **6 个候选全部 pre-1.0**，全部只覆盖部分 agent；**Hermes 甚至不在 ACP 官方 registry 的 41 个 agent 里** | §3.1 全表 | **别押注「等标准统一」**。要自己写适配层，并接受它每季度坏一次 |
| **3** | **买单的人不在这个房间**。§1 的 8 个平台全部按 **seat / 用量 / 企业合规** 收费，客户是**工程团队**；个人使用者没有预算与采购流程 | Langfuse 官方口径是「Fortune 50 的 21 家 / 100,000+ engineers」；Braintrust Pro $249 月；LangSmith Plus $39 座/月 | 个人向产物**只能免费开源或极低价**。**AgentsRoom 的 €6.99 月就是这条赛道的定价天花板**，KX 若想靠订阅收费要正视这个锚 |
| **4** | **本地的反商业性**：会话里有密钥、客户数据、私有代码 → 用户不愿上传 → 做不成中心化 SaaS → 没有数据飞轮 → 没有 VC 推力 → 只能靠个人 / 小团队兴趣驱动 | Cursor `state.vscdb` 实测 1.24 GB、本机 Hermes `state.db` 实测 1.73 GB——都是**重资产本地数据**；社区共识是「不要复制粘贴这些库」 | 意味着**开源 + 自用放大器**路线比商业 SaaS 路线更契合这个位置（与 BRIEF §1「KX 自己的 AI 小灵通放大器」一致） |
| **5** | **第一方随时下场免费吃掉单厂商价值** | Claude Code Agent View（2026-05-11）免费内建；Google 把 Gemini CLI 并进 Antigravity（2026-06-18）；Roo Code 死因原话「first-party tools became discount token ATMs」 | **绝不能把「看某一个 agent」当卖点**。唯一护城河是**跨厂商 + 记忆层**——这两块恰是厂商最没动力做（跨厂商=帮对手；记忆可视化=给用户「迁移走」的能力） |

**一句话回答「为什么一直没人做」：** **不是没人做，是有人反复做「进度层」然后死掉——因为进度层价值被第一方免费蚕食、且维护成本是永久的；而「记忆层」没人做，是因为它对厂商是负资产（用户看清记忆 = 更容易换 agent），对工程师是无用（他们要看 trace 不看记忆），对个人是没预算。三重错位，才留下这个缝。**

### ④ 对 KX 的直接判断

| 判断 | 内容 |
|---|---|
| **不建议** | 把「多 agent 统一观测台」作为**对外卖点**单独成立——进度层红海、定价锚在 €6.99 月、且随时被第一方免费吃掉 |
| **建议** | 把「统一看见」当作**内部能力**（自用放大器的必要条件），对外差异化压在 **① 10 分制多源评分与推荐 ② 热门 CLI / MCP / skill 目录多源整合 ③ 记忆的本地可浏览双链库**——这三件事在 hits>99 范围内**均未被做成产品** |
| **必须接受** | 聚合层的**永久维护税**（逐版本逆向 6 套格式 + 6 个标准候选并存）。这是本项目最大的隐性成本项，建议先做 **Claude Code + Codex + Hermes** 三个（前两个有 hook / JSONL，Hermes 有官方 `state.db` schema + `hermes sessions export`），**不要一开始铺 14 个 provider** |
| **最小验证** | 先只做「**Hermes `state.db` + Claude Code `~/.claude/projects/*.jsonl` 的本地统一视图**」跑一周自用——成本最低、且 Hermes 侧有官方 schema 与导出命令（风险最低的一路），验证「记忆可视化」是否真的对 KX 有价值 |

---

## 附：本报告取数方法与缺口

| 项 | 状态 |
|---|---|
| GitHub 量化数据 | 全部经 `gh api`（已登录，5000 次/小时），取数日 **2026-09-16**；star 数 + created_at + pushed_at 均未估算 |
| 未取到 / 待验证项 | MyAgens 实现深度（GitHub 0 stars，仅官网自述，**Tier 3**）；Mission-Control（builderz-labs，32 面板 / 101 REST 端点，仅见于第三方介绍文 x-cmd.com，**未找到官方仓库，Tier 3 待验证**）；Helicone 被 Mintlify 收购、Galileo 被 Cisco 收购（**Tier 3 待验证**）；Langfuse / LangSmith / AgentOps / Braintrust / Weave / Phoenix / OpenLLMetry **对** Hermes Agent 的支持（全部**未取到**，即无官方支持） |
| 搜不到 | `multi agent dashboard` 类别里针对**非编码**个人助理 agent 的统一观测台——**0 个 hits>200 的项目**（这本身是「非编码 agent 聚合」仍是空白的正面证据） |
