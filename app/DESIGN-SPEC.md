# 闪光点设计规格

## v1.3.0 当前增量 / Current increment

碰撞台改为对称 A/B 真实 Skill 选择器，移除固定 MCP/Skills/跨项目方向。输入输出声明旁显示原文行号；导入需要预览，缺失结构可人工补充。保留蓝白/深夜主题、有限动效、取消和静音导航。

结果分为候选衔接、未决事项、可展开草稿及验收清单。保存动作明确叫“保存组合草稿”，结果默认待处理。来源详情显示带行号的原文，修改源 Skill 使用“创建新版本”。

The collision screen now presents two actual imported documents with line citations. Import previews and explicit unresolved items keep uncertainty visible. Source snapshots are versioned, and generated combinations remain unverified drafts.

[功能边界与使用](docs/SKILL-COLLISION-v1.3.0.md) · [本轮截图](docs/TESTING-v1.3.0.md)。以下保留设计演进记录。

## v1.2.2 历史视觉基线 / Previous visual baseline

- 冰白画布 `#f4f7fb`、浅蓝导航 `#eef2f8`、白色卡片、蓝色主操作；深夜主题共享语义变量。面板圆角 24px、控件 12px，资料卡 20px；高光、阴影与间距共同表达层次。
- 系统字体栈明确提供中文无衬线候选，不下载字体。保留原创四角闪光 Logo 和 SVG 图标；本轮细化高光与品牌呈现，没有引入第三方图案或动画包。
- 主要操作、收藏与筛选采用至少 44px 高度。资料标题使用原生按钮，收藏是独立按钮；导航、筛选、收藏和碰撞进度都暴露对应 ARIA 状态。
- 同步重绘后恢复当前筛选/输入/主题控件焦点。导航将焦点放到内容区，详情关闭由原生 dialog 返回触发按钮。搜索局部更新不替换输入框。
- 碰撞状态展示“选好材料 → 连接方向 → 收下启发”；820ms 有限汇合、240ms 结果出现沿用既有控制器。开始后焦点进入取消按钮，结束或取消时返回触发按钮；切换输入、导航、后台或 Escape 均使旧回调失效。
- 动效关闭或系统减少动态效果时立即出结果。导航与选择静音，音效默认关闭，有限音频缓冲机制保持不变。
- 390/820/1440px 视口与 CSS 200% 内容放大均有合成数据截图。容器查询按实际内容宽度重排，防止桌面壳内放大后卡片变成窄条。

The same semantic tokens, original SVG assets, native controls and finite motion are shared across the three main screens. No CDN, downloaded font, animation library or runtime network service was added. Collision remains an explicitly labeled local template demonstration, not execution of two Skills.

**来源 / Provenance:** 本轮使用本地 `web-proto-soft` 技能中的柔和高光、双层卡片和短促交互原则，结合既有原创界面实现；未在本轮重新浏览 Refero 等网站，未复制其中素材或组件。 / Adapted the local Apple Soft skill's surface and interaction principles; no newly researched or copied commercial assets.

**验收边界 / Limits:** 见 [测试记录](docs/TESTING-v1.2.2.md)。关键文本对比度不是完整无障碍审计；CSS 放大不是操作系统/浏览器菜单缩放的实机认证；单次本地性能采样出现 55ms 长任务，R2 性能出口仍未关闭。


## v1.2 历史实现基线

雾灰画布、浅色导航、白色内容区、蓝色主操作；全部主题共用语义色变量。旧覆盖规则已移除，系统字体与原创 SVG 图标离线可用。

首页以两张资料卡与中心交点表达品牌；碰撞执行 820ms 汇合与单次波纹，结果 240ms 淡入。手机使用纵向汇合，关闭动效或系统减少动态效果时立即返回结果。

业务状态由 `runtime.js` 管理：ready → running → result → saving → saved；取消使旧回调失效，失败回到可重试结果。导航和选择静音，轻音效为有限缓冲，恢复过期不补播。

实现与测试记录见 `RELEASE-v1.2.md`；以下保留历史方向供追溯，不再作为当前规格。

## v1.1 历史设计规格

## 设计方向

- 视觉基调：冰白画布 + 深海蓝结构 + 电光蓝 / 青色反馈。
- 参考转译：借鉴 Refero 的任务流、搜索筛选、详情抽屉、活动反馈四类交互结构；动效只服务状态变化。
- 品牌符号：轨道、星点、中心闪光，表达本地资料之间的可见连接。
- 字体策略：系统中文字体保证离线可用，等宽字体只用于状态、编号、来源和时间，保持信息层级。

## 动效状态机

`idle → focusing → converging → spark → saved`

- focusing：左右资料卡轻微聚焦。
- converging：两张卡向中心收敛，中心标记放大。
- spark：中心产生两层波纹和星点爆发。
- saved：结果卡从底部浮现；保存后写入本地谱系。
- 支持 `prefers-reduced-motion` 和设置页“轻量动效”开关。

## 声场

Web Audio API 生成三个短音层：选择、碰撞、保存。所有音频均运行在本机，不请求网络；浏览器首次需要用户点击后才能启动 AudioContext。顶部“声场”开关与设置页开关共用 `LocalStorage`。

## 技术边界

- 当前交付：PWA + 单文件离线 HTML，Windows / iOS / Android 可通过浏览器安装。
- 数据：工作区资料嵌入 `seed.js`，用户操作写入 LocalStorage，可导出 JSON。
- 原生化路线：后续以 Tauri v2 复用这套界面，接入 SQLite + FTS5，再生成 Windows `.msi`、Android `.apk` 与 iOS 工程。
