#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""manifest_consent_gate.py —— 安装确认人话门禁（单文件，仅标准库）。

用法::

    from manifest_consent_gate import render_install_consent

    out = render_install_consent(manifest, scan)
    print("\n".join(out["lines"]))
    print(out["decision"], out["risk_fields"])

入口
----
``render_install_consent(manifest, scan=None)``

* ``manifest``：dict，含 ``name`` / ``version`` / ``permissions``，可选 ``claims_neg``。
* ``scan``：dict 或 None，静态扫描结果（``verified_neg`` / ``critical`` / ``high``）。

返回::

    {
      "lines": [...],            # 面向用户的安装确认人话行
      "decision": "DENIED" | "WAITING_USER" | "OK",
      "risk_fields": [...],      # 不属于合法权限字段集合的键
      "why": "...",              # 决策原因（人话）
      "no_override": bool,       # True 表示 auto_yes / --yes 都不能绕过
      "manifest_digest": "...",  # 内容哈希（同意绑哈希，不绑包名）
    }

人话行逐字格式
--------------
* 抬头：``I want to install <name> <version>.``
* 分栏：``This package will:``
* 正面：``  [✓] <human>: <value>``      —— 只对「已声明且非空」的合法权限字段
* 负面（静态扫描核验过）：``  [✗] NOT <claim> (verified by static scan)``
* 负面（未被核验）：      ``  [!] NOT <claim> (UNVERIFIED — your call)``

门禁规则
--------
* 有 critical 越界 → ``DENIED``（``no_override=True``，--yes 也不能绕过）
* 有 high 越界且未 auto_yes → ``DENIED``
* 同意记录的内容哈希 == 当前 manifest 哈希 → ``OK``
* 哈希变了 → ``WAITING_USER``（重新确认，挡住「干净包升级加后门」）
* 没有扫描结果且没有用户同意 → ``DENIED``（默认拒绝）
* 没有 TTY / 非交互 → ``DENIED``
* 其余 → ``WAITING_USER``

本模块不修改传入的 ``manifest`` 与 ``scan``。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple

__all__ = [
    "ALLOWED_PERMISSION_KEYS",
    "PERM_HUMAN",
    "DENIED",
    "WAITING_USER",
    "OK",
    "perm_to_human",
    "claim_to_human",
    "manifest_digest",
    "render_install_consent",
    "render_consent_text",
]

#: 门禁决策取值（集合与判定条件来自父包证据引文）
DENIED = "DENIED"
WAITING_USER = "WAITING_USER"
OK = "OK"

#: 12 个声明式权限字段 —— 合法字段集合，之外的键一律进风险清单。
ALLOWED_PERMISSION_KEYS = (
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

_ALLOWED_SET = frozenset(ALLOWED_PERMISSION_KEYS)

#: 权限字段 → 人话短语（用于 ``  [✓] <human>: <value>`` 行）
PERM_HUMAN = {
    "fs:read": "read these files",
    "fs:write": "write these files",
    "net:out": "connect to these hosts",
    "exec": "run these programs",
    "env:read": "read these environment variables",
    "env:write": "write these environment variables",
    "cred:read": "read these credential files",
    "cred:write": "write these credential files",
    "paths": "put these directories on PATH",
    "signals": "report these signal categories",
    "capabilities": "use these AI capabilities",
    "ui:show": "show these UI elements",
}


# ---------------------------------------------------------------------------
# 小工具：只读访问、非空判定、文本化
# ---------------------------------------------------------------------------


def _is_declared(value: Any) -> bool:
    """字段是否「已声明且非空」。"""

    if value is None or value is False:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, frozenset, dict)):
        return len(value) > 0
    if isinstance(value, (int, float)):
        return value != 0
    return True


def _first_text(*candidates: Any) -> str:
    """取第一个非空字符串候选。"""

    for item in candidates:
        if item is None:
            continue
        text = item if isinstance(item, str) else str(item)
        if text.strip():
            return text
    return ""


def _as_list(value: Any) -> List[Any]:
    """把 ``critical`` / ``high`` 这类字段统一成列表（只读，不改原对象）。"""

    if value is None:
        return []
    if isinstance(value, (list, tuple, set, frozenset)):
        return [item for item in value]
    if isinstance(value, Mapping):
        return [key for key, flag in value.items() if flag]
    return [value]


def _describe(item: Any) -> str:
    """把一条越界记录变成一句人话。"""

    if isinstance(item, Mapping):
        for key in ("desc", "description", "why", "detail", "type", "kind", "id", "field", "rule"):
            candidate = item.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate
        try:
            return json.dumps(item, sort_keys=True, default=str)
        except (TypeError, ValueError):
            return str(item)
    return str(item)


# ---------------------------------------------------------------------------
# 人话标注
# ---------------------------------------------------------------------------


def perm_to_human(key: str) -> str:
    """权限字段 → 人话标注（人话短语 + 原字段名，机器可读又读得懂）。"""

    name = str(key)
    phrase = PERM_HUMAN.get(name)
    if phrase is None:
        phrase = "use %s" % name
    return "%s (%s)" % (phrase, name)


def claim_to_human(claim: Any) -> str:
    """负面断言 → 人话标注（断言原文逐字保留，不改写）。"""

    if claim is None:
        return ""
    text = claim if isinstance(claim, str) else str(claim)
    return text.strip() or text


# ---------------------------------------------------------------------------
# 负面断言：只认静态扫描的背书，不认声明
# ---------------------------------------------------------------------------


def _single_claim_from_mapping(mapping: Mapping) -> Optional[str]:
    """若这个 dict 本身是一条断言对象，取出断言文本。"""

    for key in ("claim", "text", "statement", "id", "name"):
        candidate = mapping.get(key)
        if isinstance(candidate, str) and candidate.strip():
            return candidate
    return None


def _raw_claims(raw: Any) -> Iterator[Any]:
    """把 ``claims_neg`` 的多种写法摊平成断言序列。"""

    if raw is None:
        return
    if isinstance(raw, str):
        yield raw
        return
    if isinstance(raw, Mapping):
        single = _single_claim_from_mapping(raw)
        if single is not None:
            yield single
            return
        for key, flag in raw.items():
            if flag is False or flag is None:
                continue
            yield key
        return
    if isinstance(raw, (list, tuple, set, frozenset)):
        for item in raw:
            if item is None:
                continue
            if isinstance(item, Mapping):
                single = _single_claim_from_mapping(item)
                if single is not None:
                    yield single
                continue
            yield item
        return
    yield raw


def _iter_claims(raw: Any) -> Iterator[str]:
    """去重、去空白后的断言文本序列。"""

    seen = set()
    for item in _raw_claims(raw):
        text = claim_to_human(item)
        if not text or text in seen:
            continue
        seen.add(text)
        yield text


def _claim_keys(claim: str) -> List[str]:
    """断言文本的可能键写法（原样 / 去空白 / 下划线换空格 / 小写）。"""

    base = str(claim)
    variants = [
        base,
        base.strip(),
        base.replace("_", " "),
        base.replace("-", " "),
        base.replace(" ", "_"),
        base.strip().lower(),
    ]
    ordered: List[str] = []
    for item in variants:
        if item and item not in ordered:
            ordered.append(item)
    return ordered


def _lookup_flag(blob: Any, claim: str) -> Optional[bool]:
    """在扫描结果里查这条断言核验与否；查不到返回 None（= 未核验）。"""

    if blob is None:
        return None
    keys = _claim_keys(claim)
    if isinstance(blob, Mapping):
        for key in keys:
            if key in blob:
                return bool(blob[key])
        return None
    if isinstance(blob, (list, tuple, set, frozenset)):
        pool = set()
        for item in blob:
            pool.add(item if isinstance(item, str) else str(item))
        for key in keys:
            if key in pool:
                return True
        return None
    return None


def _is_verified(scan: Any, claim: str) -> bool:
    """负面断言是否被静态扫描背书（声明本身不算背书）。"""

    if not isinstance(scan, Mapping):
        return False
    for field in ("verified_neg", "verified"):
        flag = _lookup_flag(scan.get(field), claim)
        if flag is not None:
            return bool(flag)
    return False


# ---------------------------------------------------------------------------
# 同意绑内容哈希，不绑包名
# ---------------------------------------------------------------------------


def manifest_digest(manifest: Mapping) -> str:
    """manifest 内容哈希（sha256 前 32 位，sort_keys 规范化）。"""

    try:
        payload = json.dumps(manifest, sort_keys=True)
    except (TypeError, ValueError):
        payload = json.dumps(manifest, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def _consent_state(consent: Any, digest: str) -> str:
    """同意状态：``none`` / ``current`` / ``stale``。"""

    if consent is None or consent is False:
        return "none"
    if consent is True:
        return "current"
    if isinstance(consent, Mapping):
        stored = consent.get("digest")
        if not stored:
            stored = consent.get("hash")
        if not stored:
            stored = consent.get("sha256")
        if not stored:
            if consent.get("consented") is True:
                return "current"
            return "none"
        return "current" if str(stored) == digest else "stale"
    if isinstance(consent, str):
        text = consent.strip()
        if not text:
            return "none"
        return "current" if text == digest else "stale"
    return "none"


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def render_install_consent(
    manifest: Mapping,
    scan: Optional[Mapping] = None,
    *,
    consent: Any = None,
    auto_yes: bool = False,
    interactive: bool = True,
) -> Dict[str, Any]:
    """渲染安装确认人话清单 + 风险字段清单 + 安装门禁决策。

    参数
    ----
    manifest : dict
        包权限声明，含 ``name`` / ``version`` / ``permissions``，可选 ``claims_neg``。
    scan : dict | None
        静态扫描结果，可选键 ``verified_neg`` / ``critical`` / ``high``。
    consent : Any
        已存的同意记录（``{"digest": ...}``、digest 字符串或 True）。默认无同意。
    auto_yes : bool
        自动通过未越界检查；**不能**绕过 critical 越界。
    interactive : bool
        是否有 TTY / 用户在场；无交互默认拒绝。

    返回
    ----
    dict
        ``lines`` / ``decision`` / ``risk_fields`` / ``why`` / ``no_override`` /
        ``manifest_digest``。传入对象不被修改。
    """

    if not isinstance(manifest, Mapping):
        raise TypeError("manifest 必须是 dict（Mapping）")
    if scan is not None and not isinstance(scan, Mapping):
        raise TypeError("scan 必须是 dict 或 None")

    # 只读：任何派生结构都是新对象，不回写入参。
    name = _first_text(manifest.get("name"), manifest.get("pack_id"), "<unnamed>")
    version = _first_text(manifest.get("version"))

    raw_permissions = manifest.get("permissions")
    permissions = dict(raw_permissions) if isinstance(raw_permissions, Mapping) else {}

    # ---- 风险字段：不在 12 字段合法集合里的键 ------------------------------
    risk_fields: List[str] = []
    for key in permissions:
        if key not in _ALLOWED_SET:
            risk_fields.append(key if isinstance(key, str) else str(key))

    # ---- 人话行 ----------------------------------------------------------
    lines: List[str] = []
    if version:
        lines.append("I want to install %s %s.\n" % (name, version))
    else:
        lines.append("I want to install %s.\n" % (name,))
    lines.append("This package will:\n")

    # 正面：声明的非空权限字段 → 人话
    for key, value in permissions.items():
        if key not in _ALLOWED_SET:
            continue
        if not _is_declared(value):
            continue
        lines.append("  [✓] %s: %s" % (perm_to_human(key), value))

    # 负面：声明里的「不会做 X」只有被静态扫描核验过才算数
    for claim in _iter_claims(manifest.get("claims_neg")):
        if _is_verified(scan, claim):
            lines.append("  [✗] NOT %s (verified by static scan)" % claim_to_human(claim))
        else:
            lines.append("  [!] NOT %s (UNVERIFIED — your call)" % claim_to_human(claim))

    # ---- 门禁决策 --------------------------------------------------------
    digest = manifest_digest(manifest)
    consent_state = _consent_state(consent, digest)

    critical = _as_list(scan.get("critical")) if isinstance(scan, Mapping) else []
    high = _as_list(scan.get("high")) if isinstance(scan, Mapping) else []

    no_override = False
    if critical:
        decision = DENIED
        why = "scan found " + _describe(critical[0])
        no_override = True
    elif high and not auto_yes:
        decision = DENIED
        why = "scan found " + _describe(high[0])
    elif consent_state == "current":
        decision = OK
        why = "consent recorded for the current manifest content hash"
    elif consent_state == "stale":
        decision = WAITING_USER
        why = "manifest changed since consent — re-confirm"
    elif scan is None:
        decision = DENIED
        why = "no static scan result and no user consent — default deny"
    elif not interactive:
        decision = DENIED
        why = "no TTY, default deny"
    else:
        decision = WAITING_USER
        why = "waiting for user confirmation"

    return {
        "lines": lines,
        "decision": decision,
        "risk_fields": risk_fields,
        "why": why,
        "no_override": no_override,
        "manifest_digest": digest,
    }


def render_consent_text(
    manifest: Mapping,
    scan: Optional[Mapping] = None,
    **kwargs: Any,
) -> str:
    """只要人话文本（便于直接打印到终端）。"""

    result = render_install_consent(manifest, scan, **kwargs)
    return "\n".join(result["lines"])


if __name__ == "__main__":  # pragma: no cover
    demo_manifest = {
        "name": "Your Package",
        "version": "1.0.0",
        "permissions": {
            "fs:read": ["$HOME/.config/yourapp/**"],
            "fs:write": [],
            "net:out": ["api.yourapp.com"],
            "exec": ["python"],
            "env:read": ["YOURAPP_API_KEY"],
            "cred:read": [],
            "paths": ["$INSTALL_DIR/bin"],
            "signals": ["install", "verify"],
            "capabilities": [],
            "ui:show": [],
        },
        "claims_neg": ["read .ssh", "upload home directory"],
    }
    demo_scan = {
        "verified_neg": {"read .ssh": True},
        "critical": [],
        "high": [],
    }
    demo = render_install_consent(demo_manifest, demo_scan)
    print("\n".join(demo["lines"]))
    print("---")
    print("decision:", demo["decision"], "|", demo["why"])
    print("risk_fields:", demo["risk_fields"])
    print("digest:", demo["manifest_digest"])
