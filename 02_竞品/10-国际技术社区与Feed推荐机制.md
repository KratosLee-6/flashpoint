# 国际技术社区与 Feed 推荐机制

> 产出日期：2026-09-16 · 项目：AI闪光点（汐构科技）· 阶段：竞品调研（02_竞品）
> 数据口径：流量数字取自 hypestat 镜像页内直列的 SimilarWeb / SEMrush 原值（标 Tier 3，已三源交叉）；官方源码 / 官方文档标 Tier 1。
> 结论先行：**「AI 优质推荐 feed × 人写帖子社区 × 帖内可一键安装运行的 skill」这个三合一，国际上没有人做成。** 最接近的是 daily.dev（AI 策划开发者 feed，无社区、无 skill）与 Hugging Face（社区 + 可跑 Demo，但推荐不是「筛选优质」、能力不是「skill」）。KX 该抄的排序骨架是 **Lobsters**：公式公开、可复现、小团队一周能实现、带 tag 权重与负反馈门；「优质」判定该叠加 **Medium 的人工 Boost**，负反馈量级该抄 **X 的真实权重**。

---

## 1. 长青型技术社区盘点

| 社区 | 流量 / 用户量（来源 · 日期） | 内容质量口碑 | 推荐 / 排序机制 | 变现方式 | 为什么能活下来 |
|---|---|---|---|---|---|
| **Hacker News** | 月访问 13.4M（SimilarWeb 13,375,026，hypestat 镜像 · 2026 抓取）；13.7M（SimilarWeb · 2026-06，alexsignal 引用）；ycombinator.com 14.05M（SimilarWeb 镜像 · 2026-07） | 技术圈**共识最高**，但近年「AI 味评论」成主要抱怨 | **全局单一 front page-rank 公式，无个性化**（所有用户同一首页）；评论同公式排序；另有 flag、反作弊、过热讨论降权 | **没有广告**；YC 品牌价值 + Who's Hiring 板块 + 招聘 | ① 完全不做个性化 → 社区共识可累积；② 规则写得明（guidelines + FAQ + flag 机制）；③ 代码极简（news.arc 一个文件）；④ 强人工审核（dang 长帖解释每次争议决策） |
| **Lobsters** | 月访问约 1.0M（SimilarWeb 1,021,139 / SEMrush 409,712，hypestat 镜像 · 2026）；注册用户 20,000+（14 周年 · 2025-07，LavX 转述站内数据） | 「小众但干净」，比 HN 更少敌意言论；社区自评：算法不是关键，**邀请制 + 强审核**才是 | **hotness 公式可复现**（见 §2.3），带 tag 权重、作者自荐微加成、评论分半权、负 tag 清零 | 用户 pledge drive 众筹（2025 年众筹约 $3.5 万/年，Tier 3） | ① 邀请制 + 循序渐进的文化同化；② 算法透明（源码开放，社区自己写博客解释）；③ 明列 tag 惩罚（`rant` / `culture` 初始降权）压住引战内容 |
| **Reddit**（整体） | 日活唯一用户 121.4M（**官方** Q4 2025 财报 · 2026-02-05）；116M（Q3 2025，Backlinko 引用官方）；营收 2025 年 $2.2B，同比 +69% | 垂类深度最强，但 2025—2026 被 WIRED 点名为「AI slop 重灾区」 | 旧版 `hot` 公式（见 §2.2）已被**多级 ML 推荐系统**取代：候选生成 → 过滤 → 学习排序 → 最终精选；「Best」排序含 ML 推荐（**官方帮助中心明写**） | 广告 + **数据授权**（AI 训练方付费） | ① 子版自治（mod 免费劳动）、② 垂类数量级不可替代、③ 搜索流量 + Google 收录红利 |
| **r/LocalLLaMA** | 成员 820.7K，30 日 +24.7K（+3.1%）（ReddTrends / prowlo 子版快照 · 2026） | AI 垂类里**实用信息密度最高**（本地推理实测、量化对比） | 承接 Reddit 全局 ML 排序 + 子版内新帖流 | 无独立变现（广告计入 Reddit） | 需求本身爆炸式增长：开源模型每两周一个大版本，社区是唯一非厂商信源 |
| **r/MachineLearning** | **未取到**（本次未取得官方或第三方可靠口径，不作估算） | 学术向，Pro 标签筛选 | 同上 | 同上 | 同上 |
| **Product Hunt** | 月访问 3.4M（SimilarWeb 3,384,953 / SEMrush 4.6M，hypestat 镜像 · 2026）；另有 2.7M 月访（StartupList · 2025，Tier 3） | 声量持续下降；「Featured 率从 60—98% 崩到 10%」被多方转述 | **points 非纯 upvote**：upvote + 评论 + 其他「真实互动」信号加权；**2024-01 起改为人工 Featured / All 双轨**，只有约 10% 的发布能上首页 | 广告 + 赞助 + 招聘 | 卖家侧刚需：launch 是「一次性的公关渠道」，供给端（造产品的人）永远比需求端多 |
| **Dev.to** | 月访问 8.1M（SimilarWeb 8,069,770 / SEMrush 9.1M，hypestat 镜像 · 2026）；8.3M（hypestat 自估）；另一来源称 7.8M（Exploding Topics · 2026-06） | 中等，**AI 生成文比例高**，被开发者视为「SEO 农场」 | 关注流 + tag 流 + 算法推荐（Forem 开源，无官方公式公开） | 赞助内容、DEV Pro、招聘板 | ① 开源（Forem）可自托管、② 极强的 Google 长尾 SEO 入口 |
| **Indie Hackers** | 月访问 640.4K（SimilarWeb 二手 / SEMrush 453,766，hypestat 镜像 · 2026）；754,800（SimilarWeb · 2026-06，alexsignal） | 中上，但被指「已不是 bootstrapper 主战场」 | 论坛板块流 + newsletter + milestone 帖 | **Stripe 旗下**，不依赖自身变现 | 母公司补贴 + 创始人访谈内容资产（Courtland Allen 系列） |
| **Substack** | 月网站访问约 150M、MAU 20M、付费订阅 5M+（Chris Best 公开口径 · 2025，Sprout 转述，Tier 3）；估值 $1.1B（2025-07） | **高**——以「人类写作」为品牌立场，反 AI slop 最鲜明 | 订阅关系图 + **站内推荐（Notes / recommendations）**。2025 年末从静态 two-tower 迁到 **sequential 模型**（按阅读旅程预测下一篇），站内网络特征贡献约 60% 的发现量 | 付费订阅抽成 10% | ① 创作者直接变现闭环（不用靠广告/流量分润）；② **站内 feed 自给自足**：2025-10 起三个月内 32M 新订阅来自 App 内 feed 而非外部链接 |

*注：hypestat 镜像页同时列出自身估算、SEMrush、SimilarWeb 三套值，本文优先取 SimilarWeb 列，并标注区间。*

---

## 2. 排序算法的具体机制（重点 · 可复现）

### 2.1 Hacker News：gravity 公式（源码级，Tier 1）

官方 FAQ 原文（2026-09-16 抓取）：「The basic algorithm divides points by a power of the time since a story was submitted. Comments in threads are ranked the same way. Other factors affecting rank include user flags, anti-abuse software, software which demotes overheated discussions, account or site weighting, and moderator action.」
来源：Hacker News FAQ · news.ycombinator.com · https://news.ycombinator.com/newsfaq.html

**news.arc 源码（Arc 语言，Paul Graham）**：

```lisp
(= gravity* 1.8  timebase* 120  front-threshold* 1
   nourl-factor* .4  lightweight-factor* .3 )
(def frontpage-rank (s (o scorefn realscore) (o gravity gravity*))
  (* (/ (let base (- (scorefn s) 1)
          (if (> base 0) (expt base .8) base))
        (expt (/ (+ (item-age s) timebase*) 60) gravity))
     (if (no (in s!type 'story 'poll))  1
         (blank s!url)                  nourl-factor*
         (lightweight s)                (min lightweight-factor*
                                            (contro-factor s))
                                        (contro-factor s))))
```

**可复现伪代码**：

```
score = (P - 1)^0.8 / (T + 2)^1.8 × penalty
  P = 净点数（-1 抵消提交者自己那一票）
  T = 提交后小时数
  1.8 = gravity；timebase 120 分钟 = 让新帖还有 2 小时窗口
  分子指数 0.8：点数不线性加分，越涨越钝
penalty 相乘项：
  非 story/poll 类型 → 1
  无 URL（Ask HN 类）→ 0.4
  lightweight（短文本帖）→ min(0.3, contro-factor)
  否则 → contro-factor（评论数 > 20 且评论 > 点数 时急剧降权，防引战）
```

- 来源（源码解读）：How Hacker News ranking algorithm works · medium.com/hacking-and-gonzo（jaytaylor 镜像 · 2020-02-05）
- 来源（实测校准）：righto.com · **2013-11-01** —— 实测：front page 约 **20% 的帖子被施加了某种惩罚**；含 NSA 关键词的帖子被自动降权（后已取消）；「controversy」惩罚在评论超约 40 条后很重。另：**不是每次刷页全量重排**——投票只重排该帖，每 30 秒随机挑前 50 名中的一篇重排，页面缓存 90 秒。
- 现行复杂度：dang 2017-03-14 在 HN 上回应「我逆向了 HN 排序算法」时明确：「That's almost seven years out of date. The algorithm has changed significantly since then… Flags affect a story's position, but that algorithm doesn't mention flags at all.」→ **公式骨架不变，但已叠加 flag、账户加权、站点加权、反作弊。**（来源：news.ycombinator.com/item?id=13867739 · 2017-03-14）

### 2.2 Reddit：hot / confidence / controversy（源码级，Tier 1）

来源：reddit-archive/reddit · `r2/r2/lib/db/_sorts.pyx` · https://github.com/reddit-archive/reddit/blob/master/r2/r2/lib/db/_sorts.pyx

```python
cpdef double _hot(long ups, long downs, double date):
    s = score(ups, downs)          # ups - downs
    order = log10(max(abs(s), 1))
    sign = 1 if s > 0 else (-1 if s < 0 else 0)
    seconds = date - 1134028003    # 2005-12-08 固定偏移
    return round(sign * order + seconds / 45000, 7)
```

**可复现伪代码**：

```
hot = sign(s) × log10(max(|s|, 1)) + (创建时间戳 - 1134028003) / 45000
  → 点赞打**对数**加成（100 票≈2，1000 票≈3，1000→1100 票几乎无感）
  → 时间打**线性**加成，45000 秒 ≈ 12.5 小时涨 1 分
  → 结论：只要帖子够老，票数永远追不上时间；一条 12.5 小时后等于「多 10 票」
```

另外两个仍在用的经典算法：

```python
# Best（confidence，Wilson 下界，z = 1.281551565545 即 80% 置信）
confidence = (p + z²/2n - z·sqrt(p(1-p)/n + z²/4n²)) / (1 + z²/n)
# 作用：少量票（1/1）不会因为 100% 而排名虚高 → 早票权重被压

# Controversy
controversy = (ups + downs) ** (downs/ups if ups > downs else ups/downs)
# 作用：把「激烈对撕」的帖子单独排序，而不是让它冲上榜首
```

**现行 Reddit 家（官方）**：官方帮助中心明写 Home feed 里有 **ML 生成推荐**（"Home feed recommendations are recommendations for posts that use machine learning"，https://support.reddithelp.com/hc/en-us/articles/4402284777364 ）；官方 r/blog 说明 Best 排序走「多来源候选 → 多重过滤 → 排序」（2021-07，https://www.reddit.com/r/blog/comments/o5tjcn/ ）；r/RedditEng 2025 年末公布把 **Home Feed Ranker 从 CPU 迁到 GPU**，服务成本降 10×，并为接入 **Transformer 架构**铺路（https://www.reddit.com/r/RedditEng/comments/1otn0wl/ · 2025-11）。

### 2.3 Lobsters：带 tag 权重的 hotness（源码级 + 第三方复算，Tier 1/3 双源）

来源（源码）：lobsters/lobsters · `app/models/story.rb` · `HOTNESS_WINDOW = 60 * 60 * 22`
来源（复算）：How the Lobsters front page works · blog.nilenso.com · **2026-01-20**（作者另在 atharvaraykar.com/lobsters 发布交互版，并已发布 sign 项的更正）

```
hotness = -1 × ( base + order × sign + age )      # 升序排列，越负越靠前

base  = Σ 各 tag 的 hotness_mod（每个 -10 ~ +10）
        + 0.25（若作者自己提交自己的链接）
order = log10( max( |score + 1| + cpoints, 1 ) )
cpoints = min( comment_points, story_score )
  comment_points = 0                               若 base < 0
                 = 0.5 × Σ(单条评论分 + 1)         否则     # 评论票算半票
age   = created_at 的 unix 时间戳 / 79200（22 小时）
sign  = -1 若 score < 0，+1 若 score > 0，否则 0
```

**四个可抄的设计点**：

1. **tag 预置权重**：`culture`、`rant` 等 tag 的 hotness_mod 为负 → 这类帖子天生上不了首页，不需要人工每帖判断。
2. **作者自荐微加成 +0.25**：反直觉但是故意的（对冷启动友好）。
3. **评论分封顶**：`cpoints ≤ story_score`；且 base 为负时评论分直接归零 → **低分高评论的引战帖无法靠吵架冲榜**（这是 HN 的 contro-factor 的更简洁版）。
4. **时间项线性、票数项对数** → 22 小时涨 1 单位，Father time 必胜，首页必然滚动。

复算者自评（Tier 3）：「算法本身很稳，但它不是 Lobsters 之所以是 Lobsters 的原因——**真正决定站点性格的是有观点的审核、狭窄的技术定位和邀请制带来的文化同化**。」

### 2.4 Product Hunt：points 制 + 人工 Featured（官方口径，Tier 1）

官方帮助中心原文（2025-10-01 更新）：「Every launch on Product Hunt is assigned points, which determine its ranking on the homepage. These points are calculated based on genuine engagement, including upvotes and other signals, such as comments… **not all upvotes carry the same weight** — our system considers various factors to ensure rankings reflect authentic community engagement.」
来源：What are points? · help.producthunt.com · https://help.producthunt.com/en/articles/10275873-what-are-points

| 因子 | 事实 | 来源 |
|---|---|---|
| 首页排序 | points（upvote + 评论 + 其他互动加权），**非 upvote 原值** | Product Hunt 官方帮助 · 2025-10-01 |
| 权重因子（官方未公布完整） | 账号真实度 / 账号年龄、地域多样性、评论质量、**早期互动速度**（Tier 3 转述） | LaunchPact 2026 分析；Awesome Directories 2025 |
| 双轨制 | **2024-01 起改为 Featured / All 双轨**，人工策展决定谁能上首页、App、newsletter；Featured 率从 60—98% 降到约 10% | 多家转述（Tetriz.io 数据，shno.co / techdemis / blazonagency · 2026） |
| 效果 | 未被 Featured = 首页/App/榜单全部不可见 | 同上 |

**对 KX 的启示**：Product Hunt 证明了「纯票数排序」在商业动机强的社区必然被刷，**必须引入非票数信号 + 人工门**。

### 2.5 X（Twitter）For You：真实权重表（官方源码，Tier 1）

来源：xai-org/x-algorithm（Apache-2.0，创建于 **2026-01-19**，32.5k stars）、`home-mixer/params/param.rs`（**最后同步 2026-09-02T16:03:45Z**）、`home-mixer/scorers/ranking_scorer.rs`。
注意：这是 2026 年新开的官方仓库，取代 2023 年那个 73k stars 的 `twitter/the-algorithm`。

**四段流水线**：候选生成 → 过滤（visibility filtering）→ **Transformer（Phoenix）打分** → 混合输出。

- 网内（关注）：`ThunderMaxResults = 1200`
- 网外（检索）：`PhoenixMaxResults = 1000`、`TweetMixerMaxResults = 800`、SimClusters 聚类召回
- 打分形式：`score = Σ w_action × P(action | viewer, post)`，权重见下表

| 行为 | 权重 | 行为 | 权重 |
|---|---|---|---|
| 复制链接分享 share_via_copy_link | **+20.0** | 视频展开 video_open | +0.07 |
| 回复 reply | **+5.0** | 图集展开 photo_expand | +0.05 |
| 引用 quote | +5.0 | 停留 dwell | +0.05 |
| 私信分享 share_via_dm | +5.0 | 长停留 cont_dwell_time | +0.004 |
| 关注作者 follow_author | +4.0 | 未停留 not_dwelled | −0.02 |
| 转发 retweet | +1.0 | 点踩 not_interested | **−43.2** |
| 普通分享 share | +2.0 | 屏蔽 block_author | −31.2 |
| 点赞 favorite | **+0.5** | 静音 mute_author | −58.8 |
| 点击 click | +0.4 | **举报 report** | **−234.0** |
| 打开链接 open_link | +0.2 | 互关回复加权 boost | +15.0 |

**三条必须读懂的设计**：

1. **权重乘的是「预测概率」，不是「原始计数」**。官方 2026-08-14 更新特别纠正：「it'd be incorrect to see that a report has 468 times higher weight than a like and conclude that '1 report cancels out 468 likes'」。−234 / +0.5 = 468 倍只是相对系数，实际还要乘各自的预测概率。
2. **网外内容打折**：`OonWeightFactor = 0.75`，`TopicOonWeightFactor = 0.5` → 陌生人内容天然要按 75% / 50% 折算，保护关注关系。
3. **负反馈是绝对量级不对称**：正向最高 20（复制链接），负向最高 −234（举报）。**「一个举报 ≈ 11.7 个复制链接」** 这个量级关系比任何「点赞数」都值得抄。

---

## 3. AI 参与内容推荐的已上线案例 + 用户反感点

### 3.1 已上线案例（有具体机制的）

| 案例 | 机制 | 上线 / 关键时间 | 来源 |
|---|---|---|---|
| **Reddit Answers**（AI 搜索） | 从站内帖子里生成带引用的摘要答案；2025-04 起**只搜 Reddit 站内** | 2024-12 上线；周活从 1M（2025 Q1）→ **15M（2025 Q4）** | prowlo / agilegrowthlabs / soar.sh 转述财报，**Tier 3 待验证**（本次未取到官方原文数值） |
| **Reddit Home Feed ML 推荐** | 候选生成 → 过滤 → 学习排序；`Best` 排序含 ML 推荐 | 2021 起迭代；2025-11 迁 GPU | **Tier 1**：support.reddithelp.com + r/RedditEng |
| **Reddit 下线 r/all** | 取消唯一的「非算法」无序信息流，全部走个性化 Home | 2025-12 测试 → **2026-04-02 正式下线** | **Tier 2**：The Verge 2026-04-02；Mashable / Times of India 同日 |
| **HN 的「反 AI 排序」立场** | **不做个性化、不做 AI 排序**；所有用户同一首页；2026 反而加 AI 内容禁令 | FAQ 长期；guidelines 2026 更新 | **Tier 1**：newsfaq.html + newsguidelines.html（2026-09-16 抓取） |
| **Substack 推荐系统重建** | two-tower 静态模型 → **sequential（按阅读旅程/session 预测下一篇）**；同时给创作者做「付费转化」预测 | 2025 年末（Mike Cohen，head of data，公开技术贴） | **Tier 2**：mrkcohen.substack.com |
| **Substack 站内 feed 的自给** | 3 个月内 **32M 新订阅来自 App 内 feed**，Notes 贡献 25% 新付费转化 | 2025-10 | Tier 3（官方创作者活动口径，多家转述） |
| **Medium：人工 curation 挡 AI 内容** | 明确「不检测 AI，而是只推优质」；一周人工精审约 **5000 篇 / 120 万篇发布（0.5%）**；Boost 只走人工 | 2024-03-19 | **Tier 1**：medium.com/blog 官方 |
| **Perplexity Discover** | AI 生成/策划的 feed，公开招募 Discover Curator（人类策展人）挂名 | 2025 持续 | Tier 2：perplexity.ai/curators |
| **Arc Search「Browse for Me」** | 多页并行读取 → 生成带引用的摘要页（AI 版「信息流一屏化」） | 2024 上线；公司转向 Dia、Arc 停更 | Tier 2：browsercompany.substack.com「Letter to Arc members 2025」 |
| **daily.dev** | 开发者 AI 策划 feed（浏览器新标签页形态） | 2025—2026 | Tier 3，未取到用户量官方数字 |

**关键观察**：**没有任何一家大平台把「LLM 直接决定排序」当作对外卖点宣传。** Reddit / Substack / Medium 用的是 ML 排序 + **人类策展兜底**；HN 直接反向操作（禁 AI 内容）。AI 在推荐里的角色是「候选生成 + 摘要 + 去重」，**不是「质量裁判」**——质量裁判仍然由人做。

### 3.2 用户对 AI 推荐 / AI 内容的反感点（带来源）

| # | 反感点（原话/结论） | 来源 · 日期 · Tier |
|---|---|---|
| 1 | **「Broken English is better than AI slop.」** HN 官方 guidelines 明文：「Don't post generated text or AI-edited text. HN is for conversation between humans.」 | newsguidelines.html · 2026-09-16 抓取 · **Tier 1** |
| 2 | HN 版主 dang：AI 写作现在**自带污名**；将新增「I think it's genai」作为 flag 理由（该 Ask HN 帖 430 分 / 222 评论） | onthewire.ai · 2026-07-13；aiweekly.co · **Tier 2** |
| 3 | 开发者对 AI 味正文的排斥：**78%（668 人问卷）一旦察觉 AI 写作立刻停止阅读，71% 之后回避该作者**；另一份报告称 98% 偏好「不完美但真实」的人类写作 | daily.dev「The revolt of the reader」；writethatblog.substack.com · 2026 · **Tier 3 待验证** |
| 4 | Stack Overflow 2025 调查（49,000+ 人）：**46% 不信任 AI 输出准确度**（2024 为 31%，显著恶化）；75.3% 不信任 AI 答案；官方新闻稿自己用了「AI slop」这个词 | stackoverflow.co 新闻稿 · **2025-07-29 · Tier 1** |
| 5 | 「AI slop 正在毁掉 Reddit」——mod 与用户被热门子版的 AI 帖淹没 | WIRED「AI Slop Is Ruining Reddit for Everyone」· **Tier 2** |
| 6 | Reddit 下线 r/all 引发长期用户反弹：「把无序浏览也变成算法 feed」 | The Verge · **2026-04-02 · Tier 2** |
| 7 | 「AI slop 正在改变社交媒体，并引发反弹」；LinkedIn 开始主动打压 AI slop 帖 | BBC News · 2026；The Independent · 2026 · **Tier 2** |
| 8 | 学术量化：HN + Reddit 2023—2026 共 **2500 万条评论**，「That's AI slop, you bot!」式指控已成为社区的门禁机制（social gatekeeping），哪怕语言特征上无法区分 | arXiv 2606.12073 · 2026 · **Tier 2** |
| 9 | 用户主观感受：「算法改版后越刷越难受」——个性化 feed 让多巴胺曲线变差 | r/TheoryOfReddit 讨论 · **Tier 3** |

**给 KX 的直接推论**：如果「AI闪光点」用 AI 生成帖子正文，**等于自绝于目标用户**。AI 只能做：采集、去重、摘要、排序候选、生成草稿；**正文必须人写，且必须明示「这条是人写的」**。HN 的 rules 就是现成的合规话术模板。

---

## 4. 垂直技术社区的死亡 / 衰退名单

| 社区 | 巅峰 | 结局 · 时间 | 死因分类 | 来源 |
|---|---|---|---|---|
| **Digg** | 2008 年月访 2 亿级 | Digg v4（2010-08）改版 → 流量跌 26%（美国）/ 34%（英国），核心用户起义；2012 拆分卖给 Betaworks | **C 产品重写 + 剥夺核心用户权力**：把「用户投票决定」换成「关注关系 + 算法」 | Search Engine Land 2010；Computerworld 2010；Guardian 2010-08-31 |
| **Slashdot** | 2000 年代技术社区之王 | 几度易主（VA Linux → Dice → Slashdot Media），编辑流失（CmdrTaco 2011 离职），匿名发帖被关，投票停更；用户流向 Digg→Reddit→HN | **B 资本转手 + 人才流失 + 竞品替代** | Ask HN 讨论 2025-03-03（id=43242301）；WIRED 2011-08-25 |
| **Google Reader** | RSS 时代中枢 | **2013-07-01 关停** | **A 平台依赖 / 母公司战略转向** | 广泛报道（Tier 2） |
| **Nuzzel** | 新闻聚合 newsletter 标杆 | 2021-05-06 关停（Twitter 收购 Scroll 后） | **A 平台依赖**：核心数据源是 Twitter API | Nuzzel 官方公告 blog.nuzzel.com；The Verge 2021-05-04 |
| **StumbleUpon** | 2010 年前后 2,500 万用户 | **2018-06-30 关停**，转型 Mix | **E 被新交互形态替代 + 变现失败**：随机发现输给算法 feed | Wikipedia / 多方报道（Tier 2） |
| **Voat** | 2015 年 Reddit 移民潮峰值 | **2020-12 关站**，官方理由是 API/服务器成本与「不可持续」 | **D 无商业模式 + 运营成本** | Wikipedia（Tier 3） |
| **Imzy** | 融资 $1,100 万的「nice Reddit」 | **2017-05-25 宣布关停**，存活约 1.5 年 | **D 无差异化 + 温和氛围无法产生增长飞轮** | The Verge 2017-05-25；Axios 2017 |
| **Cohost** | 2022-06 上线，反大厂叙事，创作者友好 | **2024-09 宣布、年底关停**：官方称「撑不住营收与士气的缺口，长期超负荷（审核、工程、运营）」 | **D 变现失败 + 审核成本 + 团队耗竭** | TechCrunch 2024-09-12；jkap.io 复盘（作者为联创） |
| **Stack Overflow** | 2014 年月提问 20 万 | 2025 年末月提问 **<5 万**；较 2022 降 **77—78%**；被 InfoWorld 定性为「开发者正在离开」 | **E 被 AI 摘要替代 + F 社区文化反噬（提问者被嘲讽）** | InfoWorld 2026-01-12；byteiota 2026-01-23；HN 讨论（2025-01-08，gist 数据）；Boing Boing 2026-01-14 |

### 死因分类（六类，可直接用于 AI闪光点的风险清单）

| 类别 | 机制 | 判据（可自检） | 代表 |
|---|---|---|---|
| **A 平台依赖** | 核心内容/关系在别人的 API 后面 | 你的 top 3 数据源里是否有一个能被单方面关停？ | Google Reader、Nuzzel |
| **B 资本转手** | 收购方战略变了，维护者走了 | 团队是否只剩 1—2 人写代码？ | Slashdot |
| **C 产品重写** | 把「用户投票」换成「算法/关注」，剥夺核心用户的权力感 | 改版是否减少了老用户能影响的东西？ | Digg v4 |
| **D 无商业模式 + 审核耗竭** | 免费社区的收入抵不住人肉 moderation | 单条 UGC 的审核成本 > 单用户 ARPU？ | Cohost、Imzy、Voat |
| **E 被新交互替代** | 随机发现 / 论坛流 输给 算法 feed；答案站输给 AI 摘要 | 你的核心动作是否已被大模型免费代劳？ | StumbleUpon、Stack Overflow |
| **F 文化反噬** | 老用户对新人的敌意把供给掐死 | 新人的第一帖会不会被嘲讽？ | Stack Overflow、Slashdot |

---

## 5. 结论

### ① 国际上有没有人做「AI 优质推荐 + 可执行 skill」的 Feed？

**没有做成一体化的。** 现有玩家各占一角（下表），交叉处是空白。

| 能力 | 谁最强 | 缺什么 |
|---|---|---|
| AI 策划的开发者 feed | **daily.dev**（浏览器新标签页 = 最接近「Windows 桌面自用」形态） | 没有社区讨论、没有可执行 skill、内容只有链接 |
| 社区 + 可一键运行的能力 | **Hugging Face**（帖子/讨论 + Spaces 可跑） | 推荐不是「筛优质」（是热度/榜单）；能力体量大（模型/Demo），不是「skill」 |
| 可一键安装的运行能力目录 | **Smithery / MCP Registry / Glama**（2026 年 5 月已索引 27,000+ MCP server；Smithery 11,414+） | 纯目录，没有 feed、没有社区、没有人的讨论 |
| 人工策展挡 AI 的「优质推荐」 | **Medium**（0.5% 人工精审 + Boost） | 是写作平台，不是技术社区；无 skill |
| 反 AI slop 的技术社区 | **Hacker News**（禁 AI 生成/编辑正文 + 全局同一首页） | 明确不做个性化推荐，没有 skill 概念 |
| 创作者与读者的闭环 | **Substack**（32M 站内新订阅 / 3 个月） | 纯文字，无技术内容、无 skill |

**最接近的单一产品：daily.dev。** 理由：① 形态最像（开发者、桌面/新标签页、AI 策划、每天一次）；② 商业模式清晰（广告+招聘）；③ 但它的最大缺口正好是 KX 的差异点——**它只有链接和摘要，没有「帖子 + 讨论 + 可一键安装运行的 skill」这个三位一体**。
**次接近：Hugging Face**（唯一同时具备「社区讨论 + 可运行产物」的平台，但推荐机制是榜单而非「帮你筛优质」）。
**威胁**：Anthropic / OpenAI 的 skill / app 商店正在往「可安装能力」长，一旦加上「社区 feed」，窗口会显著收窄。

### ② 如果 KX 要做，推荐参考哪个产品的推荐机制？

**主骨架抄 Lobsters，质量门抄 Medium，负反馈量级抄 X，反 AI 立场抄 HN。** 具体配方：

```
score = -1 × ( base + log10(max(|S| + C, 1)) × sign + age )

S（可见加权分） = 点赞 × 1.0 + 「我装了这个 skill 并跑通」× 2.0 + 「我 fork 了」× 1.5
                 （「装并跑通」是 AI闪光点的独有信号，直接对应 KX 的差异点）
C（评论分）     = min( 0.5 × Σ(评论分 + 1), S )          # 封顶，吵架上不了首页
base            = Σ tag_mod（例：带可运行 skill +0.5；纯转贴 / 水帖 -1；引战 -3）
                  + 0.25（作者发自己的东西）
age             = 发帖时间戳 / 79200（22 小时涨 1 单位）
```

**四道硬门（分别来自四个产品）**：

| 抄谁 | 抄什么 | 为什么 |
|---|---|---|
| **Lobsters** | 时间项线性、票数项对数；tag 预置权重；`cpoints ≤ score` 且 base 为负时清零；邀请制 + 明列 tag 惩罚 | 一个文件就能实现、可解释、对冷启动友好（新帖有 2 小时窗口），且天然压住引战帖 |
| **Medium** | **「不检测 AI，只推优质」**：AI 做候选生成 + 去重，**人工（KX 本人起步）做最终 Boost 判定**；披露审核覆盖率 | Medium 已证明纯靠 AI 判质量不可行，人工精审 0.5% 就够塑造调性 |
| **X** | 负反馈量级不对称：举报 = −234 / 点赞 = +0.5（≈468 倍）；网外内容打 0.75 / 话题网外打 0.5；权重乘预测概率而非原始计数 | 一个举报必须能压掉上百个赞，否则刷分会立刻吃掉 feed 质量 |
| **HN** | ① 全局同一首页（至少做一个「共识首页」tab，不做纯个性化）；② guidelines 明文禁 AI 生成/编辑正文；③ 每条降权规则公开写出来 | HN 是唯一在 2026 年**逆势**变强的技术社区，靠的就是「规则透明 + 社区共识 + 人的对话」 |

**两条反向建议**：
1. **不要做「AI 写的帖子」**。Stack Overflow（46% 不信任 AI 输出）、HN（禁 AI 正文）、BBC（AI slop 反弹）三条独立证据同向：目标用户对 AI 正文的容忍度在**下降**。
2. **不要一开始就做个性化 feed**。Reddit 下线 r/all 是 2026 年最强反面教材；HN 与 Lobsters 活过 10 年，恰恰因为**所有人看到同一个首页**——社区共识需要公共版面才能沉淀。

---

## 附：本文引用来源清单

| 来源 | 域名 | 日期 | Tier |
|---|---|---|---|
| Hacker News FAQ（排序官方口径） | news.ycombinator.com/newsfaq.html | 2026-09-16 抓取 | 1 |
| Hacker News Guidelines（禁 AI 正文） | news.ycombinator.com/newsguidelines.html | 2026-09-16 抓取 | 1 |
| news.arc 源码（frontpage-rank） | arclanguage/anarki · github.com | 2013 起流传 | 1 |
| How HN ranking really works（实测惩罚率） | righto.com | 2013-11-01 | 3（作者为前 Google 工程师，方法可复核） |
| dang 回应「算法已大幅变化」 | news.ycombinator.com/item?id=13867739 | 2017-03-14 | 2 |
| Reddit `_sorts.pyx`（hot/confidence/controversy） | github.com/reddit-archive/reddit | 2015 归档 | 1 |
| Reddit Home feed recommendations（官方） | support.reddithelp.com | 持续更新 | 1 |
| Reddit Home Feed on GPU | reddit.com/r/RedditEng | 2025-11 | 2 |
| Reddit 下线 r/all | theverge.com | 2026-04-02 | 2 |
| Reddit Q4 2025 财报（DAUq 121.4M） | investor.redditinc.com | 2026-02-05 | 1 |
| Lobsters story.rb（HOTNESS_WINDOW 等） | github.com/lobsters/lobsters | 2026 抓取 | 1 |
| Lobsters 首页算法复算 | blog.nilenso.com / atharvaraykar.com | 2026-01-20 | 3 |
| Product Hunt points 机制（官方） | help.producthunt.com | 2025-10-01 | 1 |
| Product Hunt Featured 率 10% | shno.co / techdemis / Awesome Directories | 2026 | 3 |
| X For You 算法源码与权重 | github.com/xai-org/x-algorithm（param.rs / ranking_scorer.rs） | 创建 2026-01-19，参数同步 2026-09-02 | 1 |
| Substack 推荐系统重建（sequential） | mrkcohen.substack.com | 2025 年末 | 2 |
| Substack 32M 站内新订阅 | blogherald.com / 官方创作者活动口径 | 2025-10 | 3 |
| Medium 人工 curation 挡 AI 内容 | medium.com/blog | 2024-03-19 | 1 |
| Medium AI 内容政策 | help.medium.com | 持续更新 | 1 |
| Stack Overflow 2025 开发者调查 | stackoverflow.co 新闻稿 | 2025-07-29 | 1 |
| HN 禁 AI 评论（二手报道） | cybernews.com / onthewire.ai / aiweekly.co | 2026-07 ~ 2026-09 | 2 |
| AI slop 指控量化（2500 万条评论） | arxiv.org/abs/2606.12073 | 2026 | 2 |
| Reddit AI slop | wired.com | 2025—2026 | 2 |
| AI slop 与反弹 | bbc.co.uk | 2026 | 2 |
| 死因史料（Digg/Slashdot/Nuzzel/Cohost/Imzy/Voat） | Guardian / WIRED / Verge / TechCrunch / blog.nuzzel.com / Wikipedia | 2010—2024 | 2—3 |
| 流量数据（HN / Lobsters / PH / DEV / IH / Substack） | hypestat.com（页面内含 SimilarWeb 与 SEMrush 原值） | 2026 抓取 | 3（三源交叉） |

**未取到 / 待验证**：① r/MachineLearning 成员数（无可靠口径）；② Reddit Answers「15M 周活」的官方原文（仅 Tier 3 转述）；③ Product Hunt 的完整权重因子列表（官方未公布）；④ daily.dev 的用户量官方数字；⑤ HN 是否存在官方「AI 排序实验」（**结论：未取到，且 FAQ + guidelines 均指向「不做个性化排序」的反向立场**）。
