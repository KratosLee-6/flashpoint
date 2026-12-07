# 两个 Skill 碰撞出新 Skill · 完整实跑记录（2026-10-20）

> 目的：参赛 P0-1「一键装好并跑通」演示的真实读数。
> 两条路径都跑了：**API 直驱**（拿到完整产物）与 **UI 真点**（验证界面流程可用）。
> **每条读数都有对应的命令、状态原文与落盘文件**——不是描述，是执行结果。

---

## 一 母包与目标

| 项 | 内容 |
|---|---|
| A | `libai`（李白.Skill · 中文去 AI 味，**23 个文件**，正文 178,356 字符） |
| B | `dev-expert`（编程专家.Skill · 全栈工程，**84 个文件**，正文 641,276 字符） |
| 合计 | **107 个文件 · 819,632 字符** |
| 融合目标 | 把「代码去 AI 味」和「根因调试硬闭环」合成一个工程助手：读入生硬的生成代码，先去 AI 味让它读起来像人写的，再按根因调试流程定位真因并给出修复 |
| 模型 | `deepseek-v4-pro`（`api.deepseek.com`） |

---

## 二 路径 A：API 直驱（拿到完整产物）

命令：`python tools/fusion_demo.py --port 4182 --pair libai+dev-expert --ctx 400000`

### 阶段 1 · 材料准备（13.2s）

```
packet_sha256        = 454b156a14dbf96b
request_characters   = 197190
规则方向             = directions_for_review
A 方向线索           = 10 条
B 方向线索           = 4 条
```

### 阶段 2 · 碰撞（594.6s）→ 三个候选

| 朝向 | 标题 | 新机制 |
|---|---|---|
| **A** | 根因式去 AI 味工程助手 | 在检测诊断与执行改写之间插入「模板根因卡」：把 D1-D7 命中连同原始例句按段落位置汇总，判断是零散高发还是一致的生成模板；为每个根因假设列出一类可整类修复的动作，只允许按该根因类走 A 的重写手法。步骤3 重跑脚本与四层清单，证据不足即回卡换假设，最多两轮 |
| **B** | 根因证据闸门式代码修复闭环 | 根因证据闸门：Step 3 改码前必须已有复现输出、根因假设和至少一条可执行证据；每处修复只能对应诊断中列出的根因，不允许顺手改无关内容；修完 Step 4 必须重跑同源证据并沉淀失败测试为回归 |
| **C** | 证据锚定式条款交付校对台 | 条款缺陷证据图谱：将每个条款项拆成原文锚点、可核断言、依赖引用三类证据节点；每次修改只允许在该节点上产生 diff；提交前同一节点必须经过取证、改动、回归三段校验 |

**诚实边界（读数自带，不是事后补的）**：

```
value_verified  = False
status          = proposal_needs_review
executed        = False
split_probe.ok  = True          （分段探测通过）
segments        = 6
completeness    = complete      （必需项数量齐全）
json_repairs    = []            （零 JSON 修复）
coverage_gaps   = A:scripts/{compare,rewrite,transform}.py:unresolved
                  B:references/*.md:unresolved ×3
```

### 阶段 3 · 物化（462s，C 向）→ 可运行的新 Skill

```
标题            = 证据锚定式条款交付校对台
产物            = clause_evidence_tracker.json / clause_review_checklist.md
                  / evidence_diff_report.md / selftest.py
selftest 退出码 = 0
逐项 CHECK      = 13/13 通过
修复回路轮数    = 1
仍未通过的验收项 = （无）
可运行          = True
```

13 项逐条：`artifacts_present` · `json_loads` · `json_top_level_keys` ·
`schema_version_type` · `tracker_metadata` · `global_constraints_type` ·
`node_template_type` · `nodes_list_type` · `nodes_conform_template` ·
`checklist_sections` · `diff_report_sections` · `no_diagnostic_markers` ·
`other_python_mains`

**独立复跑验证**（不信报告，自己再跑一遍）：

```
$ cd app/.fusion-runs/materialize/cff150e65d3df7fb03e7d4bb && python selftest.py
[CHECK] PASS artifacts_present
...
[CHECK] PASS other_python_mains
→ 13/13 全过
```

**产物有真货**：`clause_review_checklist.md` 是可执行的逐条检查表——
「取证证据完整性」5 项（每条 diff 有对应节点 / 三类证据字段非空可定位 /
不可改字段逐字一致 / 缺陷证据可复现 / 无法复现缺陷已剔除），
每项都带「检查方法 + 通过标准 + 勾选框」。

---

## 三 路径 B：UI 真点（验证界面流程可用）

命令：`python tools/drive_ui_demo.py --port 4182 --materialize --budget 400000`

Playwright 驱动**真实界面**，每一步都有状态原文：

```
✓ 01-home       首页
→ 完整包碰撞模式 = clicked
→ 预算读回 = 400000 (目标 400000)
✓ 02-input      填好 A/B 与目标
→ 点 prepare = True
✓ 03-coverage   02 材料覆盖（107 文件全列，页面高 44,163 px）
→ 待取消的正文勾选 = 105 个
→ 材料取舍：取消 105 个，剩余勾选 2 个
→ 上下文状态 = 上下文已确认，方向只依据选中正文计算。请检查完整请求后再发送。
✓ 04-directions 方向规则与证据
✓ 05-model-config 模型配置已填
→ 连接探测…  ✓ 05b-probe
✓ 05c-preview   完整请求预览
→ 同意框 = ['#fusion-consent:ok', '#fusion-cost-consent:ok']
→ 发送给模型 = clicked
✓ 05d-sent      已发送 · 等待模型
```

**结论：界面流程从「选包」到「发送给模型」全部走通。**

### 这条路上踩到并修掉的 4 个真问题（都写进脚本注释了）

| # | 问题 | 现象 | 修法 |
|---|---|---|---|
| 1 | `dispatchEvent(new Event('change'))` 对「发送正文」复选框**不生效** | 预算读数仍是「正文 1,097,705 字符」，说明选择没变 | 改用 Playwright 真点击 |
| 2 | 拿到 ElementHandle 列表后逐个点，**第一次点击后面板重渲染、句柄全失效** | `Element is not attached to the DOM` | 每次按 **id** 重新解析选择器 |
| 3 | 改 `#fusion-budget` 会**作废整个 inventory** | 状态栏变「材料已更改，请重新读取并计算方向。」 | 预算必须在 prepare **之前**填好 |
| 4 | 专家模式 prepare 默认**全选 107 个文件**（正文 1,097,705 字符 ≈ 55 万 token） | 状态栏「所选正文仍超出预算…不要用扩大预算代替材料审查」 | 必须做材料取舍（只发入口 SKILL.md） |

> 第 4 条不是 bug，是**产品设计**：专家模式要求逐个文件审查取舍，
> 这正是「不把确定性的活儿交给模型」的体现。快速碰撞模式（auto_select）
> 才是一键路径。

### 界面截图（已归档，可直接用于参赛材料）

`app/docs/screenshots/payathon-demo/`（**8 张，逐张核对过内容，sha256 互不相同**）

| 文件 | 内容 | 核对 |
|---|---|---|
| `01-填入双包与融合目标.png` | A/B 目录、融合目标、预算 400000、「读取完整材料清单」 | ✅ |
| `02-材料覆盖与取舍.png` | 逐文件清单：分类依据 / 取舍理由 / sha256 / 「发送正文」勾选框 | ✅ |
| `03-模型配置.png` | 03 / MODEL REVIEW：端点 + 模型名 + 掩码密钥 + 「先检查连接，再授权材料与费用」 | ✅ |
| `04-连接探测.png` | 「基础 JSON 检查通过 · MiniMax-M3.1-Flash · 0 秒 · 未发送技能材料」 | ✅ |
| `05-请求预览.png` | 真实 system prompt（含 UNTRUSTED DATA / No tools are available 等护栏原文） | ✅ |
| `06-方向规则.png` | 02 / DIRECTIONS：A·23 项材料 / B·84 项材料 + 逐文件 sha256 + 字面引用核查 | ✅ |
| `07-已发送等待模型.png` | 发送后：密钥已从表单清空（发送动作已执行） | ✅ |
| `08-状态栏.png` | 「● 模型正在综合判断；你可以切换页面或刷新，回到这里查看进度。」 | ✅ |

**教训（2026-10-21）**：第一版归档里 **4 张图的 sha256 完全相同**——
`shot()` 只截**当前视口**，而页面在材料审查后就一直没动过，
于是「请求预览」拍成了材料面板、「已发送等待」拍成了**碰撞失败画面**。
**截图和文件名对不上 = 参赛材料里的假证据**，比没有截图更糟。
修法：新增 `tools/shoot_panels.py`——按**面板**定位（取最内层匹配元素）
再裁剪，并逐张用视觉核对内容。

### 已知未完成（诚实记录）

1. **碰撞结果的 UI 截图没拿到**。原因链：
   - 等待循环原写法反复 `inner_text('body')`，在 107 文件卡片的大页面上每次要几秒
     → 跑不完 20 分钟预算（**已修**：改读 `#fusion-status` + 精确选择器
     `[data-fusion="materialize"]`）
   - 修后最后一轮跑到「发送给模型 = clicked」，但状态栏长期停在
     **「发送回执未收到，正在按编号查询原任务；不会自动重复发送。」**（11 分钟未变）。
     这句是 app 的**恢复路径文案**——说明 POST /api/run 的回执没回来。
     最可能的原因：之前被 kill 的浏览器会话在服务端留下了 `running=True` 的 job
     （浏览器关了，服务端线程还在跑），新请求被「已有模型请求」挡住。
   - **下次要做**：先重启本机融合服务（干净 `Workspace`）再跑；或改用新端口。
2. `value_verified` 仍为 `False`——可运行 ≠ 比父本好，需五臂数据（判分器已修，待重跑）。

---

## 四 顺带修的产品级 bug（本轮）

| # | 位置 | 问题 | 影响 |
|---|---|---|---|
| 1 | `scan/scanner.py` 判分器加载 | 未注册 `sys.modules` → `@dataclass` 崩 | round-1/2/2f 判分器层读数**全部作废** |
| 2 | `materialize.repair_round` | 只回喂 traceback，不看逐项 CHECK 失败 | 「跑得起来但没做到验收」无反馈 |
| 3 | `context.auto_selection` | 预算每包各算 + 字节/字符混用 + 不算固定开销 | 稍大的母包必然撞「Context budget exceeded」 |
| 4 | `server.py` do_POST | socket 10s 超时连带限死处理时间；真因被吞成通用错 | 大包必然超时且真因不可见 |
| 5 | `test_skillhub.py` | 相对导入致 16 处 patch 打空 | **每条测试都在打真实网络** |

每条都有对应测试与**反向验证**（改动前先让测试变红）。

---

## 五 一句话结论（诚实版）

> **「两个 Skill 碰撞出一个可运行的新 Skill」这件事，在本机真跑通了**：
> 107 个文件 → 三个有实质内容的新机制候选 → 物化出一个 13/13 自检通过的可运行包体，
> 独立复跑验证通过。UI 流程从选包到发送也全程走通。
>
> **没做到的**：碰撞结果的 UI 截图（等待循环效率问题，修法已明确）；
> 以及 `value_verified` 仍为 `False`——按 41 号文纪律，**「可运行」不等于「比父本好」**，
> 后者需要五臂对照数据，而这批数据的判分器刚被证实无效、正在重跑。

---

*编制：Hermes 2026-10-20｜每条读数均来自本机实跑*
