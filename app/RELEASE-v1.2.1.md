# 闪光点 v1.2.1 · 数据保护与离线恢复

2026-09-20。归属：AI--boom 独立主 App。本次完成最高优先级的数据安全与恢复迭代；不是 DSH 插件发布，也不是原生安装包。

## 行为变化

- 本地数据损坏、版本不兼容或存储不可读时进入恢复保护界面，暂停普通写入。可以导出原始文本、重试读取或选择有效备份，不再把初始数据静默写回覆盖原始存储。
- 导入备份先显示文件名、数据版本、资料数、操作记录数和替换影响。必须勾选确认，再执行恢复；取消、校验失败和读取失败都不修改主存储。
- 替换前先保留一份原始快照；快照写入失败则拒绝替换。主数据写入失败时原数据仍在。快照可以在设置页导出：合法旧数据输出标准备份，损坏旧数据输出原始文本。仅保留最近一次替换前快照，不是无限版本历史。
- 恢复确认前若另一窗口更新资料，拒绝过期覆盖并提示重新预览。打开编辑窗口时保留当前草稿，关闭后再同步。此处是乐观冲突检测，不宣称跨进程事务锁或数据库级并发保证。
- 恢复已提交后，即使界面刷新失败，也提示数据已恢复。普通编辑保存失败保留草稿供重试。
- 点击委托仅匹配实际主题按钮，避免正文、输入框、恢复确认框的点击被页面主题属性误判为保存。编辑器改为打开时同步聚焦，移除可能抢走正文焦点的延迟回调。
- 更新提示独立展示，在窄屏也可见。编辑、预览或碰撞未结束时不主动刷新；其他窗口激活新版本后，本页保留草稿并由用户重新打开。首次缓存接管后，后续更新仍可正确提示。
- 新增主 App 专属 Playwright 测试与 GitHub CI。测试服务器只使用合成 seed，截图与测试产物不含用户资料。

## 验证

本地环境：Windows、Node.js 24.15.0、Python 3.13.5、Pillow 12.3.0、Microsoft Edge 153.0.4234.48。

- 33 项 Node 回归通过，覆盖原音频/碰撞、数据保护、校验、备份与写入边界。
- 11 项真实浏览器场景通过，覆盖恢复确认、读取与配额失败、多窗口冲突、缓存 PWA 断网冷开及搜索/新建/保存/导出/恢复、单文件离线恢复、更新保留草稿、缓存安装失败、移动布局和迟到焦点。
- JavaScript 语法检查、Python 构建、资源内嵌和缓存摘要检查通过。
- 新 CI 在 Windows/Linux 验证核心与构建，在 Linux Chromium 验证浏览器流程。远端结果以本次发布提交对应的 Actions 记录为准，不用旧插件 CI 替代。

完整复现与证据见 [测试记录](docs/TESTING-v1.2.1.md)。

## 产物与升级

当前源码配套 [单文件离线版](闪光点-离线版.html)；也可运行 [Windows 启动脚本](启动闪光点.cmd) 保持固定的本地地址。

本机产物 SHA-256：`572f0a8514185131f6673dc7f59dfae42d4c5f5b4db10bf4611173df0fb9bbe7`。缓存摘要：`3bf93e342f746b77`。摘要由 `python app/verify_build.py` 生成；不同平台检出换行可能产生不同构建摘要，以该平台输出为准。

主数据仍为 schema v1、`sparkroom-state-v1`，增加独立恢复快照键，没有进行 SQLite 或框架迁移。升级前导出备份，关闭旧版标签，再使用新文件或本地服务。老页面在载入新脚本之前不具备本次保护；不要在发现数据损坏后继续操作旧版。回退代码前保留当前备份，回退不需要清空主存储。

首次安装 PWA 需要成功缓存；已有缓存后才验证了断网冷开。浏览器清除站点数据可能同时移除主数据与恢复快照，重要备份应保存为浏览器之外的文件。存储空间不足时恢复会停止，释放空间后可重试；本轮没有绕过配额，也不保证任意大小的备份都能写入浏览器。

## 边界与下一节点

本次没有 iOS/Android 真机、Safari/Firefox、完整无障碍审计或跨设备帧率基准。单文件的持久化仍取决于浏览器对文件地址的处理。Windows/Android/iOS 原生包、真实双 Skill 组合、SQLite 迁移与真实重测接入仍是后续节点。

下一优先级是 UI/VI 与组件状态统一；双 Skill 输入/来源契约可在数据安全基线之上开始设计，插件与主 App 仍各自维护实现和验收。

## English release notes

This is the standalone AI--boom app v1.2.1. Invalid/unreadable local data now opens a protected recovery state instead of silently falling back and overwriting storage. Backup restoration requires review and explicit confirmation, saves the previous raw value first, rejects stale previews, and keeps existing data on validation/read/quota failures. A completed restore remains successful even if rendering fails. The latest pre-replacement snapshot can be exported; this is one snapshot, not unlimited history.

The release also narrows delegated theme clicks to real controls, removes delayed editor focus theft, and protects drafts during service-worker updates. Local evidence: 33 Node regressions and 11 Edge browser scenarios, including cached offline cold reopen, editing, backup restore, standalone-file use, failed cache installation and mobile layout. The app has its own CI, independent of the DSH plugin.

The existing schema/key remain compatible. Export a backup and close old tabs before upgrading. Clearing browser site data may remove both current and previous snapshots; keep important exports outside the browser. Native packages, mobile-device testing, framework/SQLite migration and real two-Skill composition are not included.
