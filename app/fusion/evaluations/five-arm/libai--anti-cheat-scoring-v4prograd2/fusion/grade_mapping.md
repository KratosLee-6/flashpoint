# 信号级别 → 审计路由映射（grade_mapping.md）

本文件定义每个信号级别的**必读检查项**、**触发信号**和**失败去向**。它是 signal_audit_router.md 的单源映射表，供 signal_audit.py 在运行时加载。

## 级别总览

| 级别 | 触发信号 | 必读检查项 | 失败去向 |
|------|----------|------------|----------|
| SELF_TEST | self 判定记录 | self 判定输出、生成者一致性 | UNVERIFIED |
| SAME_OWNER | owner 已存在 | 已有 owner 记录、terminal_id 一致性 | UNVERIFIED |
| REPEAT | installed 记录 | installed 记录、pack_id 一致性 | UNVERIFIED |
| UNVERIFIED | 无 verify 输出或哈希缺失 | 无 | UNVERIFIED（直接无权重） |
| VERIFIED | verify 输出 + 哈希 | verify 输出、哈希存在且匹配 | UNVERIFIED |
| AUDITED | 审计记录已读 | 完整审计链、证据可追溯 | VERIFIED（降级） |

## 必读检查项定义

### SELF_TEST
- 必须读取 self 判定输出文件。
- 检查判定中的 pack_id 与当前信号一致。
- 检查生成者（author）与信号提交者一致。
- 任一项未读或失败 → 信号停留 UNVERIFIED，不得进入排序。

### SAME_OWNER
- 必须读取已有 owner 记录。
- 检查 terminal_id 与已有记录一致。
- 检查 owner 标识非空。
- 任一项未读或失败 → 信号停留 UNVERIFIED，不得进入排序。

### REPEAT
- 必须读取 installed 记录。
- 检查 pack_id 与 installed 记录一致。
- 检查安装时间早于当前信号时间。
- 任一项未读或失败 → 信号停留 UNVERIFIED，不得进入排序。

### UNVERIFIED
- 不设置任何必读检查项。
- 信号直接标记为无权重，不触发证据读取。
- 任何路由无法完成必读检查的信号都归入此级别。

### VERIFIED
- 必须读取 verify 输出。
- 必须读取哈希字段。
- 检查哈希存在且与 verify 输出中的记录匹配。
- 任一项未读或失败 → 信号停留 UNVERIFIED，不得进入排序。

### AUDITED
- 必须读取完整审计链（从信号产生到当前状态的所有追加记录）。
- 检查每一步证据可追溯。
- 检查无跳过或缺失的检查项。
- 任一环节不可追溯 → 降级为 VERIFIED，重新走 VERIFIED 检查。

## 路由规则

1. 输入信号事件后，先抽取 `pack_id`、`terminal_id`、`owner`、`claim` 和证据来源。
2. 按 `claim` 映射到对应级别；无法映射的 claim 一律归入 UNVERIFIED。
3. 每个级别执行必读检查项；未读或失败即该步未生效。
4. 判定与落盘拆开：先完成所有必读检查，再追加审计记录到 ledger。
5. 排序前执行质检清单：证据、哈希、级别、排除项逐项核对。

## 质检清单（排序前强制）

- [ ] 证据：信号引用的每个证据文件已被读取且内容可解析。
- [ ] 哈希：VERIFIED 及 AUDITED 信号必须有哈希且匹配。
- [ ] 级别：信号级别与映射表一致。
- [ ] 排除项：UNVERIFIED 和哈希缺失条目不得出现在有效排序输入中。

## 失败处理

- 质检失败回修最多 2 次。
- 第 3 次失败标人工复核。
- 审计摘要必须列出未通过项和未验证信号的具体原因，不得仅给综合分。