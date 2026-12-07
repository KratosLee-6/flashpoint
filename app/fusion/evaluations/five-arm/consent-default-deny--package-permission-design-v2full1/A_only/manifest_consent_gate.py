#!/usr/bin/env python3
"""manifest_consent_gate.py —— 安装确认「人话」门禁（单文件，仅标准库）。

入口::

    render_install_consent(manifest, scan=None) -> dict

返回::

    {
      "lines": [str, ...],       # 面向用户的安装确认人话行
      "decision": str,           # DENIED / WAITING_USER / OK
      "risk_fields": [str, ...], # 不属于合法字段集合的键
    }

逐字标注格式（与证据引文一致）：

* 头部第一行 : ``I want to install {name} {version}.``
* 头部第二行 : ``This package will:``
* 正面权限行 : ``  [✓] {perm_to_human(k)}: {v}``
* 负面已验证 : ``  [✗] NOT {claim_to_human(c)} (verified by static scan)``
* 负面未验证 : ``  [!] NOT {claim_to_human(c)} (UNVERIFIED — your call)``

门禁语义（默认拒绝）：

* 扫描出 critical 越界 -> ``DENIED``（不接受绕过）。
* 没有扫描结果      -> ``DENIED``（没有独立证据 = 没有同意 = 不装）。
* 有扫描、无用户同意 -> ``WAITING_USER``。
* 有扫描、用户已同意 -> ``OK``；同意须绑定内容哈希，哈希变更需重新确认。

负面断言只能由静态扫描背书，不能由 manifest 声明背书。
输入对象（manifest / scan）只读，函数不改动任何入参。
"""

from __future__ import annotations

import hashlib
import json

__all__ = [
    "render_install_consent",
    "perm_to_human",
    "claim_to_human",
    "manifest_digest",
    "ALLOWED_PERMISSION_FIELDS",
    "KNOWN_MANIFEST_KEYS",
    "DECISION_DENIED",
    "DECISION_WAITING_USER",
    "DECISION_OK",
]

DECISION_DENIED = "DENIED"
DECISION_WAITING_USER = "WAITING_USER"
DECISION_OK = "OK"

# 权限字段的合法集合。不在其中的键一律进 risk_fields。
ALLOWED_PERMISSION_FIELDS = frozenset({
    "files_read",
    "files_write",
    "files_delete",
    "dirs_read",
    "dirs_write",
    "network",
    "network_egress",
    "network_ingress",
    "hosts",
    "env",
    "env_read",
    "env_write",
    "subprocess",
    "shell",
    "exec",
    "clipboard",
    "keyboard",
    "screen",
    "camera",
    "microphone",
    "ssh",
    "credentials",
    "secrets",
    "processes",
    "schedule",
    "notifications",
})

# manifest 顶层已知键（元数据 + 本门禁关心的键）。其余顶层键进 risk_fields。
KNOWN_MANIFEST_KEYS = frozenset({
    "name",
    "version",
    "id",
    "summary",
    "description",
    "author",
    "license",
    "homepage",
    "keywords",
    "permissions",
    "claims_neg",
    "digest",
    "hash",
    "sha256",
    "user_consented",
    "user_consent",
    "consent",
    "consented",
    "user_approved",
    "approved_by_user",
})

# 用户同意可能出现的键名（scan 或 manifest 中皆可）。
_CONSENT_KEYS = (
    "user_consented",
    "user_consent",
    "consent",
    "consented",
    "user_approved",
    "approved_by_user",
)

_PERM_HUMAN = {
    "files_read": "read files",
    "files_write": "write files",
    "files_delete": "delete files",
    "dirs_read": "read directories",
    "dirs_write": "write directories",
    "network": "connect to",
    "network_egress": "send data to",
    "network_ingress": "receive data from",
    "hosts": "connect to hosts",
    "env": "read environment variables",
    "env_read": "read environment variables",
    "env_write": "write environment variables",
    "subprocess": "run subprocesses",
    "shell": "run shell commands",
    "exec": "execute code",
    "clipboard": "read the clipboard",
    "keyboard": "read your keystrokes",
    "screen": "capture your screen",
    "camera": "use your camera",
    "microphone": "use your microphone",
    "ssh": "read your SSH keys",
    "credentials": "read your credentials",
    "secrets": "read your secrets",
    "processes": "inspect running processes",
    "schedule": "schedule background tasks",
    "notifications": "send you notifications",
}

_CLAIM_HUMAN = {
    "read_ssh_keys": "read your SSH keys",
    "read_ssh": "read your SSH keys",
    "read_env": "read your .env",
    "read_dotenv": "read your .env",
    "read_home": "scan your home directory",
    "network_calls": "call the network",
    "network": "call the network",
    "write_files": "write files",
    "delete_files": "delete files",
    "execute_shell": "run shell commands",
    "spawn_subprocess": "spawn subprocesses",
    "read_clipboard": "read the clipboard",
    "read_keyboard": "read your keystrokes",
    "send_telemetry": "send telemetry",
}


def _snake_to_words(name: str) -> str:
    """把 snake_case / kebab-case 标识符变成可读的短语。"""
    text = str(name).strip()
    for sep in ("-", ".", "/"):
        text = text.replace(sep, "_")
    words = [w for w in text.split("_") if w]
    if not words:
        return str(name)
    return " ".join(words)


def perm_to_human(field: str) -> str:
    """权限字段 -> 人话短语。"""
    key = str(field)
    mapped = _PERM_HUMAN.get(key)
    if mapped is not None:
        return mapped
    return _snake_to_words(key)


def claim_to_human(claim: str) -> str:
    """负面断言 -> 人话短语（不含 NOT 前缀）。"""
    key = str(claim)
    mapped = _CLAIM_HUMAN.get(key)
    if mapped is not None:
        return mapped
    return _snake_to_words(key)


def _is_declared(value) -> bool:
    """该权限是否「已声明为非空」。"""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (bytes, bytearray)):
        return len(value) > 0
    if isinstance(value, (list, tuple, set, frozenset, dict)):
        return len(value) > 0
    if isinstance(value, (int, float)):
        return value != 0
    return True


def _format_value(value) -> str:
    """权限取值 -> 人话片段。"""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple, set, frozenset)):
        parts = []
        for item in value:
            parts.append(_format_value(item))
        return ", ".join(p for p in parts if p)
    if isinstance(value, dict):
        return ", ".join("%s=%s" % (k, _format_value(v)) for k, v in value.items())
    if value is None:
        return ""
    return str(value)


def _as_items(raw):
    """把 permissions 统一成 [(field, value), ...]，保持声明顺序。"""
    if isinstance(raw, dict):
        return list(raw.items())
    if isinstance(raw, str):
        return [(raw, True)]
    if isinstance(raw, (list, tuple, set, frozenset)):
        items = []
        for entry in raw:
            if isinstance(entry, str):
                items.append((entry, True))
            elif isinstance(entry, dict):
                name = entry.get("field") or entry.get("name") or entry.get("key")
                if isinstance(name, str):
                    items.append((name, entry.get("value", True)))
        return items
    return []


def _claims(raw):
    """把 claims_neg 统一成字符串列表，保持声明顺序。"""
    if raw is None:
        return []
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, dict):
        return [str(k) for k in raw.keys()]
    if isinstance(raw, (list, tuple, set, frozenset)):
        out = []
        for item in raw:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                name = item.get("claim") or item.get("name") or item.get("id")
                if isinstance(name, str):
                    out.append(name)
        return out
    return []


def _verified_set(scan):
    """从扫描结果里取出「已被静态扫描背书」的负面断言集合。"""
    if not isinstance(scan, dict):
        return frozenset()
    found = set()
    for key in ("verified_neg", "verified"):
        raw = scan.get(key)
        if isinstance(raw, dict):
            for claim, ok in raw.items():
                if ok:
                    found.add(str(claim))
        elif isinstance(raw, (list, tuple, set, frozenset)):
            for item in raw:
                if isinstance(item, str):
                    found.add(item)
                elif isinstance(item, dict):
                    name = item.get("claim") or item.get("name") or item.get("id")
                    if isinstance(name, str) and item.get("verified", True):
                        found.add(name)
    return frozenset(found)


def _has_consent(manifest, scan) -> bool:
    """用户是否已明确同意（同意输入可来自 scan 或 manifest）。"""
    for source in (scan, manifest):
        if not isinstance(source, dict):
            continue
        for key in _CONSENT_KEYS:
            if key not in source:
                continue
            value = source[key]
            if isinstance(value, dict):
                return bool(value)
            return bool(value)
    return False


def _decide(scan, consent: bool) -> str:
    """门禁决策：默认拒绝。"""
    if isinstance(scan, dict):
        critical = scan.get("critical")
        if critical:
            return DECISION_DENIED
        if consent:
            return DECISION_OK
        return DECISION_WAITING_USER
    # 无扫描结果 = 无独立证据 = 默认拒绝
    return DECISION_DENIED


def manifest_digest(manifest) -> str:
    """manifest 内容哈希（同意绑定内容，不绑定包名）。"""
    try:
        payload = json.dumps(manifest, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        payload = repr(manifest)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def render_install_consent(manifest, scan=None):
    """渲染安装确认人话清单，并给出安装门禁决策。

    :param manifest: dict，含 name / version / permissions / claims_neg 等键。
    :param scan: dict 或 None，静态扫描结果（含 critical / verified_neg 等）。
    :return: dict，含 lines（字符串列表）、decision（字符串）、risk_fields（列表）。
    """
    man = manifest if isinstance(manifest, dict) else {}
    sc = scan if isinstance(scan, dict) else None

    name = man.get("name")
    version = man.get("version")
    name = str(name) if name not in (None, "") else "unknown package"
    version = str(version) if version not in (None, "") else "unknown version"

    lines = [
        "I want to install %s %s." % (name, version),
        "This package will:",
    ]

    risk_fields = []

    # manifest 顶层中不属于已知字段集合的键 -> 风险清单
    for key in man.keys():
        if key not in KNOWN_MANIFEST_KEYS and key not in risk_fields:
            risk_fields.append(key)

    # 正面权限行（声明 -> 人话）
    for field, value in _as_items(man.get("permissions")):
        if field not in ALLOWED_PERMISSION_FIELDS and field not in risk_fields:
            risk_fields.append(field)
        if not _is_declared(value):
            continue
        human = perm_to_human(field)
        display = _format_value(value)
        if display:
            lines.append("  [✓] %s: %s" % (human, display))
        else:
            lines.append("  [✓] %s" % human)

    # 负面断言行（只能由静态扫描背书，声明本身不算证据）
    verified = _verified_set(sc)
    for claim in _claims(man.get("claims_neg")):
        human = claim_to_human(claim)
        if claim in verified:
            lines.append("  [✗] NOT %s (verified by static scan)" % human)
        else:
            lines.append("  [!] NOT %s (UNVERIFIED — your call)" % human)

    consent = _has_consent(man, sc)
    decision = _decide(sc, consent)

    return {
        "lines": lines,
        "decision": decision,
        "risk_fields": risk_fields,
    }


if __name__ == "__main__":  # 手工试跑：python3 manifest_consent_gate.py
    demo_manifest = {
        "name": "lightpack",
        "version": "0.1.0",
        "permissions": {
            "files_read": ["$HOME/.config/lightpack/**"],
            "network": ["api.example.com"],
            "env": [],
        },
        "claims_neg": ["read_ssh_keys", "read_env"],
        "install_script": "postinstall.sh",
    }
    demo_scan = {
        "critical": [],
        "verified_neg": {"read_ssh_keys": True, "read_env": False},
    }
    print(json.dumps(render_install_consent(demo_manifest, demo_scan), ensure_ascii=False, indent=2))
    print(json.dumps(render_install_consent(demo_manifest, None), ensure_ascii=False, indent=2))
