# 权限声明格式规范 (Permission Schema)

## 1. 设计哲学

本规范遵循"**默认拒绝 (Deny-by-Default)**"的授权纪律。任何 AI 编码助手在进行权限声明时，必须明确列出所有需要访问的资源、目标、副作用和验证步骤。未明确声明的能力视为**拒绝执行**。

核心原则：
- **最小权限原则**：仅申请完成任务所必需的最小权限集合
- **显式优于隐式**：所有权限必须在声明中显式列出，不接受隐式授权
- **可验证性**：每项权限必须配有可执行的静态验证方法
- **可审计性**：所有权限使用必须可追溯、可复盘

---

## 3. 权限声明格式 (Permission Manifest)

权限声明使用 YAML 格式，文件命名为 `permission.yaml`，放置于项目根目录。

### 3.1 顶层结构

```yaml
manifest_version: "1.0.0"
agent_id: "<string>"               # 助手唯一标识
task_id: "<string>"                 # 当前任务唯一标识
created_at: "<ISO8601>"             # 声明创建时间
expires_at: "<ISO8601>"             # 声明过期时间（可选）

permissions:                        # 权限条目列表
  - id: <F-permission-id>
    resource: <F-resource-spec>
    actions: <F-action-list>
    justification: "<string>"
    static_check: <F-static-check>
    runtime_check: <F-runtime-check>

constraints:                        # 全局约束
  deny_paths: <F-deny-paths>        # 绝对禁止路径
  deny_actions: <F-deny-actions>    # 绝对禁止动作
  require_confirmation: <F-confirm-list>

audit:                             # 审计要求
  log_path: "<F-string>"
  self_audit: <F-self-audit-config>
  six_step_loop: <F-six-step-config>
```

### 3.2 字段规范

#### 3.2.1 权限条目格式 `<F-permission-id>`

```yaml
- id: "perm_<uuid8>"                # 权限唯一标识，格式 perm_<8字符>
  resource: <F-resource-spec>       # 见 3.2.2
  actions: <F-action-list>           # 见 3.2.3
  justification: "<string>"         # 申请理由，50-500 字符
  static_check: <F-static-check>    # 见 3.2.4
  runtime_check: <F-runtime-check>  # 见 3.2.5
  scope: "session" | "transient"    # 权限生命周期
  rollback: "<string>"              # 回滚方案描述（可选）
```

#### 3.2.2 资源规约 `<F-resource-spec>`

```yaml
resource:
  type: "file" | "directory" | "network" | "process" | "env" | "memory"
  pattern: "<glob或URL或正则>"       # 匹配模式
  absolute_only: <boolean>            # 是否禁止相对路径
  max_size_bytes: <integer>          # 大小上限（可选）
  allowed_mime: <F-mime-list>        # MIME 类型白名单（可选）
```

#### 3.2.3 动作清单 `<F-action-list>`

```yaml
actions:
  - "read"                           # 读取
  - "write"                          # 写入
  - "append"                         # 追加
  - "delete"                         # 删除
  - "execute"                        # 执行
  - "create"                         # 创建
  - "list"                           # 列出
  - "modify_metadata"                # 修改元数据
```

#### 3.2.4 静态检查规约 `<F-static-check>`

```yaml
static_check:
  method: "path_glob" | "regex" | "ast_parse" | "import_audit" | "custom"
  rule: "<string>"                   # 静态验证规则表达式
  on_violation: "abort" | "warn" | "log"  # 违反时行为
  expected_match: "allow" | "deny"   # 期望匹配结果
```

#### 3.2.5 运行时检查规约 `<F-runtime-check>`

```yaml
runtime_check:
  enabled: <boolean>
  hook: "<callable_name>"            # 运行时钩子名称
  conditions:
    - "<expression>"                 # 运行时条件表达式
  timeout_ms: <integer>              # 超时时间
  on_block: "abort" | "rollback" | "skip"
```

### 3.3 约束清单格式

#### 3.3.1 禁止路径 `<F-deny-paths>`

```yaml
deny_paths:
  - pattern: "**/node_modules/**"
    reason: "受保护目录，禁止直接写入"
  - pattern: "**/vendor/**"
    reason: "受保护目录，禁止直接写入"
  - pattern: "**/.git/**"
    reason: "版本控制目录，禁止直接操作"
  - pattern: "**/.env"
    reason: "环境变量文件，禁止直接读取"
  - pattern: "**/secrets/**"
    reason: "密钥目录，绝对禁止访问"
```

#### 3.3.2 禁止动作 `<F-deny-actions>`

```yaml
deny_actions:
  - action: "delete"`    ` `           `  ` `     `
    scope: "**/*"`        ` 不能删除任何文件，除非显式声明`
  - action: "execute"`
    scope: "network_external"`
    reason: "禁止执行外部网络请求，除非显式声明"`
```

#### 3.3.3 确认清单 `<F-confirm-list>`

```yaml
require_confirmation:
  - action: "delete"`
    threshold: "any"`                # 任何删除都需确认`
  - action: "write"`
    threshold_bytes: 1048576           # 写入超过 1MB 需确认
  - action: "execute"`
    scope: "process_spawn"           # 启动新进程需确认
```

### 3.4 审计配置

#### 3.4.1 自审计配置 `<F-self-audit-config>`

```yaml
self_audit:
  level: "minimal" | "standard" | "strict"
  triggers:
    - "task_completion"
    - "permission_boundary_cross"
    - "anomaly_detected"
  outputs:
    - "permission_audit.md"
    - ".audit/log_<timestamp>.json"
```

#### 3.4.2 六步闭环配置 `<F-six-step-config>`

```yaml
six_step_loop:
  enabled: true
  steps:
      1.  `analyze_permissions`: "分析用户请求，识别所需权限"
      2.  `consistency_check`: "检查权限声明与代码行为一致性"
      3.  `static_scan`: "执行静态扫描验证权限边界"
      4.  `runtime_confirm`: "执行敏感操作前进行权限确认"
      5.  `usage_logging`: "记录所有权限使用情况"
      6.  `compliance_verify`: "SELF-AUDIT 验证权限合规性"
  enforce_all_steps: true`
```

---

## 4. 权限验证算法 (Permission Verification Algorithm)

权限验证层 `permission_verifier.py` 实现的核心理算法：

```
function verify_operation(operation, manifest):
    # 阶段一：默认拒绝
    if operation not in declared in manifest.permissions:
        return DENY("operation_not_declared")
    
    # 阶段二：资源匹配
    perm = find_matching_permission(operation, manifest)
    if not matches_resource(operation.target, perm.resource):
        return DENY("resource_out_of_scope")
    
    # 阶段三：动作匹配
    if operation.action not in perm.actions:
        return DENY("action_not_permitted")
    
    # 阶段四：全局约束检查
    if matches_deny_path(operation.target, manifest.constraints):
        return DENY("path_in_deny_list")
    if operation.action in manifest.constraints.deny_actions:
        return DENY("action_globally_denied")
    
    # 阶段五：静态验证
    result = run_static_check(perm.static_check, operation)
    if result.verdict == "violation":
        return DENY("static_check_failed")
    
    # 阶段六：运行时确认（如需要）
    if perm.runtime_check.enabled:
        if not runtime_confirm(perm.runtime_check, operation):
            return DENY("runtime_confirmation_failed")
    
    # 阶段七：人类确认（敏感操作）
    if requires_human_confirmation(operation, manifest):
        if not human_confirm(operation):
            return DENY("human_denied")
    
    # 全部通过
    return ALLOW(operation)
```

---

## 5. 错误码规范

| 错误码 | 含义 | 是否可重试 |
|--------|------|------------|
| `PERM_001` | 操作未在权限清单中声明 | 否，需补充声明 |
| `PERM_002` | 资源超出声明范围 | 否，需扩展资源 |
| `PERM_003` | 动作不在许可清单中 | 否，需补充动作 |
| `PERM_004` | 路径在禁止清单中 | 否，禁止绕过 |
| `PERM_005` | 动作为全局禁止 | 否，绝对禁止 |
| `PERM_006` | 静态检查失败 | 否，需修复代码 |
| `PERM_007` | 运行时确认失败 | 可，需用户介入 |
| `PERM_008` | 人类拒绝确认 | 否 |
| `PERM_009` | 权限声明已过期 | 是，需续期 |
| `PERM_010` | 权限清单格式错误 | 否，需修正声明 |

---

## 6. 与六步闭环流程的集成

| 闭环阶段 | 权限层介入点 |
|---------|---------------|
| 分析 | 扫描用户请求，提取所需权限候选集 |
| 方案 | 生成权限声明初稿，提交验证 |
| 执行 | 每个操作调用 verify_operation() |
| 验证 | 静态扫描 + 运行时确认双重验证 |
| 交付 | 生成权限使用报告 |
| 复盘 | SELF-AUDIT 检查权限合规性 |

---

## 7. 默认拒绝示例

以下操作即使有权限声明，也默认拒绝，需特殊豁免：

1.  删除任何文件（除非 `scope: "session"` 且 `<F-confirm>` 确认）
3.  修改 `package.json` 的依赖版本
5.  写入受保护目录（node_modules、vendor、.git 等）
6.  执行未列入白名单的二进制文件
8.  网络请求到未列入白名单的域名

---

## 8. 版本演进

-  **v1.0.0** (当前)：基础权限声明格式、静态验证、运行时确认
-  **v1.1.0** (计划)：支持权限继承、临时权限授予
-  **v2.0.0** (规划)：支持分布式权限联邦、跨会话审计
