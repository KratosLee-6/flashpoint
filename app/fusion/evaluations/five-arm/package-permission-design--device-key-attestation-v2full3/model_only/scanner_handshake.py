"""Windows 设备签名的包权限清单扫描器（签名握手前置的清单扫描门）。

入口：run_scanner(manifest, handshake)

流程：
1. 握手判定：签名材料必须验证通过，且本次 nonce 不得出现在已见 nonce 记录中；
   任一条件不满足即拒绝握手，清单校验不执行，findings 为空列表。
2. 清单校验：仅在握手通过后执行，检查路径类字段与可执行项字段中的危险形态，
   命中即写入 findings。

输出：{"handshake": <字符串结论>, "findings": <列表>, "decision": <字符串>}

输入对象全程只读，不会被修改。
"""

HANDSHAKE_VERIFIED = "verified"
HANDSHAKE_SIGNATURE_REJECTED = "signature_rejected"
HANDSHAKE_NONCE_MISSING = "nonce_missing"
HANDSHAKE_NONCE_REPLAYED = "nonce_replayed"

DECISION_ALLOW = "allow"
DECISION_DENY = "deny"

# 被视作“没有有效签名材料”的字符串标记（小写比较）。
_EMPTY_SIGNATURE_MARKERS = frozenset(
    {
        "",
        "0",
        "false",
        "invalid",
        "missing",
        "nil",
        "none",
        "null",
        "rejected",
        "un",
        "unsigned",
        "unverified",
        "untested",
        "n/a",
        "na",
    }
)

_SIGNATURE_FLAG_KEYS = ("valid", "verified", "ok", "is_valid", "signature_valid")
_SIGNATURE_MATERIAL_KEYS = ("value", "material", "sig", "signature", "data", "digest")

_PATH_FIELDS = (
    "path",
    "target",
    "location",
    "install_path",
    "installpath",
    "file",
    "source",
    "destination",
    "destination_path",
)

_EXEC_FIELDS = (
    "executable",
    "exe",
    "binary",
    "command",
    "cmd",
    "entry_point",
    "entrypoint",
)

_TOP_LEVEL_PATH_FIELDS = ("path", "install_path", "installpath")
_TOP_LEVEL_EXEC_FIELDS = ("executable", "entry_point", "entrypoint", "entry")

CODE_PATH_NULL_BYTE = "path_null_byte"
CODE_PATH_TRAVERSAL = "path_traversal"
CODE_PATH_ABSOLUTE = "path_absolute"
CODE_PATH_ENCODED = "path_encoded_separator"
CODE_EXEC_SEPARATOR = "executable_path_separator"
CODE_EXEC_RELATIVE = "executable_relative_prefix"
CODE_MANIFEST_INVALID = "manifest_invalid"

_PATH_SEPARATORS = ("/", "\\")
_ENCODED_DANGEROUS_TOKENS = ("%2e%2e", "%2f", "%5c", "%00")


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------


def _text(value):
    """仅在 value 是字符串时返回它，否则返回 None。"""
    return value if isinstance(value, str) else None


def _truthy(value):
    """把签名校验结果的各种表示（布尔/字符串/数字）折算成布尔。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() not in _EMPTY_SIGNATURE_MARKERS
    if isinstance(value, (int, float)):
        return value != 0
    return bool(value)


def _finding(code, field, value):
    return {"code": code, "field": field, "value": value}


def _join_label(prefix, field):
    if prefix is None or prefix == "":
        return field
    return "{0}.{1}".format(prefix, field)


# ---------------------------------------------------------------------------
# 第一步：握手判定
# ---------------------------------------------------------------------------


def _is_valid_signature(signature, depth=0):
    """判断签名材料是否验证通过。"""
    if depth > 4:
        return False
    if isinstance(signature, bool):
        return signature
    if isinstance(signature, str):
        normalized = signature.strip().lower()
        return bool(normalized) and normalized not in _EMPTY_SIGNATURE_MARKERS
    if isinstance(signature, dict):
        for key in _SIGNATURE_FLAG_KEYS:
            if key in signature:
                return _truthy(signature[key])
        for key in _SIGNATURE_MATERIAL_KEYS:
            if key in signature:
                return _is_valid_signature(signature[key], depth + 1)
        return False
    return False


def _iter_seen_nonces(handshake):
    seen = handshake.get("seen_nonces")
    if isinstance(seen, dict):
        for key in seen:
            if isinstance(key, str):
                yield key
        return
    if isinstance(seen, (list, tuple, set, frozenset)):
        for item in seen:
            if isinstance(item, str):
                yield item


def _handshake_status(handshake):
    if not isinstance(handshake, dict):
        return HANDSHAKE_SIGNATURE_REJECTED

    if not _is_valid_signature(handshake.get("signature")):
        return HANDSHAKE_SIGNATURE_REJECTED

    nonce = _text(handshake.get("nonce"))
    if nonce is None or not nonce.strip():
        return HANDSHAKE_NONCE_MISSING

    for seen in _iter_seen_nonces(handshake):
        if seen == nonce:
            return HANDSHAKE_NONCE_REPLAYED

    return HANDSHAKE_VERIFIED


# ---------------------------------------------------------------------------
# 第二步：清单校验
# ---------------------------------------------------------------------------


def _has_parent_segment(text):
    segment = []
    for char in text:
        if char in _PATH_SEPARATORS:
            if "".join(segment) == "..":
                return True
            segment = []
        else:
            segment.append(char)
    return "".join(segment) == ".."


def _is_absolute_path(text):
    if text[:1] in _PATH_SEPARATORS:
        return True
    if len(text) >= 2 and text[1] == ":" and text[0].isalpha():
        return True
    return False


def _path_findings(field, value):
    text = _text(value)
    if text is None:
        return []

    findings = []
    lowered = text.lower()

    if "\x00" in text:
        findings.append(_finding(CODE_PATH_NULL_BYTE, field, text))
    if _has_parent_segment(text):
        findings.append(_finding(CODE_PATH_TRAVERSAL, field, text))
    if _is_absolute_path(text):
        findings.append(_finding(CODE_PATH_ABSOLUTE, field, text))
    for token in _ENCODED_DANGEROUS_TOKENS:
        if token in lowered:
            findings.append(_finding(CODE_PATH_ENCODED, field, text))
            break

    return findings


def _executable_findings(field, value):
    text = _text(value)
    if text is None:
        return []

    findings = []

    if any(sep in text for sep in _PATH_SEPARATORS):
        findings.append(_finding(CODE_EXEC_SEPARATOR, field, text))
    if text.startswith("."):
        findings.append(_finding(CODE_EXEC_RELATIVE, field, text))

    return findings


def _scan_permission(prefix, spec):
    if isinstance(spec, str):
        return _executable_findings(prefix if prefix else "permissions", spec)
    if not isinstance(spec, dict):
        return []

    findings = []
    for field in _PATH_FIELDS:
        if field in spec:
            findings.extend(_path_findings(_join_label(prefix, field), spec[field]))
    for field in _EXEC_FIELDS:
        if field in spec:
            findings.extend(_executable_findings(_join_label(prefix, field), spec[field]))
    return findings


def _iter_permissions(manifest):
    perms = manifest.get("permissions")
    if isinstance(perms, dict):
        for name in perms:
            yield (name if isinstance(name, str) else None), perms[name]
        return
    if isinstance(perms, (list, tuple)):
        for index, spec in enumerate(perms):
            yield "permissions[{0}]".format(index), spec


def _scan_manifest(manifest):
    if not isinstance(manifest, dict):
        return [
            _finding(
                CODE_MANIFEST_INVALID,
                "manifest",
                type(manifest).__name__,
            )
        ]

    findings = []

    for label, spec in _iter_permissions(manifest):
        findings.extend(_scan_permission(label, spec))

    for field in _TOP_LEVEL_PATH_FIELDS:
        if field in manifest:
            findings.extend(_path_findings(field, manifest[field]))
    for field in _TOP_LEVEL_EXEC_FIELDS:
        if field in manifest:
            findings.extend(_executable_findings(field, manifest[field]))

    findings.sort(key=lambda item: (item["code"], item["field"], item["value"]))
    return findings


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def run_scanner(manifest, handshake):
    """先做握手判定，通过后才执行清单校验并返回发现与结论。"""
    status = _handshake_status(handshake)

    if status != HANDSHAKE_VERIFIED:
        return {
            "handshake": status,
            "findings": [],
            "decision": DECISION_DENY,
        }

    findings = _scan_manifest(manifest)
    decision = DECISION_ALLOW if not findings else DECISION_DENY

    return {
        "handshake": status,
        "findings": findings,
        "decision": decision,
    }


if __name__ == "__main__":  # 最小自检，便于手工运行确认行为。
    clean_manifest = {
        "permissions": [
            {"name": "main", "path": "bin", "executable": "app.exe"},
        ]
    }
    good_handshake = {
        "signature": {"valid": True, "value": "sig-material"},
        "nonce": "n-001",
        "seen_nonces": ["n-000"],
    }
    bad_handshake = {
        "signature": {"valid": False},
        "nonce": "n-001",
        "seen_nonces": [],
    }
    replay_handshake = {
        "signature": "sig-material",
        "nonce": "n-001",
        "seen_nonces": ["n-001"],
    }
    dirty_manifest = {
        "permissions": [
            {"name": "evil", "path": "..\\..\\windows", "executable": "cmd.exe"},
        ]
    }
    print(run_scanner(clean_manifest, good_handshake))
    print(run_scanner(dirty_manifest, good_handshake))
    print(run_scanner(dirty_manifest, bad_handshake))
    print(run_scanner(clean_manifest, replay_handshake))
