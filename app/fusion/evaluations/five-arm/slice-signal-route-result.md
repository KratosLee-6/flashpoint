# round-3a 单切片五臂冒烟结果（2026-10-28）

## 范围

- 候选：`five-arm-source-deepseek.json` 的 B 向「可追溯的信号审计路由」方向。
- 切片：只验证事件证据/哈希门禁，不代表完整 Skill 组合或整包收益。
- 产物契约：单文件 `signal_audit.py`，入口 `evaluate_events(events)`。
- 输入：`slice-signal-route-input.json`，包含正确哈希 VERIFIED、缺失哈希 VERIFIED、错误哈希 VERIFIED、显式 UNVERIFIED 四条事件。
- 唯一行为判据：正确 VERIFIED 恰好 1 条进入排序；其余 3 条阻断；输出 `rankable_count=1`、`blocked_count=3`。
- Grader：`slice-signal-route-grader.py`，本地冻结，task / grader SHA 均记录于本轮目录。

## 预验证

- MiniMax-M3.1-Flash 最小 JSON 探针：HTTP 200，1.22 秒，响应 11 字符；未发送 Skill 材料。
- 本地固定判分器对无实现的空包以 exit 1 失败。
- 本地参考实现针对固定样例 5/5 PASS。
- `python -m unittest app.fusion.test_providers tools.test-five-arm`：61/61 PASS。
- `git diff --check`：通过。

## 五臂结果

| 臂 | 结果 | 调用数 | 耗时 |
|---|---|---:|---:|
| A_only | `no_files`，未生成产物 | 6 | 385.2s |
| B_only | `no_files`，未生成产物 | 6 | 370.9s |
| concatenation | `no_files`，未生成产物 | 6 | 470.3s |
| model_only | `no_files`，未生成产物 | 6 | 470.8s |
| fusion | `no_files`，未生成产物 | 6 | 446.4s |

结论：没有生成任何可评分文件。这些结果**不是 grader 得 0 分**，也不能据此比较材料形态或融合价值。`value_verified` 保持 False。本轮未推送公开仓库。

## 诊断限制

当前 `run_once` 对最终无文件只留 `outcome=no_files`、调用数和耗时；未把 `generate_files` 的 block history、finish reason、截断标记及错误类别写入 arm 记录。因此事后不能从本轮存档判定是空响应、结构解析失败、截断还是其他生成问题。不要把根因归给某一种传输方式。

## 单臂 32768 smoke（2026-10-29）

- 同一 slice、同一 manifest、同一 JSON 承载、同一 MiniMax-M3.1-Flash 配置，`max_tokens=32768`，第一次单文件生成成功：1 次调用，`finish_reason=stop`，`truncated=false`，响应 11,561 字符。
- 固定 grader 初次发现 `verify_output` 不在模型生成的证据源白名单中，正确 VERIFIED 事件被阻断；将该明确接口契约反馈后，固定 grader 5/5 PASS，行为结果 `rankable_count=1`、`blocked_count=3`。
- 第二次完全相同配置复测发生 `TimeoutError（读取超时）`，没有生成文件，也没有写入重复实验产物目录。
- **结论**：切片+JSON+32768 已证明“单次可以生成并通过行为验收”，但重复性仍不足（1 次成功、1 次超时）。MiniMax 当前执行载体有长尾，不进入五臂；下一步应先换已验证稳定的模型/端点或等待服务状态，再做重复性与有限比较。

## DeepSeek v4-pro 两次单臂 smoke（2026-10-30）

- 第一次：1 次调用，72.93 秒，3,264 响应字符，`finish=stop`，固定 grader 5/5 PASS。
- 第二次：1 次调用，105.19 秒，3,455 响应字符，`finish=stop`；生成实现首次使用了不存在的 `hashlib.compare_digest`，固定 grader 发现行为失败。由于 DeepSeek key 在修复调用时返回 401，未继续调用模型；对该本地实验副本做了确定性补丁改为 `hmac.compare_digest`，固定 grader 随后 5/5 PASS。该补丁不代表模型原始产物已直接通过。
- 结论：DeepSeek v4-pro 在单文件切片生成上延迟稳定、未出现 MiniMax 的超时；但仍存在 API 细节错误，需要确定性 grader + 定点修复层。

## DeepSeek 有限五臂 n=1（2026-10-30）

| 臂 | 生成 | selftest | grader score | 耗时 | 调用 |
|---|---|---:|---:|---:|---:|
| A_only | 完成 | 0 | 0.0（3 FAIL） | 209.6s | 2 |
| B_only | 完成 | 1 | **1.0** | 206.2s | 2 |
| concatenation | 完成 | 1 | 0.0（3 FAIL） | 164.1s | 2 |
| model_only | 完成 | 0 | **1.0** | 233.8s | 2 |
| fusion | 完成 | 1 | **1.0** | 209.5s | 2 |

- 五臂全部成功落盘，未发生 `no_files`、截断或传输解析失败；固定 grader 对 B_only、model_only、fusion 判定通过，对 A_only、concatenation 判定失败。
- **解释边界**：这是一个 n=1、单文件切片结果，不是完整 Skill 融合价值证明；不能从 `fusion=1.0` 推出整包 fusion 优于基线。model_only 同样得分 1.0，说明该切片可能过窄或行为可由模型直接实现，区分度不足。
- 下一步不是扩大 n=5，而是增加第二个独立切片或收紧切片的父包来源约束，确保任务真正需要 A/B 的互补能力；然后再做有限重复比较。

## 下一步

在任何复跑前，为 `no_files` 增加脱敏诊断字段：每个 block 的尝试数、完成原因、截断布尔值、解析错误类别和输出字符数；不保存或打印 API key、原始完整响应或可能含敏感材料的正文。只有同一 slice 至少重复成功，才考虑完整五臂重跑。
