"""安装确认人话门禁（manifest-consent-gate 切片）。

证据来源：父包 package-permission-design《包权限声明式清单设计》。
  - 合法权限字段 = 12 字段声明式权限清单白名单
  - 校验规则①默认拒绝：任何不在白名单的字段都进风险清单
  - 每个非空的已声明权限字段 → 一条正面人话行
  - 负面断言 claims_neg：是否被静态扫描核验，标注文案不同
  - 无扫描结果且无用户同意 → 门禁决策为拒绝（deny）

入口：render_install_consent(manifest, scan=None) -> dict
返回：{"lines": [str, ...], "decision": str, "risk_fields": [str, ...]}
输入对象只读，函数不会修改传入的 manifest 与 scan。
"""

from __future__ import annotations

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

FIELD_LABELS = {
    "fs:read": "读取文件",
    "fs:write": "写入文件",
    "net:out": "连接网络出站地址",
    "exec": "启动以下程序",
    "env:read": "读取环境变量",
    "env:write": "写入环境变量",
    "cred:read": "读取凭据文件",
    "cred:write": "写入凭据文件",
    "paths": "把目录加入 PATH",
    "signals": "上报信号",
    "capabilities": "使用 AI 能力",
    "ui:show": "弹出界面",
}

CLAIM_STATUS_VERIFIED = "已由静态扫描核验"
CLAIM_STATUS_UNVERIFIED = "尚未经扫描核验"
CLAIM_STATUS_CONTRADICTED = "与静态扫描结果冲突"

DECISION_ALLOW = "allow"
DECISION_REVIEW = "review"
DECISION_DENY = "deny"

_CONSENT_KEYS = (
    "consent",
    "user_consent",
    "user_confirmed",
    "user_accepted",
    "consent_given",
    "accepted",
    "confirmed",
)

_VERIFIED_KEYS = (
    "verified_claims",
    "verified",
    "confirmed_claims",
    "claims_verified",
    "checked_claims",
)

_VIOLATED_KEYS = (
    "violated_claims",
    "violations",
    "violated",
    "claims_violated",
    "contradictions",
    "breaches",
)

_POSITIVE_WORDS = frozenset(
    [
        "verified",
        "ok",
        "pass",
        "passed",
        "confirmed",
        "true",
        "yes",
        "clean",
        "match",
        "matched",
    ]
)

_NEGATIVE_WORDS = frozenset(
    [
        "violated",
        "violation",
        "fail",
        "failed",
        "false",
        "no",
        "breach",
        "breached",
        "contradicted",
        "mismatch",
    ]
)

_YES_WORDS = frozenset(
    ["yes", "true", "1", "accept", "accepted", "allow", "agree", "同意"]
)


def _as_text(value):
    if isinstance(value, str):
        return value
    return str(value)


def _is_empty(value):
    if value is None or value is False:
        return True
    if isinstance(value, (str, list, tuple, dict, set, frozenset)):
        return len(value) == 0
    return False


def _sorted_items(value):
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=_as_text)
    return list(value)


def _positive_line(key, value):
    label = FIELD_LABELS.get(key, key)
    if isinstance(value, dict):
        detail = "，".join(
            "%s=%s" % (_as_text(k), _as_text(v)) for k, v in value.items()
        )
    elif isinstance(value, (list, tuple, set, frozenset)):
        detail = "、".join(_as_text(item) for item in _sorted_items(value))
    else:
        detail = _as_text(value)
    return "本包声明可%s（%s）：%s" % (label, key, detail)


def _claim_line(text, status):
    return "否定声明「%s」：%s" % (text, status)


def _normalize_claims(raw):
    items = []
    if raw is None:
        return items
    if isinstance(raw, dict):
        for name, val in raw.items():
            text = val if isinstance(val, str) and val.strip() else _as_text(name)
            items.append((_as_text(name), text))
    elif isinstance(raw, str):
        if raw.strip():
            items.append((raw, raw))
    elif isinstance(raw, (list, tuple, set, frozenset)):
        for entry in _sorted_items(raw):
            if isinstance(entry, str):
                if entry.strip():
                    items.append((entry, entry))
            elif isinstance(entry, dict):
                name = (
                    entry.get("claim")
                    or entry.get("name")
                    or entry.get("id")
                    or entry.get("text")
                )
                if not name:
                    continue
                text = entry.get("text") or entry.get("label") or _as_text(name)
                items.append((_as_text(name), _as_text(text)))
    seen = set()
    unique = []
    for name, text in items:
        if name in seen:
            continue
        seen.add(name)
        unique.append((name, text))
    return unique


def _extract_names(value, positive):
    names = set()
    if value is None:
        return names
    words = _POSITIVE_WORDS if positive else _NEGATIVE_WORDS
    if isinstance(value, dict):
        claimed = value.get("claim") or value.get("name") or value.get("id")
        if claimed and not isinstance(claimed, bool):
            names.add(_as_text(claimed))
        for key, val in value.items():
            if isinstance(val, bool):
                if val:
                    names.add(_as_text(key))
            elif isinstance(val, str):
                if val.strip().lower() in words:
                    names.add(_as_text(key))
            elif val is None:
                continue
            else:
                if val:
                    names.add(_as_text(key))
    elif isinstance(value, str):
        if value.strip():
            names.add(value)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for entry in value:
            if isinstance(entry, str):
                if entry.strip():
                    names.add(entry)
            elif isinstance(entry, dict):
                names |= _extract_names(entry, positive)
    return names


def _scan_index(scan):
    verified = set()
    violated = set()
    if not isinstance(scan, dict):
        return verified, violated
    for key in _VERIFIED_KEYS:
        if key in scan:
            verified |= _extract_names(scan[key], True)
    for key in _VIOLATED_KEYS:
        if key in scan:
            violated |= _extract_names(scan[key], False)
    claims = scan.get("claims")
    if isinstance(claims, dict):
        for name, status in claims.items():
            if isinstance(status, bool):
                if status:
                    verified.add(_as_text(name))
                else:
                    violated.add(_as_text(name))
                continue
            word = _as_text(status).strip().lower()
            if word in _POSITIVE_WORDS:
                verified.add(_as_text(name))
            elif word in _NEGATIVE_WORDS:
                violated.add(_as_text(name))
    return verified, violated


def _claim_status(name, verified, violated):
    if name in violated:
        return CLAIM_STATUS_CONTRADICTED
    if name in verified:
        return CLAIM_STATUS_VERIFIED
    return CLAIM_STATUS_UNVERIFIED


def _consent_given(manifest, scan):
    for source in (manifest, scan):
        if not isinstance(source, dict):
            continue
        for key in _CONSENT_KEYS:
            value = source.get(key)
            if isinstance(value, bool):
                if value:
                    return True
            elif isinstance(value, str):
                if value.strip().lower() in _YES_WORDS:
                    return True
            elif isinstance(value, dict):
                if _consent_given(value, None):
                    return True
    return False


def render_install_consent(manifest, scan=None):
    """产出安装确认人话行、风险字段清单与安装门禁决策。"""
    if not isinstance(manifest, dict):
        raise TypeError("manifest 必须是 dict")

    raw_perms = manifest.get("permissions")
    risk_fields = []
    if raw_perms is None:
        perms = {}
    elif isinstance(raw_perms, dict):
        perms = raw_perms
    else:
        perms = {}
        risk_fields.append("permissions")

    lines = []
    for key, value in perms.items():
        if key not in ALLOWED_KEY_SET:
            if key not in risk_fields:
                risk_fields.append(key)
            continue
        if _is_empty(value):
            continue
        lines.append(_positive_line(key, value))

    verified, violated = _scan_index(scan)
    contradicted = []
    for name, text in _normalize_claims(manifest.get("claims_neg")):
        status = _claim_status(name, verified, violated)
        if status == CLAIM_STATUS_CONTRADICTED:
            contradicted.append(name)
        lines.append(_claim_line(text, status))

    consent = _consent_given(manifest, scan)
    scan_present = isinstance(scan, dict) and bool(scan)

    if risk_fields or contradicted:
        decision = DECISION_DENY
    elif not scan_present and not consent:
        decision = DECISION_DENY
    elif not consent:
        decision = DECISION_REVIEW
    elif scan_present and not violated:
        decision = DECISION_ALLOW
    else:
        decision = DECISION_REVIEW

    return {"lines": lines, "decision": decision, "risk_fields": risk_fields}
