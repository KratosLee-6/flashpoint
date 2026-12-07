# V2 第②③④对结果（2026-11-13）

> V2 放量批次 · 执行=deepseek-flash · 只报告，不宣称。第①对见 [v2-pair1-result.md](v2-pair1-result.md)。

## 第②对 ast-static-scan-arch × device-key-attestation（device-claims-gate，`2442c33a`）

| 臂 | 得分 |
|---|---|
| A_only / B_only / concatenation / model_only | 0/6 ×5（全部） |
| fusion | **0/6 ×5** |

- **五臂全零**。fusion 失败形态诊断：末次产物目录**无主文件**（仅 selftest.py）——
  flash 在大材料任务（ast 全文 lean 30k，A_only 臂单次 200–474s）下的**产物完整性
  问题**（与「flash 写判分器输出不完整」同款），非知识缺失（判分器第一条 check 即
  FileNotFoundError import 主文件，其余全因异常 FAIL）。
- 归类：**执行载体限制**（材料规模超出 flash 当前产物完整性边界），如实入档；
  非融合信号证据。

## 第③对 package-permission-design × device-key-attestation（scanner-handshake-gate，`ecf77ada`）

| 臂 | 得分 |
|---|---|
| A_only | 4/5 满分 |
| B_only | 0/5 |
| concatenation | 1/5 满分 |
| **model_only** | **3/5 满分（中位满分）** |
| fusion | 0/5 |

- **天花板污染，按 46 号文阶段 0 规则作废**：握手拒绝/路径校验类规则对裸模型
  可常识猜中。该对不构成任何方向的有效证据（fusion 0/5 在污染对里无意义）。
- 原设计组合 anti-cheat-scoring × sandbox-design-discipline 碰撞四连挂
  （independent 声明不合规 ×2 + not_used 声明不合规 ×2），已换组合；挂单如实记账。

## 第④对 flashpoint-defense-suite × consent-default-deny（constraint-consent-bridge，`6d8cded4`）

| 臂 | 得分 |
|---|---|
| **A_only** | **5/5 满分** |
| **B_only** | 满分（进行中，≥2/2） |
| 其余臂 | 跑批中 |

- **判别性弱定案（双单臂可自解）**：fds 是**合集包**（references 自含 permission
  设计全文），cdp 自含 consent 流程——任一单包材料都覆盖判分期望所需知识。
- 该对无论后续臂结果如何都不构成融合优势证据；作为「母包选择规则」的反例数据
  保留。

## 方法论收获（四对数据提炼，V3 判定的前提清单）

融合臂优势成立的前提（全部由本日数据反例支撑）：
1. **乘积泄漏面**：判分期望须为两包知识的乘积（V2-① 的 12 字段表×三态格式），
   任一单包自含即失效（④）；
2. **非合集母包**：合集包（如 fds）自含多域，单臂可解（④）；
3. **任务规模适中**：材料超出执行模型产物完整性边界时五臂全零（②，flash 边界）；
4. **判分期望锚定引文原文**：可常识猜中的规则不构成泄漏面（③天花板污染）；
5. 碰撞证据引文完整（V1 教训，跨批次复认）。
