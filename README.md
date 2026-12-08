<div align="center">

<img src="docs/logo-horizontal.png" width="340" alt="AI 闪光点 · flashpoint">

<h1>AI 闪光点 · Skill 碰撞台</h1>

<p><strong>选两个 Skill 包，碰撞出一个新能力。</strong></p>

<p>本地优先 · 逐字引文可核 · 能跑得动才算数 · 方案不装完整，缺口自己列</p>

<p>个人开源项目 by <a href="https://github.com/KratosLee-6">KratosLee</a> · 默认中文 · 碰撞需要你自己配置模型接口（本地模型亦可，数据不出本机）</p>

[![Changelog](https://img.shields.io/badge/changelog-CHANGELOG.md-1658F5?style=flat-square)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-D9A441?style=flat-square)](LICENSE)
[![App CI](https://github.com/KratosLee-6/flashpoint/actions/workflows/app.yml/badge.svg)](https://github.com/KratosLee-6/flashpoint/actions/workflows/app.yml)
[![Desktop Bundle](https://github.com/KratosLee-6/flashpoint/actions/workflows/bundle-desktop.yml/badge.svg)](https://github.com/KratosLee-6/flashpoint/actions/workflows/bundle-desktop.yml)
[![Lightpack CI](https://github.com/KratosLee-6/flashpoint/actions/workflows/lightpack.yml/badge.svg)](https://github.com/KratosLee-6/flashpoint/actions/workflows/lightpack.yml)

[仓库导览](#-这个仓库有什么) · [演示](#-演示) · [怎么工作的](#-它是怎么工作的) · [效果验证](#-效果验证) · [快速开始](#-快速开始) · [测试](#-测试)

</div>

---

## 📦 这个仓库有什么

**2026-12 起完整公开。** 此前这里只有门面介绍和迭代说明；现在完整项目都在本仓库：调研与市场分析、技术架构、建设规划与开发日志、独立 App、融合引擎及其实验留档、Windows 桌面壳、官网静态包。当前版本 **0.7.2**（唯一版本源：[app/VERSION](app/VERSION)；更新记录见 [CHANGELOG](CHANGELOG.md)）。

The complete project has lived in this repository since December 2026: research, architecture, planning and development logs, the standalone app, the fusion engine with its experiment records, the Windows desktop shell and the website sources. Documentation is written in Chinese.

### 仓库导览

| 目录 | 内容 |
| --- | --- |
| [`app/`](app/) | 独立离线 Web App 与设计规格（[App 说明](app/README.md) · [设计规范](app/DESIGN-SPEC.md)）；[`app/fusion/`](app/fusion/) 是 Python 融合引擎（[引擎说明](app/fusion/README.md) · [验证记录](app/fusion/VERIFICATION.md)） |
| [`app/fusion/evaluations/`](app/fusion/evaluations/) | 实验留档：五臂对照、切片判别、物化与实机验收的原始记录、冻结判分器与判定文档 |
| [`packages/`](packages/) | `core`（TypeScript 核心包）与 `shell`（Tauri 桌面壳 + 本机融合服务侧车） |
| [`tools/`](tools/) | 本机服务启动、构建核对与实验驱动脚本 |
| [`lightpack/`](lightpack/) | 终端分发与权限扫描实验（含扫描器测试用的恶意包样本，均为合成夹具） |
| [`skillhub-skill/`](skillhub-skill/) | 内置示例技能包：6 个安全组件（应用的内置示例库，也是融合引擎的测试样本） |
| [`site/`](site/) | 官网 kratoslee.cn/flashpoint 的静态页源文件 |
| [`00_调研`](00_调研/) · [`01_市场调研`](01_市场调研/) · [`02_竞品`](02_竞品/) · [`04_市场空白`](04_市场空白/) | 调研、市场、竞品与商业模式分析 |
| [`03_技术架构`](03_技术架构/) | 技术边界、架构辨析与交互式架构图 |
| [`05_建设规划`](05_建设规划/) · [`06_开发日志`](06_开发日志/) · [`07_代码审查`](07_代码审查/) | 产品总纲与路线、交付与决策记录、代码审查 |
| [`docs/`](docs/) · [`assets/`](assets/) · [`screenshots/`](screenshots/) | 仓库门面素材（Logo、演示动图、截图） |

先读：[产品总览与建设路线](05_建设规划/26-产品总览与建设路线.md) · [产品架构方案](app/PRODUCT-ARCHITECTURE-v1.3.md) · [仓库归属](REPOSITORY-SCOPE.md) · [导入前的私有仓首页（历史索引）](docs/archive/private-repo-index-2026-12-08.md)

### 关于这次公开

- 完整项目以**快照**方式从私有开发仓导入，**不含历史提交**；每次发布的过程记录在 [06_开发日志](06_开发日志/) 与 [CHANGELOG](CHANGELOG.md)。
- 历史文档中提到的「AI--boom」指私有开发仓；回执里的 CI 运行链接对外不可访问。
- 个别服务器与收款的运营交接文档不属于公开内容，未纳入。
- 「闪光站防护体系」成品包是独立发售的商品，不随仓库发布；它自带的 6 份参考件与本仓库的 6 个示例组件逐字节相同。
- 第三方 SkillHub 技能包不入库，可在应用内经 SkillHub 包源下载。

---

## ▶ 演示

**[📹 观看实机演示视频（V1.0.0 Release）](https://github.com/KratosLee-6/flashpoint/releases/tag/V1.0.0)** — Skill 碰撞 + 物化全流程录屏

<img src="assets/hero-collision.gif" alt="快速碰撞演示" width="90%" />

## 🖥 界面

| 桌面版 · 首页 | 桌面版 · 碰撞台 |
| --- | --- |
| <img src="app/docs/screenshots/desktop-shell-home.png" alt="桌面版首页" /> | <img src="app/docs/screenshots/r3-collision-1440.png" alt="桌面版碰撞台" /> |
| **首页**（灵感花园 · 本地资料与项目） | **碰撞台**（选两个包 → 一次确认 → 等结果） |

<img src="screenshots/app-expert-mode.png" alt="融合工作区" />
<p align="center"><b>融合工作区</b>：逐候选审查——贡献来源、证据链、反证检查、评估计划</p>

## ✨ 快速碰撞

**选两个包，其余自动。** 下拉选包 → 勾一次确认 → 开始碰撞。上下文自动精简（SKILL.md 必留，逐文件留痕）；模型与接口在设置页配置一次。目标、推理开关、费用确认——只需要这三个决策。

碰撞产出的是方案。方案之后还有两段工序：在**融合工作区**里逐候选审查，然后**物化并自测**。

---

## ✨ 核心能力

### 📦 物化并自测

**方案不算数，能跑才算数。** 碰撞完成后，一键物化：生成真实文件包（脚本、模板、schema），自动生成 selftest（合成数据调用包内真实代码），退出码判定。不过的，真实报错带回去定点修，修完再考。

### 🔬 可核验

每条证据都是母包里的**逐字引文**，带文件路径、行号和 SHA-256。引文重锚定修转写误差（0.95/0.90 双阈值，唯一命中才归位），编造引文零容忍。65 项契约条件逐一执行。

### 📦 缺口自己列

方案哪里证据不足、还差什么才能落地，由碰撞方案自己列出来（`needs_ai_fill` + `gaps_to_fill`）——不装完整。对第 5 类候选，可以发起补足请求，模型带缺口清单再答一次，补完由同一个核对器复评。

### 🎨 签名特效

WebGL 极光底纹 + 碰撞火花粒子（确定性 LCG 布局），三重门控（动效设置 / reduced-motion / JS motionOk），WebGL 不可用静默降级。

---

## 🏗 它是怎么工作的

不依赖模型"理解"两个 Skill 的语义——而是用**确定性算法**做四件事：

📊 **可视化分层架构图**：[Skill 融合交互式架构图](03_技术架构/diagrams/skill-fusion.html)（[来源与验收](03_技术架构/diagrams/README.md)）· [五张当前架构图](05_建设规划/archify-artifacts/index.html)（[来源、哈希与验收](05_建设规划/archify-artifacts/README.md)）

### 1. 能力结构抽取

从每个 Skill 包中提取 8 个与领域无关的结构轴：

> 步骤 · 条件 · 约束 · 校验 · 交付物 · 证据引用 · 边界 · 受众

法律包和汽修包可以零共同词汇，但都有步骤和约束。

### 2. 碰撞落点计算

在结构轴的交集上找碰撞机会——**失效面优先**（A 在 B 的某个场景下没有可援引规则），退化为机制配对。每个碰撞候选都带**可锚定的抓手**（母包里的逐字原文），不是空洞的"你们可以合作"。

### 3. 分段生成 + 逐段校验

方案拆成自洽块（2 个能力画像 + 方向审查 + 3 个候选方案），每块独立生成、独立校验。引文重锚定修转写误差，产物名推断补扩展名，证据编造零容忍。

### 4. 物化为真实文件包

通过验收的方案生成真实文件包（脚本、模板、schema），再让包给自己出题——selftest 退出码判定「能不能跑得动」。

---

## 🔬 效果验证

0.7.0 用四组母包对 × 五种材料形态 × 每臂 5 次，回答了「碰撞出来的新 Skill 是否真的更好」。原始档案、冻结判分器与判定文档在 [`app/fusion/evaluations/`](app/fusion/evaluations/)，结论原文见 [CHANGELOG](CHANGELOG.md) 的 0.7.0 一节。

**成立面**：在「需要两个母包知识相乘」的任务上，融合材料显著优于全部对照形态——融合臂跨执行模型 10/10 满分（v4-pro 2/2、deepseek-flash 3/3 与 5/5），四个对照臂（单包 A、单包 B、顺序拼接、裸模型）60 多次全程 0 分。

**边界面**（每条都有专设的反例对）：

- 单包自己就能做完的任务上，融合摘要不如母包全文；
- 能被常识猜中的规则，测不出材料差异；
- 材料规模超出执行模型的产物完整性边界时，五种形态全部失败；
- 判分期望必须锚定证据引文原文，碰撞产出的引文必须完整。

**融合材料的优势是条件性成立的，没有「融合普遍更好」这回事。** 产品里 `value_verified=false` 的含义是「没有对照数据证明比父包好」。

---

## 📊 实测数据

### A/B 对照（同材料同模型各 16 次）

| | 通过率 | 说明 |
| --- | --- | --- |
| 一次性输出完整方案 | **0/32** | 写两万字必崩 |
| 分段 + 逐段校验 + 定向重试 | **23/25** | 错哪补哪，只重试坏的那块 |

> 差距不在模型变聪明——在工序。把"一次写对两万字"换成"每块考完再拼"。上表是 glm-4.5-air 的读数；分段收益是模型条件性的（MiniMax-M3 上方向相反）。

### 跨域碰撞（4 个 SkillHub 包 × 本地包，全部 accepted）

<details>
<summary>展开查看碰撞产出</summary>

| 包对 | 候选 A | 候选 B | 候选 C |
| --- | --- | --- | --- |
| 🛡 防骗话术 × 证据采集 | 防骗证据采集与可信度判别系统 | 可信证据采集与评估系统 | 风险感知证据收集系统 |
| 🎨 润色去AI味 × 防刷计分 | 防刷信号驱动的文本质量门禁 | 防刷信号驱动的文本质量门禁 | 信号增强的事实核查提纲生成器 |
| 👨‍👩‍👧 育儿顾问 × 设备密钥证明 | 证据驱动提纲验证器 | 提纲事实验证系统 | 事实验证系统 |
| 💻 编程助手 × 默认拒绝权限 | AI编码助手操作权限管理系统 | AI编码助手权限控制系统 | AI编码助手权限管理融合系统 |

</details>

### 物化 selftest

| 融合包 | 检查项 | 结果 |
| --- | --- | --- |
| 育儿顾问 × 设备密钥证明 | 11 | ✅ 全过 |
| 润色去AI味 × 防刷计分 | 14 | ✅ 全过 |
| 编程助手 × 默认拒绝权限 | 14 | ✅ 全过 |

---

## 🧪 测试 Skill 包

以下 Skill 包用于碰撞测试（从 [SkillHub](https://skillhub.cn/skills?sortBy=score) 下载，不入库）：

| 包 | 领域 | 大小 |
| --- | --- | --- |
| anti-fraud | 防骗话术识别 | 185 KB |
| libai | 中文润色去 AI 味 | 286 KB |
| parenting-expert | 育儿顾问 | 657 KB |
| dev-expert | 编程专家 | 1 MB |

本地 curated 包：

| 包 | 领域 |
| --- | --- |
| anti-cheat-scoring | 防刷信号计分 |
| consent-default-deny | 默认拒绝授权 |
| device-key-attestation | 设备密钥证明 |
| evidence-collector | 证据采集 |
| outline-writer | 写作提纲 |
| sandbox-design-discipline | 沙箱权限设计 |

示例包源文件在 [`skillhub-skill/`](skillhub-skill/)（6 个安全组件）与 [`app/examples/`](app/examples/)。

---

## 🚀 快速开始

### 前端（零构建，打开即用）

```bash
cd app
python -m http.server 8080
# 打开 http://localhost:8080
```

离线可做的是两个技能包的「声明初检」——界面自己标注：不等于能力融合。

### 融合服务（Python 后端）

```bash
pip install Pillow

python tools/serve-local.py --port 4178
# 打开 http://127.0.0.1:4178/app/
```

真正的碰撞需要你配置一个模型接口。在「数据与偏好 → 调用模型」里填接口地址、模型名和密钥；密钥只在本次会话内存中，不落盘。

| 类别 | 服务商 |
| --- | --- |
| 国内厂商 | DeepSeek · 智谱 · Kimi · 通义千问 · 豆包 · MiniMax 国内站 · 硅基流动 |
| 境外厂商 | Anthropic · Google Gemini · OpenRouter · MiniMax 国际站 |
| 本地模型 | Ollama · LM Studio · vLLM（不需要密钥，数据不出本机） |

0.7.x 加入的付费解锁流程还没有可用的收款通道，产品当前可免费使用。

### 桌面安装包

```bash
cd packages/shell
npm install && npm run build && npm run sidecar
npx tauri build
# 安装包在 src-tauri/target/release/bundle/nsis/
```

打包时取的是带平台后缀的那一份侧车程序（`binaries/flashpoint-fusion-x86_64-pc-windows-msvc.exe`）；从源码重建侧车后记得同步覆盖它。完整流程见[打包工作流](.github/workflows/bundle-desktop.yml)。安装包未做代码签名，Windows 首次运行会弹 SmartScreen 提示。

---

## 🧪 测试

```bash
# Python 融合引擎
python -m pytest app/fusion/ -q

# 前端 Node 测试
npm --prefix app test

# Playwright UI（设计规范 + 性能守卫 + 融合工作区）
cd app
npm run test:ui
npm run test:fusion-ui
```

CI 跑的完整清单见 [app.yml](.github/workflows/app.yml)。

> 在本仓库的副本上，`test_collision_distance` 有 4 条遍历全部 9 包语料的测试会显式跳过（`skipped`）：「闪光站防护体系」成品包不在公开范围；其余 16 条与全仓测试照常运行。

---

## 📋 诚实体边界

| ✅ 已验证 | ❌ 未验证 |
| --- | --- |
| 碰撞方案 65 项契约通过 | 融合普遍比父本技能更好（条件性成立，见[效果验证](#-效果验证)） |
| 证据逐字引文可核 | 新 Skill 长期运行稳定性 |
| 物化包 selftest 可运行 | 商业价值与市场规模 |
| 4 个跨域包对全部 accepted | 更大样本量的统计显著性 |

---

## 🗓 路线

现行路线与各批次状态在 [45-迭代规划](05_建设规划/45-迭代规划-老仓库主线与新仓库发布.md)；下面只列 CHANGELOG 有记录的节点。

- [x] 五基线对照实验（效果验证）— 0.7.0，条件性结论
- [x] SkillHub 在线包源 — 0.6.0
- [ ] 更多模型适配
- [ ] 桌面自动更新通道
- [ ] 候选块二段化转正（M3 sweep 失败对 2/2 翻绿，待 n≥16 确认）

---

## 🤝 贡献

欢迎 Issue 和 PR。提交前请跑：

```bash
python -m pytest app/fusion/ -q
npm --prefix app test
```

---

## 📄 许可证

[MIT](LICENSE)。交互式架构图由 Archify 生成，其许可与第三方声明见 [ARCHIFY-LICENSE.txt](03_技术架构/diagrams/ARCHIFY-LICENSE.txt) 与 [ARCHIFY-THIRD-PARTY-NOTICES.md](03_技术架构/diagrams/ARCHIFY-THIRD-PARTY-NOTICES.md)。
