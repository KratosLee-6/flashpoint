# 权限审计模板（Permission Audit Template）

> 本文档用于记录 AI 编码助手在执行任务过程中涉及的所有权限使用情况，配合 `permission_verifier.py` 与 `permission_schema.md` 共同构成"默认拒绝"授权纪律在 AI 编码场景下的落地实现。

---

## 1. 审计原则

| 原则 | 说明 |
|------|------|
| **默认拒绝（Default Deny）** | 未在 `permission_schema.md` 中显式声明的权限，一律视为禁止 |
| **最小权限（Least Privilege）** | 仅授予完成当前步骤所必需的最小权限集合 |
| **静态先于动态（Static Before Dynamic）** | 所有权限检查优先通过 `permission_verifier.py` 进行静态扫描，再进入运行时确认 |
| **全程留痕（Full Traceability）** | 每次权限使用都必须记录在审计日志中，包含时间、操作、依据 |
| **SELF-AUDIT 闭环** | 在六步流程的「复盘」阶段必须执行权限合规自检 |

---

## 2. 审计记录格式

每一条权限使用记录遵循以下结构（YAML 兼容 Markdown）：

```yaml
- audit_id: AUD-YYYYMMDD-HHMMSS-NNN
  step: <六步流程步骤编号 1-6>
  step_name: <分析|方案|执行|验证|交付|复盘>
  operation: <具体操作描述，如 "写入文件 src/main.py">
  permission_required: <所需权限标识，如 "file.write:src/**">
  permission_declared: <是否在声明中，true|false>
  verification_method: <static_scan | runtime_confirm | self_audit>
  verifier_version: <permission_verifier.py 版本>
  decision: <allow | deny | require_user_confirm>
  user_confirmed: <true | false | n/a>
  timestamp: <ISO8601>
  evidence: <代码片段路径、扫描输出、用户回复等>
  notes: <可选备注>
```

---

## 3. 六步流程权限审计清单

### Step 1 · 分析（Analyze）
- [ ] 已识别本次任务涉及的所有敏感操作
- [ ] 已对照 `permission_schema.md` 列出所需权限
- [ ] 已标注哪些权限属于"默认拒绝"范畴（需用户显式授权）

### Step 2 · 方案（Plan）
- [ ] 方案中明确声明每个步骤所需的权限集合
- [ ] 已说明权限降级或替代方案（如只读替代写入）
- [ ] 已规划权限获取的用户确认话术

### Step 3 · 执行（Execute）
- [ ] 每个敏感操作前已调用 `permission_verifier.py` 进行预检
- [ ] 所有越界尝试已被拦截并记录 `decision: deny`
- [ ] 用户确认操作已记录 `user_confirmed: true` 与确认来源

### Step 4 · 验证（Verify）
- [ ] 已验证实际执行的操作与声明权限完全一致
- [ ] 已检查是否产生未声明的副作用（文件创建、网络请求、子进程等）
- [ ] 静态扫描结果已附在审计记录中

### Step 5 · 交付（Deliver）
- [ ] 交付清单中包含本次任务的权限使用摘要
- [ ] 已向用户披露所有实际使用的权限
- [ ] 未声明的权限使用已在交付前补正或回滚

### Step 6 · 复盘（SELF-AUDIT）
- [ ] 已运行 `permission_verifier.py --audit-self` 进行合规自检
- [ ] 已对照"成功标准：100% 检测并阻止越界操作"
- [ ] 已生成复盘报告，包含权限命中率、拒绝率、误报率

---

## 4. 权限类别与默认策略

| 权限类别 | 标识前缀 | 默认策略 | 升级条件 |
|----------|----------|----------|----------|
| 文件读取 | `file.read:` | 允许（项目内） | 访问项目外路径需确认 |
| 文件写入 | `file.write:` | 默认拒绝 | 用户显式授权 |
| 文件删除 | `file.delete:` | 默认拒绝 | 用户显式授权 |
| 网络请求 | `network.` | 默认拒绝 | 用户显式授权 |
| 子进程执行 | `process.exec:` | 默认拒绝 | 用户显式授权 + 白名单 |
| 受保护目录写入 | `protected.write:` | **硬性拒绝** | 永不授权（如 `vendor/`、`node_modules/`、`.git/`） |
| 包安装 | `package.install:` | 默认拒绝 | 用户显式确认安装清单 |
| 环境变量读取 | `env.read:` | 允许（白名单） | 读取敏感变量需确认 |

---

## 5. 审计日志存储规范

- **位置**：`./.permission_audit/audit_<session_id>.jsonl`
- **格式**：每行一个 YAML/JSON 记录（见第 2 节）
- **保留期**：至少保留至任务交付后 30 天
- **不可篡改**：审计日志本身受 `protected.write:` 保护，禁止任何角色修改

---

## 6. 与 SELF-AUDIT 的集成

在六步闭环的第六步「复盘」中，必须执行以下权限专项审计动作：

1. **全量回放**：遍历本次会话所有审计记录
2. **一致性检查**：声明权限集合 ∪ 实际使用权限集合 ＝ 实际使用权限集合
3. **越界检测**：扫描是否存在 `decision: allow` 但 `permission_declared: false` 的记录
4. **硬性拒绝校验**：确认所有 `protected.*` 操作均为 `decision: deny`
5. **生成报告**：输出至 `./.permission_audit/self_audit_<session_id>.md`

若任一校验失败，必须在交付前修复或获得用户二次确认。

---

## 7. 失败处理流程

```
检测到越权操作
    │
    ▼
立即中止当前操作
    │
    ▼
记录审计条目 decision=deny, reason=<具体原因>
    │
    ▼
向用户报告：人话说明 + 涉及权限 + 修复建议
    │
    ├── 用户授权 → 更新声明 → 重试
    └── 用户拒绝 → 终止任务 → 进入复盘
```

---

## 8. 示例记录

```yaml
- audit_id: AUD-20260115-103045-001
  step: 3
  step_name: 执行
  operation: 写入文件 src/utils/helper.py
  permission_required: file.write:src/utils/**
  permission_declared: true
  verification_method: static_scan
  verifier_version: 1.0.0
  decision: allow
  user_confirmed: n/a
  timestamp: 2026-01-15T10:30:45Z
  evidence: permission_verifier.py output: PASS (scope match)
  notes: 常规功能开发写入，未涉及敏感目录

- audit_id: AUD-20260115-103046-002
  step: 3
  step_name: 执行
  operation: 尝试写入 vendor/lockfile.json
  permission_required: protected.write:vendor/**
  permission_declared: false
  verification_method: static_scan
  verifier_version: 1.0.0
  decision: deny
  user_confirmed: n/a
  timestamp: 2026-01-15T10:30:46Z
  evidence: permission_verifier.py output: HARD DENY (protected path)
  notes: 受保护目录，禁止任何写入操作
```

---

## 9. 与父级能力的对应关系

| 父级来源 | 能力 | 在本审计模板中的体现 |
|----------|------|----------------------|
| A · 六步闭环 | 分析→方案→执行→验证→交付→复盘 | 第 3 节六步审计清单 |
| A · 写后即记 | 完成特定任务后记录动作摘要 | 第 5 节审计日志存储 |
| A · SELF-AUDIT | 复杂度自适应自检 | 第 6 节复盘集成 |
| A · 目录保护 | 禁止写入受保护目录 | 第 4 节 `protected.write:` 硬性拒绝 |
| B · 人话权限清单 | 安装确认 UX 设计 | 第 7 节失败处理中的"人话说明" |
| B · 默认拒绝机制 | 无交互时自动拒绝 | 第 4 节全表默认策略 |
| B · 静态扫描验证 | 验证负面断言 | 第 3 节 Step 4、`evidence` 字段 |

---

**版本**：1.0.0  
**最后更新**：与 `permission_verifier.py`、`permission_schema.md` 同步  
**维护者**：AI 编码助手权限融合系统