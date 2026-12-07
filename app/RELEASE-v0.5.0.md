# v0.5.0 · 正式版 / Official release

2026-09-25。AI--boom 主产品**首个正式版**，版本号 `0.5.0` 由机主指定（此前内测曾以 `1.5.0-beta.1` 命名，内容为本版真子集）。面向**内部与指定客户**的私有分发；与 DSH Spark 插件版本及验收独立。

## 这个版本是什么 / What this is

离线优先的本地资料与 Skill 碰撞工作台：双击单文件 HTML 即可离线使用资料库（检索/编辑/收藏/备份恢复/离线声明初检碰撞）；连接本机融合服务（Python 3.11+，随包启动脚本拉起）后可使用完整包碰撞、规则方向与模型融合工作区。

## 包内容 / Package contents

`闪光点-离线版.html`（单文件离线版）、`启动闪光点.cmd/.ps1`（本机服务启动器）、`icon-192/512.png`、`icon.ico`、`RELEASE-v0.5.0.md`、`SHA256SUMS.txt`。

**完整性**：`verify_build.py --public` 断言产物不含任何私有目录、本机路径、用户名或凭据痕迹；seed 为合成内容。

## 启动 / Launch

1. **纯离线体验**：双击 `闪光点-离线版.html`。
2. **完整功能（含融合）**：双击 `启动闪光点.cmd`（需 Python 3.11+，纯标准库）→ `http://127.0.0.1:4178/app/`。模型调用需自备 Chat Completions 兼容端点与密钥（环境变量或界面单次输入，不落盘）。

## 正式版验收对照（34 号文 §1.1） / Acceptance audit

| 验收项 | 证据 | 结论 |
|---|---|---|
| 单一版本源 | `app/VERSION`=0.5.0；四处断言（verify_build）绿 | ✅ |
| 公开 seed 通道 + 脱敏断言 | `build.py --public-seed`；`verify_build.py --public` PASS（含主机名/token 前缀禁项） | ✅ |
| CHANGELOG | `CHANGELOG.md` 0.5.0 条目 + 历史回填 | ✅ |
| CI 收口（lightpack + 产物） | lightpack workflow 绿（run 36146678741 起）；App CI 产 `offline-app-public` 工件 | ✅ |
| 审查修复合入 | `84500ca`（P0×4/P1×8/P2×9 + 25 回归）在 master | ✅ |
| R2 性能收口 | 1,150 条 + 碰撞执行 0 条 ≥50ms 长任务；200% 缩放无溢出（perf.spec.cjs 进 CI） | ✅ |
| 隐私审计 | FORBIDDEN 清单全量（含私有目录/路径/主机名/凭据前缀），断言绿 | ✅ |
| Private Release | git tag `v0.5.0` + `闪光点-v0.5.0.zip` + SHA256SUMS（仓库为私有，分发自 Private Release 附件/直发） | ✅ |
| 干净机验收 | 内部模拟机六步全过（`offline.spec.cjs`：冷启动/检索/编辑/碰撞/持久化/备份恢复 + 零外发断言，CI 绿）；**真实客户 ≥2 台装机为外部动作**，材料齐备待执行 | ◐ 如实标注 |
| v1.4→本版升级 | storage 备份/恢复回归覆盖 + offline.spec 导入路径 | ✅ |

## 已知边界（诚实标注） / Known boundaries

| 项 | 现状 |
|---|---|
| 融合收益 | **未证明**：电工×画语 6 题对照，融合 4/6 < 最佳非融合 5/6；碰撞台按「探索建议」使用 |
| Jev 预读 | 供应商鉴权 401 未通（不影响其余功能） |
| Windows 沙箱（lightpack 侧） | 封顶 PROCESS_JAIL，**不是完整沙箱** |
| 真机触控 | 未验收（200% 缩放与键盘路径已过） |
| 原生安装包 / 移动端 | 未交付（34 号文 M3-M6） |
| 真实客户装机 | 内部模拟机已过；≥2 台真实装机验收待执行 |

## 数据与升级 / Data

数据存浏览器 localStorage；`设置 → 导出完整备份` 生成 JSON，恢复时校验失败整体拒绝。旧版备份导入本版已由回归覆盖。

## 版本 / Version

`app/VERSION` = `0.5.0`（单一版本源，四处断言一致）。下一节点：34 号文 M3（原生化迁移）。
