# 包理解与 Skill 融合底座 / Package-aware synthesis foundation

> 2026-09-24 当前本地状态：碰撞台统一承接 Skill 融合；新增实际 Skill ZIP 与独立证据下载，以及六题七臂的真实会话试验记录。电工 × 画语未达到整体收益门槛，保持实验/未经人审状态。见[结果与机制](../docs/REAL-FUSION-2026-09-24.md)。历史 v1.4.0“模型融合”名称不是当前的融合对象；通用候选自动构建器尚未交付。

> 2026-09-24 P0 本地增量：[材料覆盖/上下文审查与使用步骤](../docs/P0-2026-09-24.md)。App 先全量清点再按完整文件选择；可修订分类和依据、检查逐项字符成本、查看缺失引用、复用指纹绑定的材料配置、导出审查回执。未选正文不可作为模型证据；覆盖缺口必须保留。CLI `prepare` 仍为整包方式，超预算拒绝；不自动采用 App 审查意见。

> 2026-09-24：App 新增同标签页刷新后的任务编号恢复，详见[说明与验证](../docs/UPDATE-2026-09-24.md)。CLI 和服务端内存任务契约未改变，不是持久任务队列。

状态：底座已在 v1.4.0 接入 App「模型融合」，CLI 继续可用；原有声明比较独立保留。Python 3.11+，仅标准库；测试环境 Python 3.13。属于 **AI--boom 主产品**，不是 DSH 插件。

Status: integrated into the v1.4.0 App through a loopback service; the CLI remains supported. The existing declaration comparator remains a separate feature. Python 3.11+ standard library; tested with Python 3.13. Owned by the full product repository.

## Jev 专职预读子代理 / Optional preread worker

新增 `python -m app.fusion preread-agent`，提供 `configure`、`probe`、`preview`、`run`。仅做结构化选材建议，不替代融合主模型，不执行包、不自动裁掉材料。密钥只从用户授权的本机文件读取，仓库忽略目录只保存文件路径引用。详见 [职责、命令和鉴权回执](JEV-AGENT.md)。

2026-09-24 本机接线状态：**官方鉴权返回 HTTP 401，Jev 真实推理仍未执行**；不能用模拟单元测试或官方示例代替实测。前一轮 [规则 / 本地模型筛选报告](../docs/PREREAD-2026-09-24.md) 与冻结协议保持不变。

## 为什么需要这一层 / Why this module exists

Skill 的价值可能在入口指令、脚本、知识资料、模板或远端服务中。先取得实际材料，再让模型分析两者贡献、新机制和所需实现。模型负责提出语义方案；程序负责材料与证据的一致性、通信失败处理和状态。模型输出不是已经运行或有效的能力。

Capabilities may live in instructions, scripts, knowledge, templates, or remote services. This module reads available material, asks an explicitly configured model for evidence-backed profiles and A/B/C proposals, and validates the structure and references. Proposals are not execution or value evidence.

## 四个命令 / Four commands

从仓库根目录执行。`A`、`B` 接受根目录含 `SKILL.md` 的目录或 ZIP；ZIP 允许一个共同的外层目录。

Run from the repository root. A/B accept directories or ZIPs with a root `SKILL.md`; a common outer ZIP directory is supported.

```powershell
python -m app.fusion prepare --a "C:\Skills\A" --b "C:\Skills\B.zip" --gap-a "已核实但尚未提供的资料" --out app/.fusion-runs/demo/packet.json
python -m app.fusion directions --packet app/.fusion-runs/demo/packet.json --out app/.fusion-runs/demo/directions.json
python -m app.fusion preview --packet app/.fusion-runs/demo/packet.json --out app/.fusion-runs/demo/request-preview.json
```

`--goal` 为选填偏好或限制，省略或留空时从两个 Skill 的材料自由探索，不要求用户预测结果。若已有偏好，可加 `--goal "优先探索学习场景，只使用本地工具"`；最多 6000 个字符，超限拒绝而不截断。自由探索不自动填入任何目标，模型必须把推导出的对象、问题与工作流标记为候选假设，不得视为用户已确认需求。

`--gap-a`、`--gap-b` 可省略或重复。它们是人工核实的资源缺口，会发送给模型，必须原样出现在相应画像的 `missing` 列表。模型不能自行抹去缺口。查看 `request-preview.json` 可检查将发送的完整消息；它包含来源文本，应作为私有材料处理。

The repeatable gap flags preserve audited missing resources. The model must retain them in its profile. The preview contains the exact messages, including source text; keep it private.

联网调用示例（端点与模型名必须取自你选择的服务商；先在本机环境变量中配置密钥，不把密钥填进参数、仓库或聊天）：

Network example: supply the full endpoint and model identifier from your chosen provider. Configure credentials through a local environment variable, never a CLI literal, repository file, or chat message.

```powershell
python -m app.fusion run --packet app/.fusion-runs/demo/packet.json --endpoint "https://YOUR-PROVIDER/v1/chat/completions" --model "YOUR-MODEL" --key-env SPARK_MODEL_API_KEY --out app/.fusion-runs/demo/proposals.json
```

已部署且支持该协议的本地服务使用相同命令，例如将端点替换为 `http://127.0.0.1:11434/v1/chat/completions`，模型替换为实际已安装的模型名。本模块不安装模型，也不保证服务自身禁用了云转发；严格离线需要另行验证服务设置和断网运行。

A locally deployed compatible service uses the same command with a numeric loopback address and an installed model identifier. This module does not install models or attest that the server itself has disabled cloud routing. Strict offline operation requires separate configuration and network-disconnected verification.

`run` 明确发起一次模型请求。采用 Chat Completions JSON object 协议，不提供工具调用；远端只接受 HTTPS，本地接受数字环回地址 HTTP；拒绝 URL 内凭据、查询参数和重定向。不使用隐式代理，不自动重试收费请求。可调整 `--timeout`（1–300 秒，网络 I/O 超时）与 `--max-tokens`（256–32768，须符合具体模型限制）。Ctrl+C 取消客户端等待，不能承诺撤销服务端计算或费用。

`run` sends one request using the Chat Completions JSON-object convention. It provides no tool calls, redirects, implicit proxies, or automatic billable retries. Timeout and output token limits are configurable. Ctrl+C stops client waiting; it does not promise to cancel provider-side computation or charges.

## 材料与状态 / Evidence and state

- 目录只读；ZIP 在内存中读取，不落盘解压、不运行任何包内命令，也不跟随软链接或 Windows reparse point。
- 记录相对路径、字节数、原始字节 SHA-256、规范化文本 SHA-256、行数。证据行号以去 BOM、统一换行后的文本为准；原始文件指纹保持独立。
- UTF-8 白名单文本扩展名读取全文；二进制、图片、PDF 和不支持编码标为 `unparsed`，仅发送清单，不能宣称理解内容。
- 常见凭据/支付状态文件、`.git`、依赖目录等显式标为 `excluded`。这不是通用秘密检测器：普通源码或文档也可能含敏感内容，发送前需检查预览。
- 单包最多 256 个文件/排除项、单文件 2 MiB、总计 16 MiB。默认请求预算 160,000 字符，可显式调整；字符数不是 token 数，也不是模型上下文容量保证。超限直接失败，不静默截断。
- 引用索引目前只识别部分字面 Markdown 链接/路径，不是完整代码依赖分析。自然语言声称的远端知识库需要人工/模型识别；已核实缺口可用 gap 参数记录。
- 快照保存可读文本与其余文件的清单，**不是二进制全包备份**。原包要另行保留。准备之后文件改变，需要重新生成；旧快照保持不变。提示词/输出契约变更也会使旧请求失效，必须重新准备和查看预览。
- 每个结果固定为 `proposal_needs_review`、`executed=false`、`value_verified=false`。要求 A/B 两个画像与 A/B/C 三个方向；允许某方向 `not_recommended`，不强制编造有价值的融合。
- 检查来源哈希、父包、真实行范围、引文、缺口、五类基线与产物相对路径。引文存在只证明来源可定位，**不能自动证明语义、事实或创新正确**。
- 新脚本和模板在此阶段仅列明路径与用途，不生成/执行代码，不自动下载远端资源，不触发付费服务。

English: read-only inventory and complete supported text snapshots; unsupported assets and common sensitive paths remain explicit gaps. Limits fail closed without silent truncation. Snapshots are not full binary backups. Validation checks structure and reference integrity, not semantic truth, novelty, or usefulness. Outputs remain unexecuted, unverified proposals; no paid-service execution or remote-resource retrieval occurs.

## 模型输出 / Output contract

`contract.py` 的 `RESULT_SCHEMA` 与本地校验共用。模型输入包含该结构、带行号材料和已知缺口。

- `profiles`: A/B 的能力、`observed` 静态可见 / `declared` 来源声明 / `inferred` 推断、证据、依赖和缺失材料。
- `candidates`: A/B/C 的问题、双方贡献、新机制、工作流、待新增文件、阻塞项和方向取舍。
- `evaluation`: A 单独、B 单独、机械拼接、模型只拿候选对应的评测任务而不使用 Skill、融合五种基线，以及具体任务和成功标准。评测任务应在选定候选后冻结，不是开始探索前的必填条件。

The shared contract requires two evidence-backed capability profiles, three directions with explicit parent contributions and a new mechanism, and task-level evaluation against all five baselines. Static observation never means executed behavior.

## 验证与限制 / Validation and limits

```powershell
python -m unittest app.fusion.test_fusion app.fusion.test_directions app.fusion.test_server -v
```

既有 24 项底座和 19 项方向层测试使用合成材料和本机 HTTP 模拟服务，另有 App 服务测试：目录/ZIP 等价、全文脚本保留、路径越界/重复/ZIP 链接、资源大小、编码和排除项、上下文溢出、版本变化、已知缺口、假引用、完整命令行流程、超时、取消、429/500/重定向、工具请求、不完整或错误 JSON、输出不覆盖。真实用户源包未进入测试夹具。

The existing 24 foundation tests (plus 19 direction-layer tests and App-service tests) use synthetic packages and a local mock HTTP provider, including end-to-end CLI requests, failure modes, source integrity, bounds, and non-overwriting results. User packages are not committed as fixtures.

尚未完成：真实供应商/模型质量验收、图像/PDF 解析、大包检索、资源授权与获取、原生密钥库、持久作业队列、候选新包生成、运行沙箱、价值对照。当前不能在纯静态 HTML 中运行 Python，也没有手机端常驻后端。服务层与原生桥接应复用此模块的资料/结果契约，后续再做产品化承载。

Pending: real-provider validation, multimodal parsing, large-package retrieval, resource acquisition, native credential storage, durable jobs, new-package generation, sandboxed execution, and value evaluation. Python does not run inside the standalone HTML; mobile service/native integration remains future work.

接口依据（2026-09-20 只读核对）：[DeepSeek JSON Output](https://api-docs.deepseek.com/guides/json_mode)、[Ollama compatibility](https://docs.ollama.com/api/openai-compatibility)。实现兼容该请求形状不等于已通过这些供应商的实测。

本轮具体验证及 Windows 测试清理说明见 [VERIFICATION.md](VERIFICATION.md)。

## 2026-09-21 规则方向层 / Directional rule prior

已加入先规则、后模型的方向建议，详见 [DIRECTION-RULES.md](DIRECTION-RULES.md)。当前共 43 项 Python 测试。包 schema 更新为 v2；旧包须重新 prepare，避免沿用过期提示词/规则。模型可以采纳、调整或否决全部建议，必须保留来源、阻塞与评测计划。

The CLI now produces deterministic, evidence-linked suggestions before model inference. Packet v2 binds rule policy and model contract; old packets must be prepared again. Suggestions are review priorities, not verified fusion quality.

## 2026-09-21 App 接入 / App integration

新增 `python -m app.fusion.server --port 4178 --open`，可在 App 内完成多根关联、方向检查、请求审查、模型调用、保存导出。CLI prepare 可重复使用 `--resource-a "mount=path"` / `--resource-b "mount=path"`。详见 [v1.4.0 使用与边界](../RELEASE-v1.4.0.md)。

The App now uses the same engine and contract through a loopback-only host. Keys are memory-only, failed requests have no success fallback, and no Skill code is executed. Provider quality and task value remain unverified.
## 2026-09-24：碰撞台直接接入

主 App 的唯一入口为碰撞台。新增本机 `documents` API，把用户已选的两份正文及指纹送入既有材料审查 / 画像 / A-B-C 候选管线；缺失完整包的事实必须保留。此接口不调用模型或读取正文中引用的路径。

完整包读取、发送授权、证据校验和已冻结的模型契约不变。结果以前端可读的方向、机制、有序流程、产物和验收条件展示。参见 [完整机制与安全边界](../docs/SKILL-FUSION-2026-09-24.md)；不将本地链路测试写为真实融合效果。

## 2026-09-24 补充：先探索，再选择方向

App 的默认流程不再要求预设目标；「偏好或限制」选填。完整包 API、所选正文 API、CLI 与材料配置导入均接受省略或空白目标。后端规范化为空字符串，并将 `intent_mode` 与输入绑定：`explore` 表示没有用户目标，`focused` 表示提供了偏好或限制。预览、结果和导出保留该区别，不能通过修改模式伪造用户需求。用户仍须审查材料、确认连接检查与发送费用；没有默认授权或自动模型调用。

当前准备包 schema 为 v4，协议修订为 5；旧准备包需重新读取材料、选择上下文并审查请求，不自动迁移。旧本机服务需在当前任务结束后重启。历史 v2/v3 说明、已冻结实验包、评测任务和模型响应保留原样，本轮不重写真实融合收益结论。

## 2026-09-24 补充：文件夹与 ZIP 选择导入

碰撞台的「完整包碰撞（文件夹 / ZIP）」不依赖先选单份正文。浏览器选择的目录/ZIP、手填本机路径和已有资源映射可以混用；都进入同一只读快照、分类、完整清单、缺口、上下文选择和证据校验管线。详细使用边界见 [App 完整包入口](../README.md#2026-09-24-补充完整文件夹--zip-碰撞入口)。

新增同源且会话令牌保护的 `POST /api/packages`，接收 A/B 中至少一方的 `uploads`。目录格式为 `{kind: "directory", files: [{path: "包内相对路径", content: "base64"}]}`；已知排除路径允许 `content: null`，业务文件不允许省略正文。ZIP 格式为 `{kind: "zip", content: "base64"}`，内存读取而不落盘解压。未上传的一方沿用 `a` / `b` 本机路径；`goal`、`resources`、`known_gaps`、`max_context_chars` 与目录读取一致。会话能力 `package_uploads` 用于识别旧服务，不伪造成功回退。

上传路由请求体上限为 48 MB，仅为容纳两包 base64 编码与元数据；**不会提高模型上下文预算**。原单文件 2 MB / 单包累计 16 MB / 256 条文件记录的边界继续有效，ZIP 上传字节另限 16 MB。大小、编码、危险路径、名称冲突、损坏归档或缺入口均阻断；不执行安装脚本、测试或远端服务。`inventory`、`prepare` 等旧路由仍保持原请求体上限。文件选择与导入不授权模型发送，也不持久保存上传原包。

新增合成材料回归：`python -m unittest app.fusion.test_uploads app.fusion.test_server -v` 与 `npm --prefix app run test:fusion-ui -- packages.spec.cjs`。测试不读取用户源包、不执行包内代码，也不能替代真实融合收益验收。

## 2026-09-24 补充：冻结证据只读桥接与人工意见

`reviews.py` 只读取显式登记的历史实验，当前登记电工 × 画语 v0.1，不扫描上传目录、不接受客户端路径，也不把任意新候选登记为已实验。沿用交付物的有界文件读取、链接/重解析点拒绝与 ZIP 校验；校验六题七组、协议、原题、原回答、会话元信息、逐组提供材料、模型审阅输入/输出以及来源窗口的交叉指纹。融合组的逐文件哈希必须匹配可下载 ZIP。哈希仅约束内容一致性，不证明作者身份、评分语义或真实执行。

会话能力新增 `evidence_reviews`，以下同源会话令牌保护的 POST 接口沿用 128 KiB 请求上限：

| 路由 | 请求 / 返回 |
| --- | --- |
| `/api/reviews` | 仅 `{}`；返回经核对的实验摘要、六题索引、包与报告指纹，不返回全部原始回答 |
| `/api/reviews/task` | `id`、`task`、`evidence_sha256`；重新校验后返回该题七份原始回答、原模型判据、评分规则和来源窗口 |
| `/api/reviews/note` | 同上及 `left`、`right`、`decision`、`reason`、`quote_left`、`quote_right`、`confirmed`；仅返回独立意见对象，不写原实验 |

`decision` 限 `agree_with_model` / `disagree_with_model` / `needs_more_evidence`；理由 1–6000 字，两侧引文各 1–2000 字且须连续存在于各自原回答中，两份回答须同题不同组，`confirmed` 须显式为 `true`。报告指纹过期、来源缺失/不一致、未知字段或引用不符均拒绝。页面只在用户操作后读取，没有模型调用、代码执行或自动重试。

返回 `schema_version: 1`、`type: fusion-review-note`，包含产物/协议/报告/回答指纹与用户意见；`scope: one_task_two_answers`、`reviewer_type: user_entered_not_identity_verified`、`human_acceptance: false`、`value_verified: false`。时间戳和字段校验不是数字签名或身份认证。前端仅在明确操作时保存进本机成品库或导出；局部意见不能覆盖模型原记录或升级整批验收状态。来源窗口是全局审阅材料，不代表每个实验组都收到；读取清单为会话自述而非执行审计。

工程回归使用 `test_reviews.py` 和 `tests/fusion/reviews.spec.cjs` 的纯合成实验，含篡改、旧指纹、精确引文、用户确认、来源范围、惰性读取、错误/断网、持久保存、XSS 与手机展示检查；合成测试不是新的真实模型实验。没有自动构建、运行沙箱或产品收益验收的新声明。
