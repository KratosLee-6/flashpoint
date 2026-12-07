# 交付报告模板（验收信号账本版）

> 本模板用于交付物验收时生成结构化报告，**所有质检结论必须附带分级信号**。
> 分级依据见 `grade_mapping.md`，信号账本落盘与复跑取证规则见 `qc_signal_ledger.py`。

---

## 元信息

| 字段 | 值 |
|---|---|
| 交付物标识 | `<pack_id>` |
| 交付物版本 | `<version>` |
| 报告生成时间 | `<timestamp>` |
| 报告生成终端 | `<terminal_id>` |
| 报告提交人 | `<owner>` |
| 信号账本路径 | `<ledger_path>` |

---

## 一、质检结论总览

| 级别 | 标签 | 本交付物计数 | 是否产生「已达标」结论 |
|---|---|---|---|
| `SELF_TEST` | 🧪 自检 | `<n_self_test>` | ❌ |
| `SAME_OWNER` | 👤 同 owner 复验 | `<n_same_owner>` | ❌ |
| `REPEAT` | 🔁 重复执行 | `<n_repeat>` | ❌ |
| `UNVERIFIED` | ⚠️ 未经验证 | `<n_unverified>` | ❌ |
| `VERIFIED` | ✅ 已验证 | `<n_verified>` | ✅（仅此级及以上可兑现） |
| `AUDITED` | 🏆 审计通过 | `<n_audited>` | ✅ |

**最终判定**：

- [ ] 存在 `VERIFIED` 或 `AUDITED` 信号 → 验收达标
- [ ] 仅有 `SELF_TEST` / `SAME_OWNER` / `REPEAT` / `UNVERIFIED` → 验收不达标，需复跑取证

---

## 二、关键事实与证据

### 2.1 四层清单检查

| 层 | 检查项 | 结果（✅/❌） | 证据类型 | 证据值 |
|---|---|---|---|---|
| L1 语法 | 能解析 / 能导入 | | `<pass/fail>` | `<hash>` |
| L2 逻辑 | 关键路径可执行 | | `<pass/fail>` | `<hash>` |
| L3 行为 | 预期输出匹配 | | `<pass/fail>` | `<hash>` |
| L4 回归 | 旧用例不劣化 | | `<pass/fail>` | `<hash>` |

### 2.2 复跑取证（必须含数值）

```text
复跑命令：<command>
复跑输出摘要：<stdout/stderr 摘要>
数值型证据：SCORE = <数值>（未提供则本行留空并降级）
哈希校验：<sha256>
```

> ⚠️ 若复跑取证无数值型证据，则信号降级为 `UNVERIFIED`。

---

## 三、信号账本记录

```json
{
  "records": [
    {
      "pack_id": "<pack_id>",
      "terminal_id": "<terminal_id>",
      "owner": "<owner>",
      "grade": "<SELF_TEST | SAME_OWNER | REPEAT | UNVERIFIED | VERIFIED | AUDITED>",
      "score": 0.0,
      "evidence_hash": "<hash>",
      "numeric_value": null,
      "weight_source": "<derived | default>",
      "timestamp": "<timestamp>"
    }
  ]
}
```

---

## 四、权重与得分说明

| 评分项 | 权重 | 权重来源 | 本次得分 |
|---|---|---|---|
| 真装 / 验证（VERIFIED+） | `<w_verified>` | `<derived/default>` | `<score_verified>` |
| 点赞 | `<w_like>` | `<derived/default>` | `<score_like>` |
| 收藏 | `<w_save>` | `<derived/default>` | `<score_save>` |
| 评论 | `<w_comment>` | `<derived/default>` | `<score_comment>` |
| 转发 | `<w_share>` | `<derived/default>` | `<score_share>` |

> 边际递减函数：`_sat(n) = log1p(max(0.0, n))`。
> 权重来源为 `default` 时表示样本不足，不硬凑派生权重。

---

## 五、已知残留与风险

- [ ] 自报 `SCORE:` 不可信，需审核抽查（AUDITED）
- [ ] `owner` 自报值未做账号认证
- [ ] 判定与落盘已拆分：本报告中的账本记录由 `qc_signal_ledger.py` 统一落盘，避免重启重复算分

---

## 六、验收人签署

| 验收人 | 角色 | 签署时间 | 备注 |
|---|---|---|---|
| `<auditor>` | 审核 / 抽查 | `<timestamp>` | |