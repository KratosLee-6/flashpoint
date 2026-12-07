# 本轮验证 / Verification — 2026-09-20–21

此记录适用于 `app/fusion` CLI 底座与既有 App 回归，不是语义融合价值验收。测试不包含用户知识正文，不调用真实推理或付费资源。

This record covers the CLI foundation and existing App regressions, not semantic synthesis quality. Tests use synthetic data and a loopback mock provider only.

| 范围 / Scope | 命令 / Command | 本机结果 / Local result |
| --- | --- | --- |
| 新增底层 | `python -m unittest app.fusion.test_fusion -v` | 24 tests passed |
| 既有核心 | `node --test app/runtime.test.cjs app/app.test.cjs app/storage.test.cjs app/skills.test.cjs` | 44 tests passed |
| 离线构建 | `python app/build.py --reuse-seed`；`python app/verify_build.py` | passed；沿用原 seed |
| 浏览器 | `SPARK_BROWSER_CHANNEL=msedge`；`npm --prefix app run test:ui` | 32 passed，最终退出 0 |
| 真实包只读清点 | `prepare` + `preview`，含两个已知正文缺口 | 四个文件全文入快照；请求预览 41,104 字符，未发送 |
| 文档与变更 | 相对链接检查；`git diff --check` | passed |

Windows 浏览器测试的 32 个场景通过后，测试服务器清理阶段挂起。核实具体服务器进程后停止该测试进程，测试命令正常退出并报告 `32 passed (8.3m)`。这不是本轮浏览器业务场景失败，但本机自动退出能力仍有环境限制；没有把清理挂起写作零问题运行。测试自动覆盖的历史截图/性能记录已恢复，本轮没有 UI 改动，不重写历史视觉证据。

The Windows browser teardown hung after all scenarios passed. The identified test server was terminated, allowing the runner to exit successfully. This local cleanup limitation is recorded explicitly. Historical screenshots/performance records were restored; no UI changes were made.

首次直接运行构建验证发现缓存摘要与本机资源字节不一致。使用既有构建器重新生成后通过；单文件 HTML 的 SHA-256 仍为 `c6a19897021827d6631f987d332c9feb0ea396fd3d75280fc8106667b83a0652`。仅重新生成 Service Worker 资源摘要，本轮没有变更既有 App JS/CSS。

The initial cache-digest check failed against local asset bytes. Rebuilding with the existing builder resolved it; the standalone HTML hash remained unchanged. The generated Service Worker digest was refreshed.

**不能由这些测试推导 / These tests do not establish:**

- 真实 DeepSeek/Ollama 或其他供应商已通过集成验收；
- 模型已完整理解电工/画语的远端知识；
- 新 Skill 已生成、执行或在价值对照中胜出；
- GUI、手机端、原生安装包或 Docker 部署已交付。

后续真实模型必须针对实际输入完成画像核查、缺口审阅和四基线任务对照；请求成功和引用合法本身均不代表融合有效。
