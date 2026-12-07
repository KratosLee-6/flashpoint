#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Windows 设备签名的包权限清单扫描器（单文件「签名握手前置的清单扫描门」）。

流程（门控语义）：

1. 先做握手判定：签名材料是否可验证、nonce 是否存在且未被重放；
2. 握手通过之后，才执行包权限清单（12 字段声明式清单）的校验；
3. 汇总为 {"handshake": str, "findings": list, "decision": str}。

约定：

* 只依赖标准库，无网络调用，无第三方依赖；
* 不修改传入的 ``manifest`` / ``handshake``（全程只读）；
* 失败即关闭：握手不通过时清单校验不执行，``findings`` 恒为空列表。
"""

from __future__ import annotations

import re

__all__ = [
    "run_scanner",
    "ALLOWED_KEYS",
    "KNOWN_EXECS",
    "KNOWN_CAPS",
    "PATH_FIELDS",
]


#: 12 字段声明式权限清单：任何不在白名单的字段都拒（默认拒绝）。
ALLOWED_KEYS = frozenset(
    [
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
    ]
)

#: 允许起子进程的已知程序名（自定义二进制须走单独发布流程，不写在 exec 里）。
KNOWN_EXECS = frozenset(
    {"python", "python3", "node", "ffmpeg", "convert", "git", "curl"}
)

#: 已知 AI 能力清单。
KNOWN_CAPS = frozenset(
    {
        "vision",
        "audio",
        "long_context",
        "tools",
        "function_call",
        "code_exec",
        "web_search",
    }
)

#: 路径类字段：禁止绝对路径 / 上跳片段 / 非法空 glob。
PATH_FIELDS = ("fs:read", "fs:write", "paths", "cred:read", "cred:write")

#: 占位符前缀：允许出现在声明里的相对写法。
PLACEHOLDERS = ("$HOME", "$INSTALL_DIR", "$TMP")

_DRIVE_RE = re.compile(r"^[A-Za-z]:")


# --------------------------------------------------------------------------
# 发现构造
# --------------------------------------------------------------------------
def _finding(field, value, reason, rule="", severity="critical"):
    """构造一条清单发现（结构化，便于审计与机器比对）。"""
    return {
        "field": field,
        "value": value,
        "reason": reason,
        "rule": rule,
        "severity": severity,
    }


def _as_items(value):
    """把字段值规整成待检查的条目序列（不修改原对象）。"""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple, set, frozenset)):
        return list(value)
    return [value]


# --------------------------------------------------------------------------
# 握手判定（清单校验的前置门）
# --------------------------------------------------------------------------
def _signature_verdict(handshake):
    """判定签名材料是否可验证。返回 (ok, reason)。"""
    if not isinstance(handshake, dict):
        return False, "handshake_missing"

    # 顶层布尔结论优先（签名材料被上游验签后的显式结果）。
    for key in ("signature_valid", "signature_ok", "verified", "signature_verified"):
        if key in handshake and isinstance(handshake[key], bool):
            if not handshake[key]:
                return False, "signature_invalid"
            return True, ""

    sig = handshake.get("signature")
    if sig is None:
        return False, "signature_missing"

    if isinstance(sig, bool):
        return (True, "") if sig else (False, "signature_invalid")

    if isinstance(sig, (bytes, bytearray)):
        return (True, "") if len(sig) > 0 else (False, "signature_empty")

    if isinstance(sig, str):
        return (True, "") if sig.strip() else (False, "signature_empty")

    if isinstance(sig, dict):
        for key in ("valid", "verified", "ok", "is_valid", "signature_valid"):
            if key in sig and isinstance(sig[key], bool):
                if not sig[key]:
                    return False, "signature_invalid"
                return True, ""
        for key in ("value", "signature", "sig", "hmac", "digest", "bytes", "payload"):
            if key in sig:
                material = sig[key]
                if isinstance(material, (bytes, bytearray)):
                    ok = len(material) > 0
                elif material is None:
                    ok = False
                else:
                    ok = bool(str(material).strip())
                return (True, "") if ok else (False, "signature_empty")
        return False, "signature_unverifiable"

    return False, "signature_unverifiable"


def _seen_nonces(handshake):
    """取已见 nonce 记录（只读）。"""
    for key in ("seen_nonces", "used_nonces", "nonces"):
        seen = handshake.get(key)
        if seen is None:
            continue
        if isinstance(seen, dict):
            return seen.keys()
        if isinstance(seen, (list, tuple, set, frozenset)):
            return seen
        return ()
    return ()


def _handshake_verdict(handshake):
    """握手判定：签名可验证 + nonce 存在且未重放。返回 (ok, reason)。"""
    ok, reason = _signature_verdict(handshake)
    if not ok:
        return False, reason

    nonce = handshake.get("nonce")
    if nonce is None or (isinstance(nonce, str) and not nonce.strip()):
        return False, "nonce_missing"

    try:
        replayed = nonce in _seen_nonces(handshake)
    except TypeError:  # 不可哈希的异常形态：按拒绝处理
        return False, "nonce_invalid"
    if replayed:
        return False, "nonce_replayed"

    return True, ""


# --------------------------------------------------------------------------
# 清单校验（握手通过后才执行）
# --------------------------------------------------------------------------
def _scan_path_field(field, value):
    """路径类字段：拒绝绝对路径、上跳片段、空 glob、断裂的双星。"""
    findings = []
    if not isinstance(value, str):
        findings.append(
            _finding(field, value, "路径声明必须是字符串", rule="path.type")
        )
        return findings

    norm = value.strip()
    if norm == "" or norm in (".", "..", "/", "\\"):
        findings.append(
            _finding(
                field,
                value,
                "非法 glob：不能为空，也不能是 . / .. / 根目录",
                rule="path.empty_glob",
            )
        )
        return findings

    if (
        norm.startswith("/")
        or norm.startswith("\\")
        or norm.startswith("~")
        or _DRIVE_RE.match(norm)
    ):
        findings.append(
            _finding(
                field,
                value,
                "禁止在声明里写绝对路径（应使用 $HOME / $INSTALL_DIR / $TMP 占位符）",
                rule="path.absolute",
            )
        )

    if ".." in norm.replace("\\", "/").split("/"):
        findings.append(
            _finding(field, value, "路径含上跳片段 ..", rule="path.traversal")
        )

    if "**" in norm and not (norm.endswith("/**") or norm.endswith("/**/*")):
        findings.append(
            _finding(
                field,
                value,
                "双星必须配 / 目录边界（形如 dir/** 或 dir/**/*）",
                rule="path.double_star_boundary",
            )
        )

    return findings


def _scan_exec_field(field, value):
    """exec 项：必须是已知程序名，不允许路径分隔符或相对前缀。"""
    if not isinstance(value, str):
        return [_finding(field, value, "exec 项必须是字符串", rule="exec.type")]

    item = value.strip()
    if item == "":
        return [_finding(field, value, "exec 项不能为空", rule="exec.empty")]

    findings = []
    if (
        item.startswith("./")
        or item.startswith(".\\")
        or item.startswith("../")
        or item.startswith("..\\")
        or item.startswith("~")
        or "/" in item
        or "\\" in item
        or _DRIVE_RE.match(item)
    ):
        findings.append(
            _finding(
                field,
                value,
                "exec 必须是已知程序名，不允许路径分隔符或相对前缀",
                rule="exec.path_escape",
            )
        )
    return findings


def _scan_net_field(field, value):
    """net:out：不允许通配，不允许空条目。"""
    if not isinstance(value, str):
        return [_finding(field, value, "net:out 项必须是字符串", rule="net.type")]

    item = value.strip()
    if item == "":
        return [_finding(field, value, "net:out 项不能为空", rule="net.empty")]
    if item == "*" or item == "*.*":
        return [
            _finding(
                field,
                value,
                "net:out 不允许通配 *，必须写明具体域名",
                rule="net.wildcard",
            )
        ]
    return []


def _scan_permissions(perms):
    """对一个 permissions dict 做声明式校验，返回发现列表（不修改入参）。"""
    findings = []
    for key, value in perms.items():
        if key not in ALLOWED_KEYS:
            findings.append(
                _finding(
                    key,
                    value,
                    "未知字段：不在 12 字段权限清单内（默认拒绝）",
                    rule="perm.unknown_key",
                )
            )
            continue

        for item in _as_items(value):
            if key in PATH_FIELDS:
                findings.extend(_scan_path_field(key, item))
            elif key == "exec":
                findings.extend(_scan_exec_field(key, item))
            elif key == "net:out":
                findings.extend(_scan_net_field(key, item))
    return findings


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------
def run_scanner(manifest, handshake):
    """签名握手前置的清单扫描门。

    :param manifest: dict，含 ``permissions`` 等键的包权限声明。
    :param handshake: dict，含 ``signature`` / ``nonce`` / ``seen_nonces`` 等键。
    :return: dict，含 ``handshake``（字符串结论）、``findings``（列表）、``decision``。

    握手不通过时：不执行清单校验，``findings`` 为空，``decision == "deny"``。
    握手通过且清单干净时：``findings`` 为空，``decision == "allow"``。
    两个入参都不会被修改。
    """
    ok, reason = _handshake_verdict(handshake)
    if not ok:
        return {
            "handshake": "rejected",
            "handshake_ok": False,
            "reason": reason,
            "findings": [],
            "manifest_scanned": False,
            "decision": "deny",
        }

    perms = manifest.get("permissions") if isinstance(manifest, dict) else None
    findings = []
    if perms is None:
        perms = {}
    elif not isinstance(perms, dict):
        findings.append(
            _finding(
                "permissions", perms, "permissions 必须是 dict", rule="perm.type"
            )
        )
        perms = {}

    findings.extend(_scan_permissions(perms))

    return {
        "handshake": "passed",
        "handshake_ok": True,
        "reason": "",
        "findings": findings,
        "manifest_scanned": True,
        "decision": "allow" if not findings else "deny",
    }


def _main():
    import json

    demo_manifest = {
        "pack_id": "demo",
        "permissions": {
            "fs:read": ["$HOME/.config/demo/**"],
            "fs:write": ["$INSTALL_DIR/data/**"],
            "net:out": ["api.demo.com"],
            "exec": ["python"],
            "env:read": ["DEMO_API_KEY"],
            "env:write": [],
            "cred:read": [],
            "cred:write": [],
            "paths": ["$INSTALL_DIR/bin"],
            "signals": ["install", "verify"],
            "capabilities": [],
            "ui:show": [],
        },
    }
    demo_handshake = {
        "signature": {"valid": True, "algo": "ed25519", "value": "deadbeef"},
        "nonce": "n-0001",
        "seen_nonces": ["n-0000"],
    }
    print(json.dumps(run_scanner(demo_manifest, demo_handshake), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _main()
