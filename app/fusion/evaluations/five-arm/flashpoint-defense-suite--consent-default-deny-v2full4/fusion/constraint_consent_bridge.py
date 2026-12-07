"""约束预检 + 负面断言门（派生切片 constraint-consent-bridge）。

入口：bridge_consent(manifest, scan) -> dict

设计要点：
1. 先用包权限约束（未知字段 / glob 边界 / exec 白名单 / 凭据默认空 /
   capabilities 已知清单）预检 manifest.permissions，不合法的字段形态直接
   生成 critical 级别的错误。
2. 把约束结果与静态扫描结果合并：只有两个来源都确认的负面声明才进入
   verified_neg，其余一律标记为 UNVERIFIED。
3. 合并后的 critical 非空即直接拒绝，且不可覆盖（no_override=True）；
   否则进入用户确认流程。
4. 全程只读入参，不修改 manifest 与 scan。
"""

from __future__ import annotations

__all__ = [
    "bridge_consent",
    "claim_to_human",
    "ALLOWED_KEYS",
    "KNOWN_EXECS",
    "KNOWN_CAPABILITIES",
    "CREDENTIAL_KEYS",
]

# permissions 里允许出现的字段
ALLOWED_KEYS = frozenset({
    "fs_read",
    "fs_write",
    "net",
    "exec",
    "credentials",
    "capabilities",
})

# 需要做 glob 形态校验的字段
GLOB_KEYS = ("fs_read", "fs_write")

# 允许被调用的可执行程序白名单
KNOWN_EXECS = frozenset({
    "bash",
    "cat",
    "curl",
    "git",
    "grep",
    "node",
    "npm",
    "python",
    "python3",
    "rg",
    "sh",
    "tar",
    "unzip",
    "zip",
})

# 允许声明的能力清单
KNOWN_CAPABILITIES = frozenset({
    "env.read",
    "fs.read",
    "fs.write",
    "net.dns",
    "net.http",
    "proc.spawn",
    "scheduler.cron",
    "ui.notify",
})

# 凭据字段允许的子键
CREDENTIAL_KEYS = frozenset({"env", "files", "tokens", "keychain"})


def _as_list(value):
    """把字段值规整成列表副本（不触碰原对象）。"""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _glob_errors(pattern):
    """按包权限设计里的约束逐条产出 glob 形态错误。"""
    if not isinstance(pattern, str):
        yield f"非法 glob：{pattern!r}"
        return
    if not pattern or pattern in [".", "..", "/"]:
        yield f"非法 glob：{pattern!r}"
    if "**" in pattern and not pattern.endswith("/**") and not pattern.endswith("/**/*"):
        yield f"双星必须配 / 目录边界：{pattern}"


def _exec_errors(entry):
    """exec 条目必须落在白名单上，且不得含向上穿越。"""
    if not isinstance(entry, str) or not entry.strip():
        yield f"未授权的 exec：{entry!r}"
        return
    raw = entry.strip()
    normalized = raw.replace("\\", "/")
    if "/" in normalized:
        parts = [p for p in normalized.split("/") if p not in ("", ".")]
        if any(p == ".." for p in parts):
            yield f"未授权的 exec：{entry!r}"
            return
        base = parts[-1] if parts else ""
    else:
        base = normalized
    if base not in KNOWN_EXECS:
        yield f"未授权的 exec：{entry!r}"


def _credential_findings(creds, scope="credentials"):
    """凭据字段：子键必须已知，且取值默认为空。"""
    if not isinstance(creds, dict):
        yield ("critical", f"凭据字段必须是映射：{creds!r}", scope)
        return
    for key in creds:
        if key not in CREDENTIAL_KEYS:
            yield ("critical", f"未知凭据字段：{key}", scope)
            continue
        if _as_list(creds[key]):
            yield ("critical", f"凭据字段必须默认为空：{key}", scope)


def _check_permissions(manifest):
    """对 manifest.permissions 跑五项约束校验，返回 (severity, message, scope)。"""
    findings = []
    if not isinstance(manifest, dict):
        findings.append(("critical", "manifest 必须是映射", "manifest"))
        return findings
    perms = manifest.get("permissions")
    if perms is None:
        perms = {}
    if not isinstance(perms, dict):
        findings.append(("critical", "permissions 必须是映射", "permissions"))
        return findings

    # 1) 未知字段
    for key in perms:
        if key not in ALLOWED_KEYS:
            findings.append(("critical", f"未知字段：{key}", key if isinstance(key, str) else "permissions"))

    # 2) glob 边界
    for key in GLOB_KEYS:
        if key not in perms:
            continue
        for pattern in _as_list(perms[key]):
            for message in _glob_errors(pattern):
                findings.append(("critical", message, key))

    # 3) exec 路径与白名单
    if "exec" in perms:
        for entry in _as_list(perms["exec"]):
            for message in _exec_errors(entry):
                findings.append(("critical", message, "exec"))

    # 4) 凭据字段默认空
    if "credentials" in perms:
        for severity, message, scope in _credential_findings(perms["credentials"]):
            findings.append((severity, message, scope))

    # 5) capabilities 来自已知清单
    if "capabilities" in perms:
        for cap in _as_list(perms["capabilities"]):
            if not isinstance(cap, str) or cap not in KNOWN_CAPABILITIES:
                findings.append(("high", f"未知能力：{cap!r}", "capabilities"))

    return findings


def _claim_scope(claim):
    """负面声明的作用域（冒号前的字段名）。"""
    if not isinstance(claim, str):
        return None
    head, sep, _tail = claim.partition(":")
    if sep:
        return head.strip()
    return claim.strip()


def claim_to_human(claim):
    """把声明键翻成人话。"""
    if not isinstance(claim, str):
        return str(claim)
    text = claim.strip()
    if not text:
        return text
    head, sep, tail = text.partition(":")
    if sep and head.strip() and tail.strip():
        return f"{head.strip().replace('_', ' ')} {tail.strip()}"
    return text.replace("_", " ")


def _critical_desc(item):
    """critical 条目可能是 dict，也可能已经是字符串。"""
    if isinstance(item, dict):
        for key in ("desc", "message", "detail", "why"):
            if key in item and item[key]:
                return str(item[key])
        return str(item)
    return str(item)


def bridge_consent(manifest, scan):
    """约束预检 + 负面断言门。

    manifest: dict，含 permissions、claims_neg 等键。
    scan: dict（含 critical、verified_neg 等键）或 None。
    返回 dict：errors / warnings / lines / status / why / no_override /
    critical / verified_neg / unverified_neg。
    """
    findings = _check_permissions(manifest)

    errors = [message for _severity, message, _scope in findings]
    warnings = [message for severity, message, _scope in findings if severity != "critical"]

    scan_critical = []
    scan_verified = {}
    if isinstance(scan, dict):
        for item in _as_list(scan.get("critical")):
            scan_critical.append(_critical_desc(item))
        raw_verified = scan.get("verified_neg")
        if isinstance(raw_verified, dict):
            scan_verified = dict(raw_verified)

    failed_scopes = set()
    constraint_critical = []
    for severity, message, scope in findings:
        if severity == "critical":
            constraint_critical.append(message)
            if scope is not None:
                failed_scopes.add(scope)

    critical = []
    for desc in scan_critical:
        critical.append({"desc": desc, "source": "static_scan"})
    for message in constraint_critical:
        critical.append({"desc": message, "source": "manifest_constraint"})

    claims = _as_list(manifest.get("claims_neg")) if isinstance(manifest, dict) else []

    lines = []
    verified_neg = {}
    unverified_neg = []
    for claim in claims:
        scope = _claim_scope(claim)
        confirmed_by_scan = bool(scan_verified.get(claim))
        confirmed_by_constraints = scope is None or scope not in failed_scopes
        okay = confirmed_by_scan and confirmed_by_constraints
        human = claim_to_human(claim)
        try:
            verified_neg[claim] = okay
        except TypeError:
            # 非哈希的声明键：只影响展示，不影响判定
            pass
        if okay:
            lines.append(f"  [✗] NOT {human} (verified by static scan)")
        else:
            lines.append(f"  [!] NOT {human} (UNVERIFIED — your call)")
            unverified_neg.append(claim)

    if critical:
        status = "DENIED"
        why = "scan found " + critical[0]["desc"]
        no_override = True
    else:
        status = "AWAITING_CONFIRMATION"
        why = None
        no_override = False

    return {
        "errors": errors,
        "warnings": warnings,
        "lines": lines,
        "status": status,
        "why": why,
        "no_override": no_override,
        "critical": critical,
        "verified_neg": verified_neg,
        "unverified_neg": unverified_neg,
    }


if __name__ == "__main__":
    demo_manifest = {
        "permissions": {
            "fs_read": ["src/**"],
            "fs_write": ["."],
            "exec": ["python3"],
            "credentials": {"env": []},
            "capabilities": ["fs.read"],
        },
        "claims_neg": ["telemetry:outbound", "net:tracker.example"],
    }
    demo_scan = {
        "critical": [],
        "verified_neg": {"telemetry:outbound": True},
    }
    result = bridge_consent(demo_manifest, demo_scan)
    print(result["status"], result["no_override"])
    for message in result["errors"]:
        print(message)
    for line in result["lines"]:
        print(line)
