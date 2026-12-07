# v1.3.0 测试记录 / Test evidence

2026-09-20 · Windows / Edge 153.0.4234.48 · Node 24.15.0 · Python 3.13.5 · Playwright 1.63.0。

## 已执行 / Executed

| 范围 | 结果 |
| --- | --- |
| 既有事件、音频、碰撞控制器、备份恢复逻辑 | 33/33 PASS |
| 新 Skill 核心：UTF-8 SHA-256、填充边界、中英文标题、原文行号、代码块忽略、改变输入改变结果、缺失声明、手动补充、同内容拒绝、大小限制、指纹及双来源校验 | 11/11 PASS |
| 三页三种视口、键盘/焦点、取消、低动效、深色、CSS 200% 放大、关键对比度和诊断采样 | 13/13 PASS |
| 既有损坏存储、恢复预览、配额、跨标签、离线冷开、编辑保存、缓存升级和草稿保护 | 11/11 PASS |
| 新 Skill 浏览器流程：导入两份文件、候选衔接、导出草稿、双来源备份恢复、去重与输入变化、手动声明/配额失败、离线单文件、来源版本保留、迟到读取、跨窗口冲突、移动导入和转义显示 | 8/8 PASS |
| 构建内嵌资产与缓存摘要 | PASS |

共 **44 项 Node 测试 + 32 项浏览器场景**。首轮发现一个测试定位器同时命中已关闭预览与可见结果，收窄到结果区域后通过。截图另做人工复核并将拍摄滚动位置固定到页首；相关 21 项重跑通过。

44 Node tests and 32 browser scenarios passed. A locator ambiguity in the initial run was corrected; screenshot capture was normalized to the top of the page and the related 21 scenarios passed again.

另对本仓库 `skillhub-skill` 下 7 份已有 SKILL.md 做只读解析检查，名称均可读取。多数原文没有规范输入/输出章节，因此不会凭名称推断衔接。两份随版本提供的原创示例经实际解析，得到一组 `evidence.json` 同名声明。没有执行任何源 Skill 指令或脚本。

## 截图 / Screenshots

全部使用合成资料，未截图真实 seed 或用户浏览器内容。

- [真实双输入与结果](screenshots/r3-real-skill-result.png)
- [导入预览与文本转义 · 手机宽度](screenshots/r3-import-preview-mobile.png)
- 碰撞台：[390px](screenshots/r3-collision-390.png) · [820px](screenshots/r3-collision-820.png) · [1440px](screenshots/r3-collision-1440.png)
- 首页：[390px](screenshots/r3-home-390.png) · [820px](screenshots/r3-home-820.png) · [1440px](screenshots/r3-home-1440.png)
- 成品库：[390px](screenshots/r3-library-390.png) · [820px](screenshots/r3-library-820.png) · [1440px](screenshots/r3-library-1440.png)
- [深夜](screenshots/r3-collision-night.png) · [200% CSS 内容放大](screenshots/r3-collision-scale-200.png) · [空搜索](screenshots/r3-library-empty.png)

## 性能边界 / Performance limits

[原始小样本记录](r3-performance-local.json)：6 条合成资料（含 3 份 Skill）、1440×1000、20 次导航至第二动画帧 p95 **34.0ms**；一次约 1.2 秒碰撞采样窗内长任务 **0**、结束后动画 **0**。测试未把长任务数量作为跨设备性能保证。

这一记录不能证明 v1.2.2 的 55ms 长任务已经根治，也没有覆盖大 Skill、完整资料量、低端设备或真机。保留 R2 性能与设备验收的未完成状态。

This small local sample is diagnostic only. It does not resolve earlier performance evidence or certify large inputs and physical devices.

## 复现 / Reproduce

```sh
node --test app/runtime.test.cjs app/app.test.cjs app/storage.test.cjs app/skills.test.cjs
python app/build.py --reuse-seed
python app/verify_build.py
npm --prefix app ci
```

Windows PowerShell with Edge:

```powershell
$env:SPARK_BROWSER_CHANNEL='msedge'
npm --prefix app run test:ui
```

CI 独立运行 Windows/Linux 核心与构建，以及 Linux Chromium 浏览器回归。离线浏览器检查包括已有 PWA 冷开流程和新增双 Skill 单文件断网流程。

未测：iOS/Android 真机、屏幕阅读器完整流程、浏览器菜单缩放、任意 YAML/Markdown 语法兼容、模型语义推理、Skill 执行、SQLite/原生迁移。所有组合均为未执行草稿。
