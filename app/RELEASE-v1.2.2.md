# v1.2.2 · 三页体验与状态统一 / Screen and state consistency

日期 / Date: 2026-09-20。归属 / Owner: AI--boom 完整产品。DSH 插件未改动。

首页、成品库与碰撞台现在共享冰白/蓝色界面、柔和高光、圆角和操作尺寸。资料可用原生按钮打开，收藏是独立可切换控件；筛选后保留焦点，无结果时可以一键清除筛选。碰撞台增加三步进度，并在运行、取消和结束时维持可用的键盘焦点。

Home, library and collision now share a restrained blue-and-white surface system. Native card buttons, independent favorites, persistent control focus, empty-search recovery and explicit collision progress make state changes usable with a keyboard.

## 交付 / Delivery

- [单文件离线 App](闪光点-离线版.html) · [Windows 启动脚本](启动闪光点.cmd)
- [设计规格](DESIGN-SPEC.md) · [测试与截图](docs/TESTING-v1.2.2.md)
- 单文件 SHA-256: `0264d53bcb11b52c833735116b116edf6f68ec90ec12d087659fb21b4654188b`
- 缓存摘要 / Cache digest: `f242fb574f380642`
- `--reuse-seed` 保留原有 1,154 条内置资料，不扫描新的工作区私有内容。截图仅使用合成资料。

## 验证 / Verification

33 项 Node 测试、24 项本地 Edge 浏览器场景通过，离线构建内嵌资产与缓存摘要检查通过。包括原有 11 项恢复/离线/更新场景，以及新增 13 项响应式、键盘、取消、低动效、关键对比度和性能采样场景。

33 Node tests and 24 local Edge scenarios passed, including the existing 11 recovery/offline/update cases. The standalone asset and cache digest checks passed. Performance collection is diagnostic: a passing scenario does not certify the performance budget.

## 未关闭的出口 / Open gates

- 一次合成数据采样中导航至第二帧 p95 为约 34ms，碰撞出现一次 55ms 长任务；超过原计划 50ms 预算。保留原始数据，下一轮分析调用栈并覆盖完整资料量。
- 200% 为 CSS 内容放大，并有独立视口重排检查；浏览器菜单缩放与 iOS/Android 真机尚未验收。
- 本轮不引入新动画依赖，沿用可取消的有限动效；没有声称复制苹果素材或完成全面 VI 重塑。
- 碰撞仍为“本地资料 + 能力方向”的规则演示，尚未分析或执行两个真实 Skill。
- 尚无 Windows、Android、iOS 原生安装包，TypeScript/React/Tauri/SQLite 迁移尚未交付。

A local sample missed the long-task budget. Physical devices, browser-menu zoom, full-volume performance, real dual-Skill contracts and native packages remain separate pending gates.

升级前导出备份。保留同一浏览器、同一来源地址使用；单文件路径变化或换浏览器不代表资料自动迁移。PWA 检测更新后通过显式按钮应用，编辑或恢复确认期间继续保护草稿。回退时使用旧源码构建并通过明确的备份导入恢复，不直接覆写浏览器存储。

Export a backup before upgrading; keep a stable browser origin. Explicit update application and protected restore remain available. Use reviewed backup restoration for rollback.
