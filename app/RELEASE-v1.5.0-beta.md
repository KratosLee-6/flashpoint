# v1.5.0-beta.1 · 首个可分发内测版 / First distributable beta

2026-09-25。AI--boom 主产品 **beta 内测版**，面向**内部与指定客户**的私有分发（非公开发布）。与 DSH Spark 插件版本及验收独立。

This is a private beta for internal/nominated recipients, built from the public synthetic-seed channel. It is not a public release, and the DSH plugin keeps its own versioning.

## 这个版本是什么 / What this is

离线优先的本地资料与 Skill 碰撞工作台：双击单文件 HTML 即可离线使用资料库（检索/编辑/收藏/备份恢复/离线声明初检碰撞）；连接本机融合服务（需要 Python 3.11+，随包启动脚本拉起）后可使用完整包碰撞、规则方向与模型融合工作区。

## 包内容 / Package contents

| 文件 | 说明 |
|---|---|
| `闪光点-离线版.html` | 单文件离线版（全部 JS/CSS/图标内联，合成 seed）|
| `启动闪光点.cmd` / `.ps1` | Windows 启动器：拉起本机融合服务并打开 App |
| `icon-192/512.png`、`icon.ico` | 应用图标 |
| `RELEASE-v1.5.0-beta.md` | 本文档 |
| `SHA256SUMS.txt` | 全包校验和 |

**完整性**：`verify_build.py --public` 已断言产物不含任何私有目录、本机路径、用户名或凭据痕迹；seed 为合成内容（欢迎示例 + 合成 Skill 卡 + 画语评测 manifest 说明）。

## 启动 / Launch

1. **纯离线体验**：双击 `闪光点-离线版.html`（浏览器直接打开；资料库全部功能可用，数据存本机浏览器）。
2. **完整功能（含融合）**：双击 `启动闪光点.cmd` → 自动检测并拉起本机服务（需 Python 3.11+，纯标准库，无需装包）→ 浏览器打开 `http://127.0.0.1:4178/app/`。模型调用需自备 Chat Completions 兼容端点与密钥（仅环境变量/界面单次输入，不落盘）。

## 验收状态（可复现证据） / Acceptance evidence

- CI：`Verify standalone App` 三作业绿（node 44、fusion 全测、公开构建+脱敏断言、浏览器 33+2 安全回归+2 性能/缩放用例）；`Verify lightpack` 9 套件绿——见仓库 Actions 与 `06_开发日志/`
- 性能：1,150 条资料 + 碰撞执行 + 详情打开 **0 条 ≥50ms 长任务**；200% 缩放无横向溢出（`app/tests/ui/perf.spec.cjs` 可复现）
- 安全：双轴审查修复 P0×4/P1×8/P2×9 全落地（`07_代码审查/2026-09-25-修复记录.md`）；UI 插值全量审计 + 2 条 XSS 回归
- 干净环境模拟验收：全新浏览器上下文加载离线单文件，冷启动/检索/编辑/碰撞（离线声明初检）/保存/备份恢复六步冒烟通过（自动用例）

## 已知边界（诚实标注） / Known boundaries

| 项 | 现状 |
|---|---|
| 融合收益 | **未证明**：电工×画语 6 题对照，融合 4/6 < 最佳非融合 5/6；碰撞台按「探索建议」使用 |
| Jev 预读 | 供应商鉴权 401 未通，预读代理暂不可用（不影响其余功能） |
| Windows 沙箱（lightpack 侧） | 封顶 PROCESS_JAIL（含环境净化与进程围栏），**不是完整沙箱**，口径见 lightpack/README |
| 真机触控 | 未验收（200% 缩放与键盘路径已过） |
| 原生安装包 | 未交付（Windows 原生 v2.0 按 34 号文 M3-M5 推进） |
| 移动端 | 未交付（M6） |

## 升级与数据 / Data

- 数据存浏览器 localStorage，`设置 → 导出完整备份` 生成 JSON；新版本经 `恢复` 导入（校验失败整体拒绝，不污染现有数据）。
- 从 v1.4 备份导入本版已验证（storage 回归覆盖）。

## 版本 / Version

`app/VERSION` = `1.5.0-beta.1`（单一版本源；package.json / 页脚 / manifest / README 由构建与 `verify_build.py` 断言一致）。下一节点：beta 反馈收敛后发 **v1.5.0 正式版**（34 号文 §1.1 十条验收为门槛）。
