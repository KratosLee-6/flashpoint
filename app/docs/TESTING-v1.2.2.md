# v1.2.2 测试记录 / Acceptance evidence

2026-09-20 · Windows / Edge 153.0.4234.48 · Node 24.15.0 · Python 3.13.5 · Playwright 1.63.0。浏览器场景使用 loopback 合成数据服务，不读取用户浏览器配置，不截图真实 seed。

## 已执行 / Executed

| 范围 / Scope | 结果 / Result |
| --- | --- |
| 核心、音频、碰撞生命周期、存储保护 / Node regression | 33/33 PASS |
| 原有恢复、跨标签冲突、离线冷开与编辑、更新/草稿保护 / Existing browser regression | 11/11 PASS |
| 三页 390/820/1440px、页面错误与导航静音 / Three screen sizes, errors, silent navigation | 3/3 PASS |
| 原生卡片键盘、独立收藏、筛选焦点与空结果恢复 / Keyboard and filters | PASS |
| Escape 取消、迟到结果失效、结果保存 / Cancel and save | PASS |
| 系统减少动态效果、App 动效关闭 / Two reduced-motion modes | 2/2 PASS |
| 深色与 CSS 200% 放大，卡片可读宽度 / Dark mode and content scaling | PASS |
| 空工作区禁止碰撞 / Empty input | PASS |
| 换输入、切页使运行失效 / Input and route cancellation | PASS |
| 浅深主题关键文字/按钮对比度 ≥4.5 / Selected contrast checks | 2/2 PASS |
| 有限性能采样，动效结束无剩余动画 / Bounded diagnostic sample | 采样完成；性能预算未全部通过 / Captured, budget not fully met |
| 内嵌资产、缓存摘要、独立 HTML / Build validation | PASS |

浏览器共 24 个场景。功能测试通过不等于性能目标或完整无障碍认证通过。 / 24 browser scenarios in total. Functional test results do not certify all performance or accessibility requirements.

## 截图 / Screenshots

| 页面 / Screen | 390px | 820px | 1440px |
| --- | --- | --- | --- |
| 首页 / Home | [查看](screenshots/r2-home-390.png) | [查看](screenshots/r2-home-820.png) | [查看](screenshots/r2-home-1440.png) |
| 成品库 / Library | [查看](screenshots/r2-library-390.png) | [查看](screenshots/r2-library-820.png) | [查看](screenshots/r2-library-1440.png) |
| 碰撞台 / Collision | [查看](screenshots/r2-collision-390.png) | [查看](screenshots/r2-collision-820.png) | [查看](screenshots/r2-collision-1440.png) |

[空结果](screenshots/r2-library-empty.png) · [碰撞结果](screenshots/r2-collision-result.png) · [深夜主题](screenshots/r2-collision-night.png) · [200% 内容放大](screenshots/r2-collision-scale-200.png)

人工截图复核发现最初的 200% 放大虽未溢出，但内容被压成窄条；现已用容器查询重排，测试增加卡片实际宽度断言。当前检查使用 CSS `zoom:2`，不是浏览器菜单缩放。每份截图只有 6 条或更少的合成内容。

Visual review caught unreadably narrow cards at 2x content scaling despite a passing overflow check. Container queries and minimum rendered-width assertions now cover that failure. These are synthetic screenshots, not physical-device certification.

## 性能实测 / Performance sample

原始记录：[r2-performance-local.json](r2-performance-local.json)。1440×1000、DPR 1、浏览器报告 8 个逻辑处理器，6 条合成资料。20 次首页/资料库切换，测量 click 至第二次 requestAnimationFrame：p95 **33.6ms**。这不是生产资料量的输入延迟或浏览器绘制时刻认证。

一次碰撞采样窗约 1.2 秒，记录到 **1 次 55ms 长任务**；末尾剩余动画数 **0**。原计划“碰撞期间无 ≥50ms 长任务”尚未满足。没有将该采样写成稳定 60fps 或跨设备性能保证。下一轮需要固定参考设备、记录长任务调用栈并覆盖完整资料量、冷/热启动和重复碰撞。

The measured navigation p95 was 33.6ms in a six-record synthetic sample. One 55ms long task was observed during collision; the zero-long-task budget remains open. The animation set was empty at the end. This is diagnostic evidence, not a cross-device guarantee.

## 复现 / Reproduce

在仓库根目录 / From repository root:

```sh
node --test app/runtime.test.cjs app/app.test.cjs app/storage.test.cjs
python app/build.py --reuse-seed
python app/verify_build.py
npm --prefix app ci
```

Windows PowerShell（已安装 Edge）/ With Edge installed:

```powershell
$env:SPARK_BROWSER_CHANNEL='msedge'
npm --prefix app run test:ui
```

CI 使用独立安装的 Chromium，截图和 trace 由工作流保存。`SPARK_BROWSER_CHANNEL=msedge` 时性能测试写入本地 JSON；其他环境以测试附件输出，避免 CI 自动替换本地证据。

未测 / Not tested: iOS Safari、Android 真机、屏幕阅读器全流程、浏览器菜单缩放、完整资料规模的性能预算、原生包、SQLite 迁移。已有 1,154 条内置资料仅做重新打包和构建验证，未冒充完整性能验收。
