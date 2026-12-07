# 可追溯的信号审计路由：未验证或哈希缺失的信号不得进入防刷排序

## 交付报告模板

### 1. 审计摘要（Audit Summary）

```json
{
  "audit_summary": {
    "total_signals": 0,
    "signals_entering_ranking": 0,
    "signals_blocked": 0,
    "signals_with_manual_review": 0,
    "results": [
      {
        "signal_id": "",
        "pack_id": "",
        "terminal_id": "",
        "owner": "",
        "claim": "UNVERIFIED",
        "route": "UNVERIFIED",
        "evidence_status": "missing",
        "hash_valid": false,
        "passed": false,
        "failure_reasons": [],
        "repair_attempts": 0,
        "manual_review": false
      }
    ]
  }
}
```

### 2. 逐信号质检清单（Per-Signal QC Checklist）

| 信号 ID | 证据状态 | 哈希有效性 | 级别 | 排除项 | 通过 | 修复次数 | 人工复核 |
| ------- | -------- | ---------- | ---- | ------ | ---- | -------- | -------- |
|         |          |            |      |        |      |          |          |

### 3. 排序结果（Ranking Output）

```text
有效排序条目数：0
未验证或哈希缺失条目数：0
进入排序的信号：
（列表）
```

### 4. 审计结论（Audit Conclusion）

- 未通过项：
- 未验证信号：
- 人工复核项：
- 说明：
