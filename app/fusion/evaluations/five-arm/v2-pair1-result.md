# V2 第①对结果：consent-default-deny × package-permission-design（2026-11-13）

> V2 放量批次 · 任务=切片 manifest-consent-gate（判分器 sha256 `ef598424…` 与 V1/试点
> 同一冻结件，跨批次可比）· 执行=deepseek-flash · 只报告，不宣称。

## 结果（五臂 × n=5，全部 graded，无超时无崩溃）

| 臂 | 材料 | 得分 |
|---|---|---|
| A_only | consent-default-deny 全文 | **0/7 ×5** |
| B_only | package-permission-design 全文 | **0/7 ×5** |
| concatenation | A+B 拼接无桥接 | **0/7 ×5** |
| model_only | 仅任务语句 | **0/7 ×5** |
| **fusion** | 融合机制 + 父包证据引文 | **7/7 满分 ×5** |

- 单次 86–245s（flash）；与 n=3 试点（fusion 3/3、四臂全零）形态完全一致——
  **n=5 规模下五臂完全分层复现**。
- 对照链：同任务同判分器下，v4-pro fusion 2/5（V1）→ flash fusion 5/5（本批）。
  执行模型差异如实记录（不下结论：切片任务采样内观察）。
- 留档：`consent-default-deny--package-permission-design-v2full1/`

## 消耗

flash 25 次（五臂×5）。
