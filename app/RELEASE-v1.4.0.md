# v1.4.0 · App 模型融合接入 / App model-fusion integration

2026-09-21。AI--boom 主产品版本；与 DSH Spark 插件版本及验收独立。

Full-product release, independent of the public DSH Spark plugin. This release connects the existing rules/model foundation to the App UI. It does not certify real-model quality or runnable fused Skills.

## 已接入的操作闭环 / Delivered flow

启动本机服务 → App「模型融合」→ 输入 A/B 目录或 ZIP → 显式关联共享文件/目录 → 填写目标、缺口和字符预算 → 本地规则方向 → 检查完整请求 → 配置端点与模型并确认发送 → 查看 A/B/C 方案 → 保存到成品库或导出 JSON。

Launch the loopback service, provide complete inputs and explicit resource mounts, inspect deterministic directions and the exact model messages, configure a provider, authorize that request, review proposals, and save/export them. Keys are never persisted by the App.

## 启动 / Launch

需要 Python 3.11+；运行服务只用标准库，不需要 Node、Docker 或安装 Python 第三方包。Node 与 Playwright 仅用于开发测试，Pillow 用于重建图标。

双击 `app/启动闪光点.cmd`，浏览器将打开 `http://127.0.0.1:4178/app/`。保持启动终端运行。也可从仓库根执行：

```powershell
python -m app.fusion.server --port 4178 --open
```

Python 3.11+ is required. The runtime uses only the standard library. Keep the local service running. The server binds to numeric loopback, exposes only allowlisted App assets, and checks origin plus a per-launch token for API operations. It is a single-user local host, not a public multi-user deployment server.

双击单文件离线 HTML 仍可浏览、管理原有资料；模型融合需要本机服务。已有本机兼容模型可填数字回环 HTTP 端点；远端服务使用完整 HTTPS `/chat/completions` 地址。端点与模型名由实际供应商配置决定，未内置默认收费服务或演示回退。

The standalone HTML retains offline library functionality. Fusion needs the local host plus a configured compatible model. No paid provider is selected automatically, and provider failures never turn into synthetic success results.

## 关联资源 / Associated resources

在 A 或 B 的关联资源框逐行填写：

```text
prompts-data.js = C:\Project\prompts-data.js
lib/ppt-generator.js = C:\Project\lib\ppt-generator.js
parent-skill = C:\Project\skill-parent
```

左边是模型所见的包内逻辑路径，右边是本机文件或目录。目录递归读取，文件单独读取；不会隐式遍历父目录或同级目录。重名、路径越界、链接/重解析点、过大资源会被拒绝，敏感排除项不会作为正文发送。图片/PDF 等当前只发送清单，仍显示为未解析。

Each mount explicitly maps a package-relative path to a local file/directory. Combined manifests retain per-file hashes and evidence line numbers. Static reading does not prove dependency closure or execution. Markdown and relative JavaScript literal references receive best-effort presence checks; this is not a complete dependency resolver.

CLI 同样支持重复的 `--resource-a "mount=path"` / `--resource-b "mount=path"`。改变关联资源后需要重新准备和检查请求。

## 输入预算 / Input budget

默认 160,000 字符，允许显式设置 1,000–1,000,000。预算针对完整消息，不静默截断。字符不是 token；提高本机预算不保证所选模型能接收。当前没有大包检索、自动摘要或第三方库自动剔除。

真实目录的本地检查纳入电工 9 项、画语及关联资源 20 项。包含压缩第三方库时完整请求达到 797,622 字符，因此默认预算正确阻断；显式提高预算后仅在本地生成快照，未调用外部模型。不要把这次材料清点当成已验证融合收益。

The real-source inventory reached 797,622 request characters when bundled third-party libraries were included. The default budget correctly blocked it. A larger explicit local budget produced a snapshot without any provider call. Prefer reviewing exact functional-source mounts and retain any omitted dependency gaps; no automatic truncation occurs.

## 状态与保存 / State and persistence

> 以下是 2026-09-21 发布时的边界；2026-09-24 的本地迭代新增同标签页刷新恢复，见[增量说明](docs/UPDATE-2026-09-24.md)。未保存的表单仍不恢复，服务重启仍不保留任务；旧版本发布与 CI 记录不变。

- 重复发送受前后端状态约束；请求不自动重试。改变材料会撤销旧预览，改变模型配置会撤销发送勾选。
- 导航切换保留本页任务状态；停止等待会丢弃迟到结果，但不能撤回已发送内容或保证停止供应商计费。底层请求结束前不能启动下一次请求。
- 密钥仅驻留当前页面/请求内存。App 不写入 localStorage、导出方案或服务器日志；这不代表操作系统级安全密钥库。
- 方案保存到现有浏览器资料库，原有备份/恢复功能继续适用。保存失败保留当前方案并允许重试或导出。
- 未保存的表单和任务属于内存状态；刷新页面或重启服务会丢失客户端未保存的工作，不是持久任务队列。保存方案后再关闭页面。
- 结果明确标为待验证，不执行源包，也不自动构建新 Skill。规则无法证明语义，模型输出仍需任务验收。

Navigation retains the in-page job. Refresh/restart durability, a secure credential vault, candidate-package construction, sandboxed execution, native packaging, and task-level value validation remain future gates. Cancellation is result abandonment, not guaranteed provider-side abort.

## 验证 / Validation

```powershell
python -m unittest app.fusion.test_fusion app.fusion.test_directions app.fusion.test_server -v
node --test app/runtime.test.cjs app/app.test.cjs app/storage.test.cjs app/skills.test.cjs
python app/build.py --reuse-seed
python app/verify_build.py
npm --prefix app run test:ui
npm --prefix app run test:fusion-ui
```

浏览器融合测试使用真实 App 和生产本机 API，但模型是本机模拟服务，源包和截图全部为合成内容。覆盖材料关联、预览与发送、保存导出、旧请求失效、取消与导航、供应商失败、假引用、移动布局、服务断开、保存失败恢复。通过这些测试不代表真实供应商或融合价值已获验收。

[App 接入架构](../03_技术架构/diagrams/app-fusion.html) · [本轮目标与验收](../05_建设规划/30-App融合接入目标与验收.md)


## Windows 启动修复 / Launcher fix (2026-09-21)

修正批处理换行与中文脚本名解析兼容问题。启动失败现在会保留窗口显示原因；重复启动会复用已有 App，不相关的端口占用会明确报告。仍可双击原来的启动文件。诊断方式（在仓库根执行，不打开浏览器）：

```powershell
& '.\app\启动闪光点.cmd' -Check -NoOpen
```

如默认端口被其他服务占用，可使用 `-Port 4180`；不同端口是不同的浏览器存储来源，旧资料仍在原端口，迁移前先导出备份。

The Windows batch entry now uses CRLF and ASCII commands, reports failures visibly, and reuses an existing local App. A different port has a different browser-storage origin; export a backup before moving your workspace. Details: [launcher repair record](../06_开发日志/2026-09-21-Windows启动修复.md).

## 审计修订 / Audit revision (2026-09-21)

按 Matt Pocock 双轴审查修复：目录枚举失败明确阻断；主包与挂载资源统一检查祖先链接；保留重绘时的焦点、选区和证据展开状态；发送前生成请求编号，回执丢失时查询原任务，同编号不重复调用模型。详见[完整审计记录](docs/AUDIT-2026-09-21.md)。

English: fail closed on unreadable subtrees, validate primary-path ancestry, retain keyboard/evidence context, and recover lost run acknowledgements with client request IDs. Real-provider quality and persistent jobs remain separate gates.

**功能与界面更新 / Features and UI:** [本轮功能说明、四张真实界面截图与新增测试](docs/UPDATE-2026-09-21.md)。截图全部来自合成测试，无真实模型效果声明。
