# v1.2.1 测试记录 / Test evidence

2026-09-20，AI--boom 主 App。环境：Windows，Node 24.15.0，Python 3.13.5，Pillow 12.3.0，Edge 153.0.4234.48，Playwright 1.63.0（锁定开发依赖）。

## 可复现命令 / Reproduce

在仓库根目录 / From the repository root:

```sh
node --test app/runtime.test.cjs app/app.test.cjs app/storage.test.cjs
python -m pip install Pillow==12.3.0
python app/build.py --reuse-seed
python app/verify_build.py
```

`--reuse-seed` 使用随附快照，不读取或刷新工作区私有资料源。构建结果包含 `storage.js`。无参数构建继续保留原有刷新资料的行为。

The snapshot build does not read or refresh private source material; it includes the storage module. The original no-argument build still refreshes available workspace sources.

在 app 目录 / From `app`:

```sh
npm ci --ignore-scripts --registry=https://registry.npmjs.org
npx playwright install chromium
npm run test:ui
```

Windows 已安装 Edge 时可用 / With installed Edge on Windows:

```powershell
$env:SPARK_BROWSER_CHANNEL='msedge'
npm run test:ui
```

运行测试需要开发依赖；用户运行已构建 App 不需要 Node、npm、Pillow 或 Docker。 / Development dependencies are for testing/building; users do not need them to run the built app.

## 结果 / Results

| 范围 / Scope | 本地结果 / Local result | 关键行为 / Behavior |
| --- | --- | --- |
| Node：运行时、DOM 适配、存储 / Runtime, DOM adapter, storage | 33/33 | 损坏 JSON/版本、不可读存储、备份引用、配额失败、过期写入、音频与取消 / Recovery, validation, persistence and lifecycle |
| Edge 浏览器 / Browser | 11/11 | 恢复预览、取消/失败、冷开断网编辑、更新保护、移动与焦点 / Restore, offline editing, update protection, mobile and focus |
| 构建 / Build | 通过 / Pass | 内嵌资源、无外部资源链接、缓存摘要 / Embedded resources and cache digest |
| CI | 见对应提交 / See publishing commit | Windows/Linux 核心与构建；Linux Chromium 浏览器 / Independent app pipeline |

使用旧实现时，损坏存储回归先失败，证明普通偏好写入会覆盖原始字符串。首次浏览器回归发现页面 `data-theme` 被当成按钮的点击误写，以及首次缓存接管后后续更新事件被忽略。新建资料的焦点测试用受控延迟先复现失败，再修正同步聚焦。这些不是通过删掉失败断言来解决的。

The damaged-storage regression failed before the fix. Browser testing exposed unintended theme writes and a later-update lifecycle bug. A controlled delayed-focus regression also failed before synchronous focus was implemented. The behavior assertions remain in the suite.

浏览器测试服务器仅监听本机，替换 seed 为合成资料；单文件用真实构建 HTML 替换其中 seed 后验证。没有读取用户浏览器配置，截图不含真实工作区内容。网络检查只统计 HTTP(S)/WebSocket 外部请求，不把浏览器自带下载面板误计为外网。

The loopback fixture replaces the seed with synthetic data, including in the real built standalone HTML. No personal browser profile is used. External-network assertions inspect network protocols rather than browser-internal download UI.

## 截图 / Screenshots

![移动端恢复保护 / Mobile recovery](screenshots/recovery-mobile.png)

![移动端恢复确认 / Mobile restore preview](screenshots/restore-preview-mobile.png)

## 验证限制 / Limits

- 390px 是浏览器视口，未替代 iOS/Android 真机。 / A 390px viewport is not a physical-device test.
- 浏览器断网测试使用已缓存的 PWA；首次安装没有缓存时不能靠此结论保证离线打开。 / Cached cold reopen is distinct from first installation.
- 模拟配额与文件读取失败验证应用处理；不模拟所有浏览器驱逐、断电或磁盘故障。 / Injected failures do not cover all eviction, power or disk failures.
- 多窗口测试验证过期快照被拒绝，LocalStorage 方案不承诺跨进程事务锁。 / Stale-write detection is not a cross-process database transaction.
- 只保留最近一次恢复前快照；浏览器清除站点数据可同时删除它与主数据。 / Browser data clearing may remove both current and previous data.
- 没有宣称性能、完整无障碍、原生安装或语义组合已验证。 / No performance, full accessibility, native installation or semantic-composition claim.

[发布说明 / Release](../RELEASE-v1.2.1.md)
