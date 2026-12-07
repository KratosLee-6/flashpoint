"""manifest_consent_gate.py

安装确认「人话门禁」（派生切片 manifest-consent-gate）。

输入：
    manifest —— 包的权限声明（dict），含 name / version / permissions /
                claims_neg 等键。
    scan     —— 可选的静态扫描结果（dict）或 None。

输出：
    dict，含 lines（人话行列表）、decision（门禁决策）、risk_fields（风险字段）。

逐字沿用父包证据引文的 12 字段声明式权限清单标签：

    fs:read      允许读取的文件/目录 glob
    fs:write     允许写入的文件/目录 glob
    net:out      允许的网络出站域名/IP
    exec         允许起的可执行文件名
    env:read     允许读的环境变量名
    env:write    允许写的环境变量名
    cred:read    允许读凭据文件（极敏感）
    cred:write   允许写凭据（几乎不该有）
    paths        安装后可被列入 PATH 的目录
    signals      允许上报的信号类别
    capabilities 声明需要哪些 AI 能力
    ui:show      允许弹哪些 UI（极少）

证据引文要点：
    - 「加在一起 12 字段」
    - 「任何不在白名单的字段都拒」
    - 「默认拒绝（Default Deny）」
    - 「声明之外的代码动作 = critical 越界」
    - 「cred:read/write 应默认全空，有值说明这个包要高权限，必须走审计」

本模块只读输入，绝不修改 manifest / scan。
"""

from __future__ import annotations

__all__ = [
    "render_install_consent",
    "FIELD_ORDER",
    "ALLOWED_KEYS",
    "FIELD_LABELS",
    "DECISION_ALLOW",
    "DECISION_DENY",
]

# 12 字段的合法集合，顺序即人话行的呈现顺序。
FIELD_ORDER = (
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

ALLOWED_KEYS = frozenset(FIELD_ORDER)

# 人话标签：逐字取自权限清单表格的「含义」列。
FIELD_LABELS = {
    "fs:read": "允许读取的文件/目录",
    "fs:write": "允许写入的文件/目录",
    "net:out": "允许的网络出站域名/IP",
    "exec": "允许起的可执行文件名",
    "env:read": "允许读的环境变量名",
    "env:write": "允许写的环境变量名",
    "cred:read": "允许读凭据文件（极敏感）",
    "cred:write": "允许写凭据（几乎不该有）",
    "paths": "安装后可被列入 PATH 的目录",
    "signals": "允许上报的信号类别",
    "capabilities": "声明需要哪些 AI 能力",
    "ui:show": "允许弹的 UI",
}

DECISION_ALLOW = "allow"
DECISION_DENY = "deny"

CLAIM_LABEL = "负面断言"

# 负面断言的三态标注文案。
MARK_VERIFIED = "✅ 已核验"
MARK_VIOLATED = "❌ 已越界"
MARK_UNVERIFIED = "⚠️ 未核验"

KIND_SEP = "："
VALUE_SEP = "、"
CLAIM_SEP = " "

# 用户同意（显式输入）可能出现的键名。
CONSENT_KEYS = (
    "consent",
    "user_consent",
    "user_agreed",
    "confirmed",
    "user_confirmed",
    "approved",
)

CONSENT_TRUE_STRINGS = (
    "true",
    "yes",
    "y",
    "1",
    "ok",
    "granted",
    "allow",
    "agree",
    "agreed",
    "同意",
    "已同意",
    "确认",
    "已确认",
)

# 扫描结果里可能表示「已核验」/「越界」的键名。
SCAN_VERIFIED_KEYS = (
    "verified_claims",
    "claims_verified",
    "verified",
    "confirmed_claims",
    "claims_confirmed",
)

SCAN_VIOLATED_KEYS = (
    "violations",
    "violated_claims",
    "claims_violated",
    "critical",
    "out_of_bounds",
    "escapes",
    "unknown_actions",
    "unclaimed",
)


def _texts(value):
    """把一个声明值摊平成字符串列表（保持原值文本，不做语义改写）。"""
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, bool):
        return [str(value)]
    if isinstance(value, dict):
        out = []
        for key, sub in value.items():
            out.extend(_texts(key))
            out.extend(_texts(sub))
        return out
    if isinstance(value, (list, tuple, set, frozenset)):
        out = []
        for item in value:
            out.extend(_texts(item))
        return out
    return [str(value)]


def _scan_tokens(scan):
    """抽取扫描结果中的「已核验断言」与「越界动作」文本。"""
    verified = []
    violated = []
    if not isinstance(scan, dict):
        return verified, violated
    for key in SCAN_VERIFIED_KEYS:
        verified.extend(_texts(scan.get(key)))
    for key in SCAN_VIOLATED_KEYS:
        violated.extend(_texts(scan.get(key)))
    return verified, violated


def _matches(claim, tokens):
    """断言是否命中某组文本（等值，或断言文本被包含在命中文本中）。"""
    needle = claim.strip().lower()
    if not needle:
        return False
    for token in tokens:
        hay = token.strip().lower()
        if not hay:
            continue
        if hay == needle or needle in hay:
            return True
    return False


def _flag_truthy(value):
    """把「同意」类输入解释成布尔（只读，不改动原对象）。"""
    if value is True:
        return True
    if value is False or value is None:
        return False
    if isinstance(value, dict):
        for key in CONSENT_KEYS:
            if _flag_truthy(value.get(key)):
                return True
        return _flag_truthy(value.get("granted"))
    if isinstance(value, str):
        return value.strip().lower() in CONSENT_TRUE_STRINGS
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == 1
    return False


def _has_consent(manifest, scan):
    """是否拿到显式的用户同意输入。"""
    for source in (manifest, scan):
        if not isinstance(source, dict):
            continue
        for key in CONSENT_KEYS:
            if _flag_truthy(source.get(key)):
                return True
    return False


def _claim_mark(claim, verified, violated):
    """负面断言的三态标注：越界 > 已核验 > 未核验。"""
    if _matches(claim, violated):
        return MARK_VIOLATED
    if _matches(claim, verified):
        return MARK_VERIFIED
    return MARK_UNVERIFIED


def render_install_consent(manifest, scan=None):
    """把权限声明渲染成安装确认人话行，并给出安装门禁决策。

    参数：
        manifest —— dict（含 name / version / permissions / claims_neg 等键）
        scan     —— dict 或 None

    返回：
        {"lines": [...], "decision": "allow"|"deny", "risk_fields": [...]}
    """
    man = manifest if isinstance(manifest, dict) else {}
    scan_obj = scan if isinstance(scan, dict) else None

    perms = man.get("permissions")
    if not isinstance(perms, dict):
        perms = {}

    lines = []
    risk_fields = []

    # ① 默认拒绝：任何不在白名单的字段都拒，并列进风险清单。
    for key in perms:
        if key in ALLOWED_KEYS:
            continue
        if key in risk_fields:
            continue
        risk_fields.append(key)

    # ② 每个已声明为非空的权限字段，给一条正面人话行。
    for key in FIELD_ORDER:
        if key not in perms:
            continue
        values = _texts(perms.get(key))
        if not values:
            continue
        lines.append(
            FIELD_LABELS[key]
            + "（"
            + key
            + "）"
            + KIND_SEP
            + VALUE_SEP.join(values)
        )

    # ③ 负面断言：按扫描核验与否给出不同标注。
    verified, violated = _scan_tokens(scan_obj)
    for claim in _texts(man.get("claims_neg")):
        mark = _claim_mark(claim, verified, violated)
        lines.append(CLAIM_LABEL + KIND_SEP + claim + CLAIM_SEP + mark)

    # ④ 门禁决策：默认拒绝；只有「合法字段 + 无越界 + 有扫描 + 有用户同意」才放行。
    decision = DECISION_DENY
    if not risk_fields and not violated and scan_obj is not None:
        if _has_consent(man, scan_obj):
            decision = DECISION_ALLOW

    return {
        "lines": lines,
        "decision": decision,
        "risk_fields": risk_fields,
    }


if __name__ == "__main__":
    import json

    demo_manifest = {
        "name": "Your Package",
        "version": "1.0.0",
        "permissions": {
            "fs:read": ["$HOME/.config/yourapp/**"],
            "fs:write": ["$INSTALL_DIR/data/**"],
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
            "fs:teleport": ["$HOME/.ssh/**"],
        },
        "claims_neg": ["不读凭据文件", "不上传用户文件"],
    }
    demo_scan = {
        "verified_claims": ["不读凭据文件"],
        "violations": [{"claim": "不上传用户文件", "kind": "net:out"}],
    }

    print(json.dumps(render_install_consent(demo_manifest, demo_scan),
                     ensure_ascii=False, indent=2))
    print(json.dumps(render_install_consent(demo_manifest),
                     ensure_ascii=False, indent=2))
