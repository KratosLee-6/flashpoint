# Jev 预读筛选子代理

这是主产品内可由主代理调用的**专职 CLI 工作节点**，不是把 Jev 加入 Codex 内置通用聊天 / 编程模型列表，也不是新的 Skill 融合主模型。主入口为 `python -m app.fusion preread-agent`，实现位于 [jev_agent.py](jev_agent.py)。

## 职责与边界

- 输入已审查的能力卡、可空的任务偏好；根据固定候选作结构化选择。当前不从目录自动生成能力卡。
- 官方服务端固定为 `https://api.typesafe.ai`，推理使用 `/v1/systemone` 的原生 `Choice` 接口，固定模型 `jev-1.13.0`；不用通用 `chat/completions` 猜兼容性。
- 返回 `suggestion_needs_review`，始终保持 `requires_main_agent_review=true`、`preserve_all_materials=true`、`automatic_filtering=false`、`executed=false`、`value_verified=false`。
- 空目标且只有两份 Skill 时保留 `explore` 候选，不强迫用户先编一个融合目标。即使返回置信度为 1，也不会自动验收或删除材料。
- 没有 shell、文件执行、联网工具规划或新包构建权限；`source` 只是来源标记，不会被自动解引用读取。
- 当前接入点是主产品 CLI，不是新增前端开关、后台常驻服务、插件发布或分布式代理调度器。

## 本机凭据

`configure` 只把用户指定的**密钥文件路径**保存到已被 Git 忽略的 `app/.fusion-runs/jev-agent.local.json`，不复制密钥值、不写入前端、浏览器存储或结果回执。每次调用从原文件读取，因此更换原文件中的有效密钥不需要重新复制到仓库。

```powershell
python -m app.fusion preread-agent configure --key-file "C:\PRIVATE\JEV.txt"
python -m app.fusion preread-agent probe --out app/.fusion-runs/jev-probe-NEW.json
```

`probe` 只请求模型列表，检查鉴权，不发送能力卡、不发起模型推理，也不证明固定版本的推理能力已验收。已有配置 / 回执拒绝覆盖；如需切换密钥路径，用新的 `--config` 文件并在后续命令显式指定，不自动改写旧记录。

HTTP 401、其他 HTTP 错误、超时、异常 JSON 或模型漂移均明确阻断；错误响应正文不回显，没有自动重试、端点降级或其他模型兜底。密钥只进入官方请求的 Authorization 头；若待发送材料或响应含该密钥，拒绝继续。HTTPS 校验保持启用，禁止 HTTP 重定向，不采用环境代理。

## 可审查的两步调用

先准备一个本机任务文件，结构如下。材料必须由用户或主代理有权读取并同意发送；不要放凭据。输入最多 8 张卡、任务 6000 字符，序列化请求超过 24000 字节时明确拒绝，不截断。

```json
{
  "user_request": "",
  "catalog": [
    {"id": "electric", "description": "合成教学：依据题干和标准答案解释电路错因。", "source": "synthetic/electric/SKILL.md"},
    {"id": "visual", "description": "合成视觉表达：把已确认的知识制作成 SVG 示意图。", "source": "synthetic/visual/SKILL.md"}
  ]
}
```

```powershell
python -m app.fusion preread-agent preview --task app/.fusion-runs/task.json --out app/.fusion-runs/jev-preview-NEW.json
python -m app.fusion preread-agent run --preview app/.fusion-runs/jev-preview-NEW.json --confirm-sha256 "REVIEWED_REQUEST_SHA256" --out app/.fusion-runs/jev-result-NEW.json
```

`preview` 不读取密钥、不联网，输出完整发送正文与指纹。`run` 校验官方端点、固定模型、候选契约和确认指纹后才允许发送；正文及候选顺序改变都会使确认失效。输出只是一份建议，调用方必须保留完整清单与人工审查，不可把建议偷偷转成自动排除规则。

## 接线回执：2026-09-24

用户授权后已配置本机文件引用，并分别用直接连接检查与正式 CLI 子代理检查鉴权，两次官方 `GET /v1/models` 都返回 **HTTP 401**。正式检查记录时间为 **2026-09-24 21:17:34（Asia/Shanghai）**。

因此当前是 **CLI 已接线、在线鉴权阻断**，不是在线可用。没有发起 Jev 推理请求，没有发送真实 Skill 或合成测试材料，没有 Jev 筛选成绩，未把先前缺凭据的历史结果改成成功。401 只能证明该请求未被接受，不推断具体账户或密钥失效原因。

本机脱敏回执在 `app/.test-workspace/jev-20260924/worker-probe.json`。该目录与配置引用均被 Git 忽略；原密钥文件未改写。请在原文件中更新经 TypeSafe 官方账户确认可用的密钥，再用新的回执路径检查；不要把密钥贴进聊天、命令行参数或仓库。

19 项新增子代理单元测试覆盖凭据不落盘、无重定向、401 无重试、发送指纹、预算阻断、无目标探索、响应白名单及高置信度不自动晋级。其模拟响应只验证程序，不算真实模型结果。后续实测复用 [原冻结样例](evaluations/preread-zh-v1.json)，原 [规则 / 本地模型结果](../docs/PREREAD-2026-09-24.md) 保持不变。

### 本轮工程复核

- Node 回归：44/44 通过；`verify_build.py` 通过，缓存指纹仍为 `b09dc8586ba6c865`，未变更前端资产。
- 完整 Python 回归：172 项，170 通过、2 项实际 Windows 符号链接权限测试跳过。
- 首次完整运行中，两项既有 HTTP 边界测试出现 `WinError 10053` 连接中断；没有修改服务器、测试断言或放宽门槛。两项定向复测通过，随后相同代码完整复跑得到上述通过结果。首次失败与复测日志都保留在本机忽略目录。
- 主 CLI 的真实子进程已成功生成空目标、双 Skill 的完整请求预览；该步骤不读取密钥、不联网。原预读协议与旧执行器指纹保持不变。
- 检查本轮代码 / 文档范围，未发现实际密钥值；配置引用已确认被 Git 忽略。
- CI 命令已加入两组预读测试，但本轮尚未提交推送，没有新 CI 回执；未重新运行浏览器回归，不冒称 Jev 在线能力验收。

官方接口依据：[快速开始](https://docs.typesafe.ai/introduction/quickstart)、[API 参考](https://docs.typesafe.ai/api)、[模型版本说明](https://docs.typesafe.ai/models)。
