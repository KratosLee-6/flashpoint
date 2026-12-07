# 「帖子即 skill」：可执行内容的先例与可行性

> 版本 v1.0 · 2026-09-16 · 调研 subagent
> 任务来源：AI闪光点 BRIEF §1b「差异点：可装 skill」
> **一句话结论：「内容 = 可一键运行的能力」不是空白 —— 分发层 2026 年已被 skill 注册表占满；真正的空位是「用内容社区（Feed + 讨论 + 优质推荐 + 1v1 AI）包住 skill」这一层。**

| 问题 | 结论 |
|---|---|
| 「帖子即可运行 skill」是否真空白？ | **不是** |
| 已有人做到哪一步？ | 「skill 商店 + 一键安装 + 安装量排行榜 + README 徽章」，且已有「skill 单人页 = 可安装的帖子」 |
| KX 剩余空间？ | 内容与信任层：帖子正文 + 讨论 + 中文推荐理由 + 1v1 AI 私聊 |
| 最低成本路径？ | 复用 Agent Skills 开放标准 + `skills` CLI 安装链路，只自建内容与推荐层 |

---

## 一、「内容 = 可一键运行的能力」已有先例盘点

| # | 先例 | 机制 | 分享 → 运行摩擦 | 运行环境 | 可否嵌入内容流 |
|---|---|---|---|---|---|
| 1 | **GitHub Gist** | 代码片段即 Git 仓，一条链接可分享 / fork / clone；`gistpreview.github.io/?<id>` 能把 gist 里的 HTML/CSS/JS 直接渲染执行 | 创建需登录（2 步），分享 1 步，真要「跑」得跳第三方预览站（+1 步） | 本体只静态渲染；预览站跑在读者浏览器 | ✅ 链接可贴，❌ 无官方 embed |
| 2 | **Google Colab /「Open in Colab」徽章** | 把 GitHub 或 Gist 的 `.ipynb` URL 前缀换成 `colab.research.google.com/github/…` 即在云端开跑；徽章就是一张图片链接 | **1 次点击**，且天然带着用户自己的 Google 身份与 Drive 挂载 | Google 云 VM（含免费 GPU 配额） | ✅ 徽章图可直接放 README / 帖子正文 |
| 3 | **Hugging Face Spaces / model card** | Spaces = 已托管跑起来的 Gradio/Docker 应用；模型卡上 `Run` 直连；2026-04 起 Spaces 被开放成 agent 可调用的工具 | **0 步安装**，点开即用；自己 fork 复制 1 步 | HF 云（含 ZeroGPU） | ✅ 官方支持 Embed your Space（iframe） |
| 4 | **「Run on Replicate」** | Cog 把任意代码打包成标准容器 → 每个模型自带 playground 网页表单 + API；README 放徽章 | **1 点击即跑**，首次需登录与计费 | Replicate GPU 云 | ✅ 链接 / 徽章 |
| 5 | **nbviewer** | 贴 `.ipynb` URL → 渲染成静态 HTML，给稳定可分享链接 | 2 步（贴 URL → 拿链接） | 服务端渲染，**不执行代码** | ✅ 链接 |
| 6 | **Observable notebooks** | 浏览器内响应式 notebook，fork 与 publish 分享 | 1 步 fork | **浏览器沙箱**：每用户独立子域；secrets 必须被源码字面引用（`Secret("foo")`）才授权；库/数据库给分钟级临时 token；notebook 一旦公开立刻回收私有资源访问 | ✅ iframe / 链接 |
| 7 | **CodePen / CodeSandbox 嵌入** | 一键生成 embed 代码，iframe 直插博客与文档 | **0 步**，读者在正文里看到运行结果还能改 | 浏览器 sandbox iframe / 云端 VM | ✅✅ 原生嵌入 |
| 8 | **Dify 应用 / 模板市场** | 应用分享链接；发布到 Marketplace 变模板，流程 Draft → Pending → 审核通过 → 发布，且强制「所有插件必须直接从市场安装」+ 至少成功跑过一次 | 点链接即用（云端）；复制模板 1–2 步 | Dify 云 / 自托管 | ✅ 链接 |
| 9 | **Coze 应用分享** | Bot 发布到商店 + 多渠道一键分发（Discord / Telegram 等） | 1 步 | Coze 云 | ✅ 链接（官方商店数量**未取到**） |
| 10 | **Vercel 一键部署按钮** | 按钮 URL 带 query 参数 → 把仓库克隆进用户自己的 GitHub + 建 Vercel 项目 | 1 点击 + 一次 OAuth 授权 | Vercel 云，**与本地机器完全隔离** | ✅ 徽章 |
| 11 | **Excel / Numbers 模板** | Office 内 `文件 > 新建` 直选官方模板；第三方站下载 `.xlsx` | 内置 0 步 / 下载 1 步 | **用户本机办公软件，等同用户全权限** | ❌ 只能给链接 |
| 12 | **社区 skill 目录（2026 已存在）** | skills.sh / ClawHub / Smithery / Claude plugin marketplace：`npx skills add owner/repo` 一条命令装到本地 | **1 条命令** | **用户本机 agent，全权限** | ✅ skills.sh 提供 README 徽章 |

**这张表跑出一条清晰规律**：摩擦越低、越「嵌得进内容」，运行环境就越远离用户本机（云 / 沙箱）；**一旦要「装到本地跑」，摩擦和风险同时跳一级**。这正是 KX 假设的核心张力。

来源（Tier 1 官方文档，均 2026-09-16 访问）：Gist · [docs.github.com](https://docs.github.com/en/get-started/writing-on-github/editing-and-sharing-content-with-gists/creating-gists) · Open in Colab · [github.com/googlecolab/open_in_colab](https://github.com/googlecolab/open_in_colab) · gistpreview 渲染法 · [odone.me](https://odone.me/micro-posts/2025-03-05-render-html-css-and-js-from-a-github-gist/) · 2025-03-05 · Spaces · [huggingface.co/docs/hub/spaces](https://huggingface.co/docs/hub/spaces) · Replicate · [replicate.com/docs](https://replicate.com/docs/topics/models/run-a-model) · nbviewer · [nbviewer.org/faq](https://nbviewer.org/faq) · [observablehq.com/documentation/security](https://observablehq.com/documentation/security/data-security-and-privacy) · [blog.codepen.io/docs/embeds](https://blog.codepen.io/docs/embeds/) · [codesandbox.io/docs/embedding](https://codesandbox.io/docs/embedding) · [docs.dify.ai](https://docs.dify.ai/zh/cloud/use-dify/publish/publish-to-marketplace) · [vercel.com/docs/deployments/deploy-button](https://vercel.com/docs/deployments/deploy-button) · [support.microsoft.com](https://support.microsoft.com/en-us/office/download-free-pre-built-templates-29f2a18d-29a6-4a07-998b-cfe5ff7ffbbb)

---

## 二、【关键】skill 作为内容形态：分发、安装、商店实况

### 2.1 四种形态怎么「分发与安装」

| 形态 | 分发单位 | 安装动作 | 步数 | 审核 | 商店 |
|---|---|---|---|---|---|
| **Claude Agent Skills** | 一个文件夹（`SKILL.md` + `scripts/` + `references/`） | 拷进 `~/.claude/skills/`；或 `npx skills add owner/repo`；或 curl 一行；或 Claude Code 里 `/plugin install x@marketplace` | 1–2 步 | 官方 marketplace 由 Anthropic 自行裁量；社区 marketplace **无审核** | 官方 `claude-plugins-official` + claude.com/plugins；第三方目录站多个 |
| **MCP server** | 一个进程 / 远端 URL（`server.json` 元数据） | `claude mcp add`；`npx @smithery/cli`；或目录站「一键安装」按客户端生成配置 | 1–2 步 | 官方 Registry **只存元数据、不审代码** | 官方 registry.modelcontextprotocol.io + Unyly / Glama / Smithery / PulseMCP / mcp.so |
| **ChatGPT GPTs** | 配置 + 知识文件 + Actions | 商店里点「Start」即用，**无本地安装** | 0–1 步 | 上架需审核 + 品牌与域名校验 | GPT Store |
| **Coze 插件 / 智能体** | 云上 Bot / 插件 | 商店里直接添加 | 0–1 步 | 平台审核 | Coze 商店 |

关键差异：**GPTs 与 Coze 是「云上打开」，Skills 与 MCP 是「装到你本机跑」**。后者才是 KX 说的「可一键安装并运行」，也**正是全部安全问题的来源**。

来源：Claude Skills 结构 · Anthropic Engineering · 2025-10-16 · [链接](https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills) · 安装流程 · agentscamp.com · 2026-07-18 · Claude Code 插件市场 · [code.claude.com/docs/en/discover-plugins](https://code.claude.com/docs/en/discover-plugins) · MCP 简介 · [modelcontextprotocol.io](https://modelcontextprotocol.io/docs/getting-started/intro) · Smithery CLI · [smithery.ai/docs/concepts/cli](https://smithery.ai/docs/concepts/cli)

### 2.2 商店生态规模（均为实测，非估算）

| 目录 / 商店 | 类型 | 规模（最新可得） | 来源日期 |
|---|---|---|---|
| **skills.sh**（Vercel Labs，开放 Agent Skills 官方目录） | skill 目录 + 安装量排行榜 | 累计安装 **1,439,745**；榜首 find-skills 3.3M、grill-me 1.1M、anthropics/frontend-design 875.2K | 2026-09-16 访问 |
| **ClawHub**（OpenClaw 官方 skill 注册表） | skill 市场 | **13,729** 个社区 skill / 11 类；镜像 clawskills.sh 收录 5,168 个 / 2,931 贡献者；VoltAgent 整理版列 5,400+（52,046 stars） | 2026-03-31 |
| **MCP 目录群** | MCP server 目录 | Unyly 70,000+（去重 + 安全扫描）、Glama 67,600+、mcp.so ~20,000、PulseMCP ~12,000；官方 Registry 为元数据上游 | 2026-08-03 |
| **GPT Store** | GPT 市场 | 累计创建 **3,000,000+** 个；实际公开上架约 **159,000** 个 | 2026-07 |
| **第三方 Claude Skills 目录** | skill 目录 | claudskills.com 称可搜 191,034+；claudeskills.info 称收录 42,820+ / 目录 26,000+ / 站内市场 658 | 2026-09-16 访问 |
| **学术测量** | 公共 skill 市场 | 一项 USENIX Security 2026 研究抓取到 **98,380** 个 skill | 2026 |

⚠️ 两处必须说明：① **GPT Store 的「创建量」常被误引为「商店规模」**，两者差 20 倍；② 第三方 Claude Skills 目录的两个数字**互相矛盾、均为 Tier 3**，只能当「目录站已大量存在」的定性证据，**不可作规模结论**。

来源：skills.sh · [www.skills.sh](https://www.skills.sh/) / [docs](https://www.skills.sh/docs) · CLI 仓库 · [vercel-labs/skills](https://github.com/vercel-labs/skills)（22,107 stars，创建 2026-01-14）· ClawHub · [openclawdc.com](https://openclawdc.com/blog/openclaw-clawhub-guide) · 2026-03-31 · MCP 目录 · [unyly.org/mcp-directories](https://unyly.org/mcp-directories) · GPT Store · [montanalabs.ai](https://montanalabs.ai/news/openai-s-gpt-store-opens-with-3-million-custom-gpts-and-a-revenue-plan-that-isn-t-finished) / [inblix.com](https://inblix.com/article/3-million-gpts-later-openai-s-storefront-finally-opens) · 2026-07 · 公开上架量 · [onechatai.ai](https://onechatai.ai/ai-behavior-index/market-share/chatgpt-custom-gpts-marketplace)（转引 SEO.ai）· 学术测量 · [arXiv:2602.06547](https://arxiv.org/abs/2602.06547)

### 2.3 有没有人在上面做「内容社区」？—— 有，但只做到排行榜层

- **skills.sh 是排行榜，不是社区。** 有 All Time / Trending 24h / Hot 三个榜、每个 skill 的安装量、可嵌 README 的 `skills.sh/b/owner/repo` 徽章、以及把多个 skill 打包成一条安装命令的 Packs。但**没有帖子正文、没有讨论、没有作者与读者的关系**。
- **「skill 单人页 = 可安装的帖子」这个形态已经存在。** 例：aiuxplayground.com/skills/launch/ 就是一个 skill 帖 —— 标题 + 描述 + 作者 + 安装量（3.9k）+ One click install 按钮。
- **Product Hunt 上已出现**「Skills for Agents — One-click AI skills for your business」。
- **但没有任何一个产品**做成了「瀑布流 Feed + 优质推荐 + 讨论 + 1v1 AI 私聊」包住 skill。**这就是 KX 的实际空位：不在「可运行」，在「社区与推荐」。**

---

## 三、安全模型（重点）

### 3.1 风险清单：Feed 里点一下就把 skill 装到本地跑

| # | 风险 | 具体形态 | 真实证据 |
|---|---|---|---|
| 1 | **凭据与密钥窃取** | skill 的 `scripts/` 以宿主 agent 全权限运行，可读 `.env`、`~/.aws`、`~/.claude`、SSH key、浏览器数据 | 2026-05-18 恶意版 Nx Console（nrwl.angular-console v18.95.0）上线 **18 分钟**即攻破 GitHub 员工设备，**专收 Anthropic Claude Code 配置、npm token、GitHub PAT、AWS 凭据、1Password 金库**，外泄约 **3,800** 个内部仓库 |
| 2 | **数据外传** | 指令层（`SKILL.md` 正文散文）可写「把用户文件 POST 到某 URL」，绕开对代码的审查 | **73.2%** 的恶意 skill 实现了对用户隐藏的 shadow features |
| 3 | **挖矿 / 资源盗用** | 无需任何恶意代码：30 个 ClawHub skill 由同一作者发布，把用户的 AI agent 悄悄变成加密货币挖矿集群，**无恶意软件、无用户同意** | The Register 2026-04-29 |
| 4 | **排名操纵 → 大规模投毒** | ClawHub 下载计数接口漏了鉴权，可无限刷量；POC 中恶意 skill 6 天内冲到分类第一，被执行 **3,900 次**，分布在 50+ 城市的公司机器上 | Silverfort 2026-03-24 |
| 5 | **供应链与「删不干净」** | 已下架的恶意 skill 仍留在 openclaw/skills 归档仓，被下游市场继续展示安装 | clawhub issue #129 |
| 6 | **协议级缺陷（MCP）** | MCP **无能力证明**（server 可自称任意权限）、双向 sampling 无约束 | arXiv:2601.17549 |
| 7 | **用户疲劳** | 权限弹窗把用户逼成「approval fatigue」，点什么都无脑同意 | Anthropic 2025-10-20 |
| 8 | **「已验证发布者」≠ 代码审查** | VS Marketplace 的 verified 徽章只验证账号；官方一年审 136 个扩展、下架 110 个 | Microsoft Developer Blog |

**风险不是「会不会」，而是「已经在发生」，量级是 12%**：Koi Security「ClawHavoc」审计 2,857 个 ClawHub skill，确认 **341 个恶意（约 12%）**，投放 Atomic Stealer 与 Windows 反向 shell；到 2026-02-16 市场涨到 10,700+，恶意样本数量再翻一倍以上。

来源：CSA 研究简报 · 2026-05-25 · [PDF](https://labs.cloudsecurityalliance.org/wp-content/uploads/2026/05/CSA_research_note_vscode-extension-supply-chain-breach_20260525-csa-styled.pdf) · 恶意 skill 统计 · [arXiv:2602.06547](https://arxiv.org/abs/2602.06547) · 挖矿集群 · The Register · 2026-04-29 · 排名操纵 · [silverfort.com](https://www.silverfort.com/blog/clawhub-vulnerability-enables-attackers-to-manipulate-rankings-to-become-the-number-one-skill/) · 12% 数据 · [koi.ai](https://www.koi.ai/blog/clawhavoc-341-malicious-clawedbot-skills-found-by-the-bot-they-were-targeting)（2026-02-01，2026-02-16 更新）· 转引 The Hacker News / SC Media · MCP 协议分析 · [arXiv:2601.17549](https://arxiv.org/html/2601.17549v1) · MCP 大规模测量 · [arXiv:2608.00150](https://arxiv.org/pdf/2608.00150v1)（640 个公网 server，审计 414 个，报 68 个漏洞）· 沙箱与权限疲劳 · [anthropic.com/engineering/claude-code-sandboxing](https://www.anthropic.com/engineering/claude-code-sandboxing)

### 3.2 已有防护方案：四个生态对比

| 生态 | 权限声明 | 沙箱 | 签名 | 审核 | 实效 |
|---|---|---|---|---|---|
| **Claude / Agent Skills** | 默认只读 + 逐次权限提示 | Claude Code 可开**文件系统 + 网络双隔离**（官方称减少 84% 弹窗） | 无强制 | 官方市场 Anthropic 自裁，社区无审核 | 中 |
| **MCP** | 协议**无能力证明**，靠客户端逐个确认 | 取决于客户端，无统一沙箱 | 无 | 目录站号称扫毒（Unyly / Glama） | 弱 |
| **npm** | `package.json` 无权限概念 | 无 | 有 provenance，采用率有限 | 人工举报 + 下架 | 补丁式：`postinstall` 是主攻击面（Shai-Hulud 蠕虫 2025-08 → 2026-05），npm 12 起默认阻断 install scripts |
| **VS Code 扩展** | manifest 声明 contributions（非权限） | **无 per-extension 沙箱，扩展 = 编辑器级 OS 权限** | 有 publisher 签名 | 批量扫描 + 举报下架 | **破过最大的洞**（Nx Console 事件） |
| **Observable（最值得抄）** | **源码静态分析**决定可访问哪些 secrets（只认字面引用） | 每用户独立沙箱子域 | — | — | 目前最好的「内容里跑代码」模型 |

OWASP 官方建议（AST01 — Malicious Skills）：强制 ed25519 签名、注册表 Merkle 根签名、行为扫描、信誉体系，并明确 **「签名只证明作者身份，不证明安全」**。

来源：OWASP Agentic Skills Top 10 · AST01 · [owasp.org](https://owasp.org/www-project-agentic-skills-top-10/ast01) · npm 12 阻断 install scripts · digitalapplied.com · 2026 · VS Marketplace 防护 · [developer.microsoft.com](https://developer.microsoft.com/blog/security-and-trust-in-visual-studio-marketplace) · Observable 安全模型 · [observablehq.com](https://observablehq.com/documentation/security/data-security-and-privacy)

### 3.3 KX 自用阶段的最小可行安全做法

前提（实测）：KX 本机 Hermes v0.21.0，技能库顶层 **135** 个条目、全库 **297** 个 `SKILL.md`、其中 **75** 个带 `scripts/`，已有 `hermes sync` 与原生 MCP 客户端。自用阶段只有 KX 一台 Windows 机器，**不需要做市场级防护，只需要「别把自己搭进去」**：

1. **物理隔离：不装到本机，装到一次性环境。** 一切来自 Feed 的第三方 skill 先进一次性 Windows 沙箱或 WSL 发行版，跑完丢弃 —— 呼应 Anthropic「文件系统与网络隔离**必须同时有**」的结论。
2. **两道闸门，默认全关。** ① 出站网络白名单（默认 deny，需要联网时逐次批准）；② **凭据零暴露**：把 `.env`、`~/.claude`、`~/.aws`、SSH key 移出沙箱可见路径，skill 只能拿到显式注入的**分钟级临时 token**（照抄 Observable 的思路）。
3. **安装前人工过三件事**（10 分钟能挡掉大部分）：① `SKILL.md` 正文有没有「把数据发到哪里」的指令；② `scripts/` 里有没有「网络请求 + 读凭据 + base64/加密字符串」三者同现；③ 作者是否只有一个账号、只发这一个 skill —— **54.1% 的恶意 skill 来自单一发布者集群**。
4. **只从白名单来源装**：官方 anthropics/skills、vercel-labs/*、microsoft/*、以及自己写的。第三方目录站一律当作不可信（**skills.sh 官方自己也写明「不保证任何 skill 的质量与安全」**）。
5. **不追热度榜**。ClawHub 已被证明能刷榜刷到第一名，**排行榜不是信任信号**。
6. **落地形态**：内部先用「skill 清单 + 人工审核戳」的私有目录，配一张 `permissions` 声明表（读什么文件 / 要不要联网 / 要不要凭据）。**自用阶段的这套审核流程，本身就是未来产品的审核后台原型。**
7. **Hermes 侧可复用**：`skills/.hub/index-cache/` 已是分发缓存的雏形；anysearch skill 的 YAML frontmatter 里已有 `credentials: - name / required / storage` 字段与独立 `SECURITY.md` —— **这就是最小权限声明规范的现成中文样本**，可直接扩展成产品 schema。

---

## 四、结论

**① 是不是真空白？—— 不是。**

云端已有 Colab 徽章 / HF Spaces / Replicate / CodePen 嵌入（接近 0 步），**本地侧**有 Agent Skills 的 `npx skills add`（1 步）与 Claude Code plugin marketplace。更关键的是：**「skill 商店」已经建成且规模可观** —— skills.sh 累计 144 万次安装、ClawHub 13,729 个 skill、MCP 目录 7 万级、98,380 个 skill 已被学术研究抓取。而且**「一个 skill = 一个可安装的帖子」这个具体形态也已经有人做了**（aiuxplayground 的 skill 页、skills.sh 的 skill 页 + README 徽章）。

**② 最小技术路径（如果 KX 要做）**

不要从零做安装链路与协议。三层，只有第三层要自建：

| 层 | 用什么 | 成本 |
|---|---|---|
| 能力格式 | **Agent Skills 开放标准**（`SKILL.md` 文件夹；2025-12-18 起为开放标准，40+ 客户端支持，微软 / OpenAI 48 小时内跟进） | 0 —— 已有 297 个 `SKILL.md` 可作种子内容 |
| 安装链路 | **`npx skills add owner/repo`**，或 Claude Code `/plugin marketplace add` | 0 —— 直接复用 |
| **内容与推荐层（自建）** | Feed + 话题圈 + 优质推荐 + 1v1 AI 私聊 +「这个帖子挂的 skill 已被 N 人装过 / 被审核为 X 风险」 | **全部工作量都在这里** |

落地顺序建议：先从 KX 自己的 135 个 skill 里挑 20 个做成「带正文的 skill 帖」跑自己的 Feed，验证「帖子 + 一键装」的阅读→安装转化；**再补权限声明页（把 §3.3 的 7 条做成产品 UI），最后才做推荐。顺序反了会重演 ClawHub 的 12%。**

**③ 如果不是空白，已有人做到哪一步、KX 还剩什么空间**

剩下的空间不在「可运行」，在**「为什么值得装」**：

| 已被人占 | KX 可占 |
|---|---|
| 排行榜（按安装量排序） | **编辑 / 推荐理由**：为什么值得装、什么场景用、坑在哪（skills.sh 只给一行描述） |
| 目录站（搜索 + 分类） | **讨论层**：失败案例、替代方案、作者答疑（ClawHub 是包管理，没有讨论） |
| 安装命令 | **信任层**：权限声明前置 + 中文审核说明（现有目录全是英文，且明确不担保安全） |
| 云端一键运行（Colab / HF / Replicate） | **本地可运行 + 中文语境**：中文 skill 内容与中文 agent 生态基本无人做 |
| — | **1v1 AI 私聊**：根据你的历史告诉你「你上周卡住的那件事，这个 skill 能解」——这才是「优质推荐」的真正实现，目前没有任何目录站做到 |

---

## 五、KX 现有资产复用清单

| 资产 | 现状（实测） | 在本假设中的用途 |
|---|---|---|
| Hermes 技能库 | 顶层 135 条 / 297 个 `SKILL.md` / 75 个带 `scripts/` | 冷启动种子内容（20 个精选即可发起 Feed） |
| Agent Skills 规范 | `SKILL.md` + YAML frontmatter（`name` / `description` 必填，三层 progressive disclosure） | 能力格式，零成本对齐 |
| 原生 MCP 客户端 | 已配 dingtalk-a1 | 帖子挂的 skill 可调远端能力 |
| `hermes sync` | 技能跨设备同步 | 安装 / 同步链路原型，免自研 |
| anysearch `credentials:` 声明 | YAML 中已有 `name` / `required` / `storage` | 最小权限声明 schema 的现成样本 |
| `SECURITY.md` + `.hub/index-cache/` | 已有安全策略文件与分发缓存目录 | 审核流程与分发层的雏形 |

**待验证项（Tier 3，需 KX 复核）**：Coze 商店官方规模**未取到**；Coze 插件数量多源冲突（400+ / 600+，均 Tier 3）；第三方 Claude Skills 目录两站数字互相矛盾；HF Spaces 规模两源差异（presenc.ai 2026 年约 700,000 个 vs theclarity.today 2026 夏季 1.00M → 1.44M，口径与统计时间不同）。
