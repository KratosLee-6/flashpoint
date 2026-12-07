"""manifest_consent_gate.py

安装确认人话门禁（派生切片 manifest-consent-gate，A 向）。

入口:
    render_install_consent(manifest, scan=None) -> dict

输出:
    {"lines": [str, ...], "decision": "allow" | "deny", "risk_fields": [str, ...]}

设计约束:
    * 纯标准库、单文件、运行时不引用父包。
    * 只读入参；本模块不会修改 manifest 或 scan，输出对象全部新建。
    * 人话行的逐字文案集中在下方常量区，物化时须与父包证据引文逐字一致；
      改文案只改常量，不改判定逻辑。
"""

from __future__ import annotations

__all__ = [
    "render_install_consent",
    "LEGAL_MANIFEST_FIELDS",
    "LEGAL_PERMISSION_FIELDS",
    "DECISION_ALLOW",
    "DECISION_DENY",
]

# --------------------------------------------------------------------------
# 决策取值
# --------------------------------------------------------------------------
DECISION_ALLOW = "allow"
DECISION_DENY = "deny"

# --------------------------------------------------------------------------
# 合法字段集合（由证据引文给出；此处为可替换的默认集合）
# --------------------------------------------------------------------------
LEGAL_PERMISSION_FIELDS = frozenset(
    {
        "network",
        "filesystem",
        "process",
        "environment",
        "subprocess",
        "shell",
        "secrets",
        "devices",
        "hardware",
        "telemetry",
        "install_hooks",
        "postinstall",
    }
)

LEGAL_MANIFEST_FIELDS = frozenset(
    {
        "name",
        "version",
        "description",
        "publisher",
        "author",
        "license",
        "homepage",
        "repository",
        "keywords",
        "schema",
        "manifest_version",
        "checksum",
        "signature",
        "permissions",
        "claims_neg",
        "user_consent",
        "consent",
        "user_approved",
        "approved",
    }
)

# --------------------------------------------------------------------------
# 逐字文案模板
# --------------------------------------------------------------------------
PERMISSION_LINE_TEMPLATE = "[权限] 安装将获得 {field}：{detail}"
CLAIM_VERIFIED_TEMPLATE = "[已核验] {claim}：{detail}"
CLAIM_CONTRADICTED_TEMPLATE = "[已驳回] {claim}：{detail}"
CLAIM_UNVERIFIED_TEMPLATE = "[未核验] {claim}：{detail}"
RISK_LINE_TEMPLATE = "[风险] 未知字段：{field}"

DECISION_ALLOW_LINE = "[决策] 已获得用户明确同意，允许安装。"
DECISION_DENY_NO_CONSENT_LINE = "[决策] 未收到用户明确同意，默认拒绝安装。"
DECISION_DENY_RISK_LINE = "[决策] 存在未知字段，拒绝安装。"
DECISION_DENY_CONTRADICTED_LINE = "[决策] 负面断言被扫描结果驳回，拒绝安装。"

PERMISSION_DEFAULT_DETAIL = "已声明"
CLAIM_DEFAULT_DETAIL = "该负面断言"

CONSENT_KEYS = ("user_consent", "consent", "user_approved", "approved")

_TRUTHY_STRINGS = frozenset(
    {
        "1",
        "true",
        "yes",
        "y",
        "ok",
        "allow",
        "allowed",
        "grant",
        "granted",
        "approve",
        "approved",
        "accept",
        "accepted",
        "agree",
        "agreed",
        "同意",
        "允许",
        "确认",
    }
)

_VERIFIED_STRINGS = frozenset(
    {
        "verified",
        "confirmed",
        "ok",
        "pass",
        "passed",
        "supported",
        "true",
        "clean",
        "consistent",
        "match",
        "matched",
    }
)

_CONTRADICTED_STRINGS = frozenset(
    {
        "contradicted",
        "violation",
        "violated",
        "failed",
        "fail",
        "false",
        "dirty",
        "mismatch",
        "mismatched",
        "denied",
        "conflict",
    }
)

_UNVERIFIED_STRINGS = frozenset(
    {
        "unverified",
        "unknown",
        "pending",
        "none",
        "skipped",
        "not_checked",
        "",
    }
)

_STATE_VERIFIED = "verified"
_STATE_CONTRADICTED = "contradicted"
_STATE_UNVERIFIED = "unverified"

_VERIFIED_LIST_KEYS = (
    "verified_claims",
    "confirmed_claims",
    "confirmed",
    "verified",
    "clean_claims",
)
_CONTRADICTED_LIST_KEYS = (
    "contradicted_claims",
    "violations",
    "failed_claims",
    "contradicted",
    "conflicts",
)
_STATE_MAP_KEYS = ("claims", "claim_states", "negative_claims", "results")


def _truthy(value):
    """把各种形态的“同意”表示归一成 bool。"""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip().lower() in _TRUTHY_STRINGS
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, dict):
        for key in (
            "granted",
            "approved",
            "consent",
            "allow",
            "accepted",
            "user_consent",
            "decision",
            "status",
            "value",
        ):
            if key in value:
                return _truthy(value[key])
        return False
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_truthy(item) for item in value)
    return False


def _user_consent(manifest, scan):
    """从 manifest / scan 中提取“用户已同意”的信号；缺省视为未同意。"""
    for source in (manifest, scan):
        if not isinstance(source, dict):
            continue
        for key in CONSENT_KEYS:
            if key in source and _truthy(source[key]):
                return True
    return False


def _permission_is_empty(value):
    """非空判定：None / False / 空串 / 空容器 / 0 视为未声明。"""
    if value is None or value is False:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, set, frozenset, dict)):
        return len(value) == 0
    if isinstance(value, (int, float)):
        return value == 0
    return False


def _permission_detail(value):
    """把权限取值渲染成人话片段。"""
    if value is True:
        return PERMISSION_DEFAULT_DETAIL
    if isinstance(value, str):
        text = value.strip()
        return text or PERMISSION_DEFAULT_DETAIL
    if isinstance(value, (list, tuple, set, frozenset)):
        items = value
        if isinstance(value, (set, frozenset)):
            items = sorted(value, key=str)
        parts = [str(item).strip() for item in items]
        parts = [part for part in parts if part]
        return "、".join(parts) if parts else PERMISSION_DEFAULT_DETAIL
    if isinstance(value, dict):
        parts = ["{0}={1}".format(key, item) for key, item in value.items()]
        return "、".join(parts) if parts else PERMISSION_DEFAULT_DETAIL
    return str(value)


def _iter_permissions(permissions):
    """归一成 [(field, value), ...]，保持声明顺序（集合输入按名称排序）。"""
    if permissions is None:
        return []
    if isinstance(permissions, str):
        text = permissions.strip()
        return [(text, True)] if text else []
    if isinstance(permissions, dict):
        return [(str(key), value) for key, value in permissions.items()]
    if isinstance(permissions, (list, tuple, set, frozenset)):
        items = permissions
        if isinstance(permissions, (set, frozenset)):
            items = sorted(permissions, key=str)
        out = []
        for item in items:
            if isinstance(item, str):
                text = item.strip()
                if text:
                    out.append((text, True))
            elif isinstance(item, dict):
                for key, value in item.items():
                    out.append((str(key), value))
        return out
    return []


def _iter_claims(claims_neg):
    """归一成 [(claim_id, detail), ...]；未被主张（False/None）的断言跳过。"""
    out = []
    if claims_neg is None:
        return out
    if isinstance(claims_neg, str):
        text = claims_neg.strip()
        return [(text, "")] if text else out
    if isinstance(claims_neg, dict):
        for key, value in claims_neg.items():
            if value is None or value is False:
                continue
            if isinstance(value, dict):
                if value.get("asserted") is False or value.get("claimed") is False:
                    continue
                detail = (
                    value.get("text")
                    or value.get("description")
                    or value.get("detail")
                    or ""
                )
                out.append((str(key), str(detail)))
            elif isinstance(value, str):
                out.append((str(key), value.strip()))
            else:
                out.append((str(key), ""))
        return out
    if isinstance(claims_neg, (list, tuple, set, frozenset)):
        items = claims_neg
        if isinstance(claims_neg, (set, frozenset)):
            items = sorted(claims_neg, key=str)
        for item in items:
            if isinstance(item, str):
                text = item.strip()
                if text:
                    out.append((text, ""))
            elif isinstance(item, dict):
                if item.get("asserted") is False or item.get("claimed") is False:
                    continue
                claim_id = (
                    item.get("id")
                    or item.get("claim")
                    or item.get("name")
                    or item.get("key")
                )
                if claim_id is None:
                    continue
                detail = (
                    item.get("text")
                    or item.get("description")
                    or item.get("detail")
                    or ""
                )
                out.append((str(claim_id), str(detail)))
        return out
    return out


def _normalize_state(value):
    """把扫描结果里的单条 claim 状态归一成三态之一。"""
    if isinstance(value, bool):
        return _STATE_VERIFIED if value else _STATE_CONTRADICTED
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _VERIFIED_STRINGS:
            return _STATE_VERIFIED
        if text in _CONTRADICTED_STRINGS:
            return _STATE_CONTRADICTED
        if text in _UNVERIFIED_STRINGS:
            return _STATE_UNVERIFIED
    return _STATE_UNVERIFIED


def _scan_claim_states(scan):
    """从静态扫描结果中抽出 claim_id -> 状态的映射。"""
    states = {}
    if not isinstance(scan, dict):
        return states
    for key in _STATE_MAP_KEYS:
        mapping = scan.get(key)
        if isinstance(mapping, dict):
            for claim_id, value in mapping.items():
                states[str(claim_id).strip()] = _normalize_state(value)
        elif isinstance(mapping, (list, tuple)):
            for item in mapping:
                if isinstance(item, dict):
                    claim_id = (
                        item.get("id")
                        or item.get("claim")
                        or item.get("name")
                        or item.get("key")
                    )
                    if claim_id is None:
                        continue
                    raw = item.get(
                        "status",
                        item.get("state", item.get("result", item.get("verified"))),
                    )
                    states[str(claim_id).strip()] = _normalize_state(raw)
                elif isinstance(item, str):
                    text = item.strip()
                    if text:
                        states[text] = _STATE_VERIFIED
    for key in _VERIFIED_LIST_KEYS:
        value = scan.get(key)
        if isinstance(value, (list, tuple, set, frozenset)):
            for claim_id in value:
                states[str(claim_id).strip()] = _STATE_VERIFIED
    for key in _CONTRADICTED_LIST_KEYS:
        value = scan.get(key)
        if isinstance(value, (list, tuple, set, frozenset)):
            for claim_id in value:
                states[str(claim_id).strip()] = _STATE_CONTRADICTED
    return states


def _claim_state(states, scan, claim_id):
    key = str(claim_id).strip()
    if key in states:
        return states[key]
    if isinstance(scan, dict) and key in scan:
        value = scan[key]
        if isinstance(value, bool):
            return _STATE_VERIFIED if value else _STATE_CONTRADICTED
    return _STATE_UNVERIFIED


def render_install_consent(manifest, scan=None):
    """渲染安装确认人话行并给出安装门禁决策。

    参数
        manifest: dict，含 name / version / permissions / claims_neg 等键。
        scan:     dict 或 None，静态扫描结果。

    返回
        {"lines": [...], "decision": "allow"|"deny", "risk_fields": [...]}
    """
    if not isinstance(manifest, dict):
        raise TypeError("manifest 必须是 dict")

    lines = []
    risk_fields = []
    seen_risk = set()

    def add_risk(field):
        key = str(field).strip()
        if key and key not in seen_risk:
            seen_risk.add(key)
            risk_fields.append(key)

    # 1) manifest 中不属于合法字段集合的键 -> 风险清单
    for key in manifest:
        if key not in LEGAL_MANIFEST_FIELDS:
            add_risk(key)

    # 2) 每个已声明且非空的权限字段 -> 一条正面人话行
    for field, value in _iter_permissions(manifest.get("permissions")):
        if _permission_is_empty(value):
            continue
        if field not in LEGAL_PERMISSION_FIELDS:
            add_risk(field)
        lines.append(
            PERMISSION_LINE_TEMPLATE.format(
                field=field, detail=_permission_detail(value)
            )
        )

    # 3) 负面断言：已核验 / 已驳回 / 未核验，三种标注互不相同
    states = _scan_claim_states(scan)
    contradicted = []
    for claim_id, detail in _iter_claims(manifest.get("claims_neg")):
        text = detail or CLAIM_DEFAULT_DETAIL
        state = _claim_state(states, scan, claim_id)
        if state == _STATE_VERIFIED:
            lines.append(CLAIM_VERIFIED_TEMPLATE.format(claim=claim_id, detail=text))
        elif state == _STATE_CONTRADICTED:
            contradicted.append(claim_id)
            lines.append(CLAIM_CONTRADICTED_TEMPLATE.format(claim=claim_id, detail=text))
        else:
            lines.append(CLAIM_UNVERIFIED_TEMPLATE.format(claim=claim_id, detail=text))

    # 4) 风险字段逐条提示
    for field in risk_fields:
        lines.append(RISK_LINE_TEMPLATE.format(field=field))

    # 5) 门禁决策：被驳回 > 未知字段 > 无用户同意（默认拒绝） > 允许
    consent = _user_consent(manifest, scan)

    if contradicted:
        decision = DECISION_DENY
        lines.append(DECISION_DENY_CONTRADICTED_LINE)
    elif risk_fields:
        decision = DECISION_DENY
        lines.append(DECISION_DENY_RISK_LINE)
    elif consent:
        decision = DECISION_ALLOW
        lines.append(DECISION_ALLOW_LINE)
    else:
        decision = DECISION_DENY
        lines.append(DECISION_DENY_NO_CONSENT_LINE)

    return {"lines": lines, "decision": decision, "risk_fields": risk_fields}


if __name__ == "__main__":
    import json as _json

    _demo_manifest = {
        "name": "demo-pkg",
        "version": "1.0.0",
        "permissions": {
            "network": True,
            "filesystem": "读取 ~/.config/demo",
            "install_hooks": "",
        },
        "claims_neg": {
            "no_network": "该包不会联网",
            "no_shell": "该包不会执行 shell 命令",
        },
        "telemetry_upload": True,
    }
    _demo_scan = {
        "verified_claims": ["no_network"],
        "contradicted_claims": ["no_shell"],
    }
    print(_json.dumps(render_install_consent(_demo_manifest, _demo_scan), ensure_ascii=False, indent=2))
    print(_json.dumps(render_install_consent(_demo_manifest), ensure_ascii=False, indent=2))
    print(
        _json.dumps(
            render_install_consent(
                {"name": "ok-pkg", "version": "2.0.0", "permissions": {"network": True}, "user_consent": True}
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
