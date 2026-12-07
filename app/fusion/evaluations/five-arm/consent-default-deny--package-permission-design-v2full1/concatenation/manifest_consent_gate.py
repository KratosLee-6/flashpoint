"""安装确认人话门禁（派生切片 manifest-consent-gate）。

输入：manifest（dict，含 name / version / permissions / claims_neg 等键）与可选 scan（dict | None）。
输出：{"lines": [...], "decision": ..., "risk_fields": [...]}。

设计依据（父包证据原文）：
- 正面人话行格式：`  [✓] {perm_to_human(k)}: {v}`，且只为「已声明且非空」的权限字段出行。
- 负面断言必须由静态检测背书（不能由声明背书）：
    已核验 → `  [✗] NOT {...} (verified by static scan)`
    未核验 → `  [!] NOT {...} (UNVERIFIED — your call)`
- 合法权限字段 = 12 字段白名单；白名单之外的键 = 未知字段 = 列入风险清单并拒。
- 默认拒绝：无扫描结果 / 无用户同意 / 有 critical 越界 → 一律 DENIED（不给 --force 绕过）。
- 对照：无 critical 且待用户确认 → WAITING_USER；已有同意记录 → OK。

本模块只做「渲染 + 判定」：不写文件、不联网、不读环境、不修改入参对象。
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# 常量（全部来自证据引文，不在此处新增语义）
# ---------------------------------------------------------------------------

#: 12 字段声明式权限白名单。白名单之外 = 未知字段 = 越界。
ALLOWED_KEYS = (
    "fs:read",
    "fs:write",
    "net:out",
    "exec",
    "env:read",
    "env:write",
    "cred:read",
    "cred:write",
    "paths",
    "signals",
    "capabilities",
    "ui:show",
)
ALLOWED_KEY_SET = frozenset(ALLOWED_KEYS)

#: 权限字段 → 人话（人话里同时保留原始字段名，便于用户与审计对齐）。
PERM_HUMAN = {
    "fs:read": "读取这些文件",
    "fs:write": "写入这些文件",
    "net:out": "连接这些网络地址",
    "exec": "启动这些程序",
    "env:read": "读取这些环境变量",
    "env:write": "写入这些环境变量",
    "cred:read": "读取凭据文件",
    "cred:write": "写入凭据文件",
    "paths": "把这些目录放进 PATH",
    "signals": "上报这些信号",
    "capabilities": "请求这些能力",
    "ui:show": "弹出这些界面",
}

MARK_POSITIVE = "[✓]"
MARK_NEGATIVE = "[✗]"
MARK_UNVERIFIED = "[!]"

SUFFIX_VERIFIED = " (verified by static scan)"
SUFFIX_UNVERIFIED = " (UNVERIFIED — your call)"

DECISION_DENIED = "DENIED"
DECISION_WAITING = "WAITING_USER"
DECISION_OK = "OK"

UNKNOWN_FIELD_PREFIX = "未知字段："

#: scan 里可能携带的「用户已同意」信号名（同意必须绑内容哈希，由调用方校验）。
CONSENT_KEYS = ("user_consented", "consented", "auto_yes")

# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def _is_empty(value) -> bool:
    """权限字段值是否为空（空列表 / 空字符串 / None / 空 dict 都算未声明）。"""
    if value is None:
        return True
    if isinstance(value, (str, bytes, list, tuple, dict, set, frozenset)):
        return len(value) == 0
    return False


def _fmt_value(value) -> str:
    """按证据引文的 f-string 语义渲染值（列表 → ['a', 'b'] 这种 repr 形态）。"""
    return "{}".format(value)


def perm_to_human(key) -> str:
    """权限字段 → 人话。未知字段也给出可读回退（但未知字段不会出行）。"""
    name = str(key)
    desc = PERM_HUMAN.get(name)
    if desc:
        return "{}（{}）".format(desc, name)
    return name


def claim_to_human(claim) -> str:
    """负面断言 → 人话片段（保持原文，不美化、不改写，避免丢信息）。"""
    if isinstance(claim, str):
        return claim.strip()
    if isinstance(claim, dict):
        parts = []
        for _, v in claim.items():
            if _is_empty(v):
                continue
            if isinstance(v, (list, tuple, set, frozenset)):
                parts.extend(str(x) for x in v)
            else:
                parts.append(str(v))
        return " ".join(parts).strip()
    if isinstance(claim, (list, tuple, set, frozenset)):
        return " ".join(str(x) for x in claim).strip()
    return str(claim).strip()


def _scan_get(scan, key):
    if not isinstance(scan, dict):
        return None
    return scan.get(key)


def _has_critical(scan) -> bool:
    """scan 是否报告了 critical 越界（有 critical = 必拒，任何 --yes 都不能绕过）。"""
    crit = _scan_get(scan, "critical")
    if crit is None:
        return False
    if isinstance(crit, (list, tuple, set, frozenset, dict, str)):
        return len(crit) > 0
    return bool(crit)


def _is_neg_verified(scan, claim) -> bool:
    """负面断言是否被静态扫描背书。

    支持 scan["verified_neg"] 为 dict（claim → bool）或 list/tuple/set（已核验集合）。
    没有扫描结果 / 没列进已核验集合 → 视为未核验（不采信声明）。
    """
    if not isinstance(scan, dict):
        return False

    verified = scan.get("verified_neg")
    if isinstance(verified, dict):
        if claim in verified:
            return bool(verified.get(claim))
        text = str(claim)
        if text in verified:
            return bool(verified.get(text))
        return False
    if isinstance(verified, (list, tuple, set, frozenset)):
        try:
            return claim in verified or str(claim) in verified
        except TypeError:  # 不可哈希的 claim
            return False

    # 兼容「只有未核验名单」的扫描器输出
    unverified = scan.get("unverified_neg")
    if isinstance(unverified, (list, tuple, set, frozenset)):
        try:
            if claim in unverified or str(claim) in unverified:
                return False
        except TypeError:
            return False

    return False


def _has_user_consent(scan) -> bool:
    """是否有用户同意信号。没有用户在场 = 没有同意 = 不装。"""
    if not isinstance(scan, dict):
        return False
    for key in CONSENT_KEYS:
        if scan.get(key):
            return True
    consent = scan.get("consent")
    if isinstance(consent, dict) and consent.get("ok"):
        return True
    return False


# ---------------------------------------------------------------------------
# 主体
# ---------------------------------------------------------------------------


def render_install_consent(manifest, scan=None):
    """渲染安装确认人话清单，并给出默认拒绝的安装门禁决策。

    参数
    ----
    manifest : dict
        包的权限声明（name / version / permissions / claims_neg 等）。只读，不修改。
    scan : dict | None
        静态扫描结果（critical / verified_neg 等）。只读，不修改。None = 没有扫描结果。

    返回
    ----
    dict
        {"lines": [str, ...], "decision": str, "risk_fields": [str, ...]}
        decision ∈ {"DENIED", "WAITING_USER", "OK"}。
    """
    if not isinstance(manifest, dict):
        manifest = {}

    perms = manifest.get("permissions")
    if not isinstance(perms, dict):
        perms = {}

    name = manifest.get("name")
    if _is_empty(name):
        name = manifest.get("pack_id")
    if _is_empty(name):
        name = "(unnamed)"
    version = manifest.get("version")
    if _is_empty(version):
        version = "(unversioned)"

    lines = []
    lines.append("I want to install {} {}.".format(name, version))
    lines.append("This package will:")

    # ---- 风险字段：不在 12 字段白名单里的键（默认拒绝：不认识的字段不放过） ----
    risk_fields = []
    for key in perms:
        if key not in ALLOWED_KEY_SET:
            risk_fields.append(UNKNOWN_FIELD_PREFIX + str(key))

    # ---- 正面人话行：声明了且非空的权限字段才出行 ----
    for key, value in perms.items():
        if key not in ALLOWED_KEY_SET:
            continue
        if _is_empty(value):
            continue
        lines.append(
            "  {} {}: {}".format(MARK_POSITIVE, perm_to_human(key), _fmt_value(value))
        )

    # ---- 负面断言：只能由静态扫描背书，不能由声明背书 ----
    claims = manifest.get("claims_neg")
    if claims is None:
        claims = []
    elif isinstance(claims, (str, dict)):
        claims = [claims]
    elif not isinstance(claims, (list, tuple)):
        claims = list(claims) if hasattr(claims, "__iter__") else [claims]

    for claim in claims:
        if _is_empty(claim):
            continue
        human = claim_to_human(claim)
        if _is_neg_verified(scan, claim):
            lines.append(
                "  {} NOT {}{}".format(MARK_NEGATIVE, human, SUFFIX_VERIFIED)
            )
        else:
            lines.append(
                "  {} NOT {}{}".format(MARK_UNVERIFIED, human, SUFFIX_UNVERIFIED)
            )

    # ---- 门禁决策：默认拒绝 ----
    decision = _decide(scan, risk_fields)

    return {"lines": lines, "decision": decision, "risk_fields": risk_fields}


def _decide(scan, risk_fields):
    """门禁判定。默认拒绝；任何一条成立即拒，不接受绕过。"""
    # 1) critical 越界 = 必拒（--yes 也不行）
    if _has_critical(scan):
        return DECISION_DENIED

    # 2) manifest 里有不认识的字段 = 越界 = 拒
    if risk_fields:
        return DECISION_DENIED

    # 3) 没有扫描结果：无证据 = 无背书 = 默认拒
    if not isinstance(scan, dict) or not scan:
        return DECISION_DENIED

    # 4) 有扫描结果但用户没同意（无交互 = 无同意）= 停在等用户
    if not _has_user_consent(scan):
        return DECISION_WAITING

    # 5) 无 critical、无未知字段、用户已同意（同意须绑内容哈希，由调用方校验）
    return DECISION_OK


#: 语义化别名（与父包 render_consent 对齐的薄封装）。
def render_consent(manifest, scan=None):
    return render_install_consent(manifest, scan)


__all__ = [
    "ALLOWED_KEYS",
    "ALLOWED_KEY_SET",
    "PERM_HUMAN",
    "render_install_consent",
    "render_consent",
    "perm_to_human",
    "claim_to_human",
]


if __name__ == "__main__":  # 手工冒烟：只打印，不落盘
    import json

    _demo_manifest = {
        "name": "your-package",
        "version": "1.0.0",
        "permissions": {
            "fs:read": ["$HOME/.config/yourapp/**"],
            "fs:write": [],
            "net:out": ["api.yourapp.com"],
            "exec": ["python"],
            "env:read": ["YOURAPP_API_KEY"],
            "env:write": [],
            "cred:read": [],
            "cred:write": [],
            "paths": ["$INSTALL_DIR/bin"],
            "signals": ["install", "verify"],
            "capabilities": [],
            "ui:show": [],
            "fs:delete": ["$HOME/**"],
        },
        "claims_neg": ["read your SSH keys", "touch your .env"],
    }

    _demo_scan = {
        "critical": [],
        "verified_neg": {"read your SSH keys": True, "touch your .env": False},
    }

    print(json.dumps(render_install_consent(_demo_manifest, _demo_scan),
                     ensure_ascii=False, indent=2))
    print(json.dumps(render_install_consent(_demo_manifest),
                     ensure_ascii=False, indent=2))
