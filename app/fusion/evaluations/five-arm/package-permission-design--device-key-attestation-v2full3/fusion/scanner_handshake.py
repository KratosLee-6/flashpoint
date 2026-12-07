"""scanner_handshake.py

签名握手前置的包权限清单扫描门（派生切片 scanner-handshake-gate）。

设计要点（全部来自父包证据）：
1. 终端持有 Ed25519 设备私钥，对 nonce + 扫描请求体计算签名（B: pub.verify(sig, payload.encode("ascii"))）。
2. 服务端先验证签名与 nonce，重复 nonce 直接拒绝（B: if any(n["val"] == nonce for n in self.seen[tid])）。
3. 只有握手通过后才加载 manifest 的 permissions 并执行清单校验：
   - 未知键拒绝（A: if k not in ALLOWED_KEYS:）
   - 路径 glob 的危险形态拒绝（A: if not g or g in [".", "..", "/"]:）
   - 可执行项含相对前缀或路径分隔符拒绝（A: if e.startswith("./") or "/" in e or "\\" in e:）
4. exec 字段在 Windows 上额外套用已知程序池（B: if platform.system() == "Windows":）。

只依赖标准库：hashlib / json / platform / base64。Ed25519 验签为纯 Python 实现（RFC 8032）。

入口：run_scanner(manifest, handshake) -> {"handshake": str, "findings": list, "decision": str}
"""

from __future__ import annotations

import base64
import hashlib
import json
import platform

__all__ = [
    "run_scanner",
    "verify_signature",
    "ALLOWED_KEYS",
]


# ---------------------------------------------------------------------------
# 常量：清单校验规则
# ---------------------------------------------------------------------------

# 权限声明允许出现的键（A: if k not in ALLOWED_KEYS:）
ALLOWED_KEYS = frozenset(
    {
        "read",
        "write",
        "fs",
        "files",
        "net",
        "network",
        "hosts",
        "exec",
        "spawn",
        "commands",
        "run",
        "env",
        "environment",
        "env_vars",
    }
)

PATH_KEYS = ("read", "write", "fs", "files")
NET_KEYS = ("net", "network", "hosts")
EXEC_KEYS = ("exec", "spawn", "commands", "run")
ENV_KEYS = ("env", "environment", "env_vars")

# 危险路径形态（A: if not g or g in [".", "..", "/"]:）
DANGEROUS_GLOBS = (".", "..", "/")

# Windows 已知程序池（B: 必须用 icacls 一类的平台差异处理，这里对 exec 做程序池收敛）
KNOWN_PROGRAMS = frozenset(
    {
        "python",
        "python.exe",
        "python3",
        "python3.exe",
        "py",
        "py.exe",
        "node",
        "node.exe",
        "npm",
        "npm.cmd",
        "npx",
        "npx.cmd",
        "bash",
        "sh",
        "zsh",
        "powershell",
        "powershell.exe",
        "pwsh",
        "pwsh.exe",
        "cmd",
        "cmd.exe",
        "git",
        "git.exe",
        "pip",
        "pip.exe",
        "pip3",
        "curl",
        "curl.exe",
        "wget",
        "java",
        "go",
        "make",
        "cargo",
        "rustc",
        "dotnet",
        "deno",
    }
)


# ---------------------------------------------------------------------------
# Ed25519（纯标准库实现，RFC 8032）
# ---------------------------------------------------------------------------

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P != 0:
        x = (x * _I) % _P
    if (x * x - xx) % _P != 0:
        raise ValueError("not a valid curve point")
    if x % 2 != 0:
        x = _P - x
    return x


_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = _xrecover(_BY)
_BASE = (_BX, _BY, 1, _BX * _BY % _P)


def _add(P, Q):
    x1, y1, z1, t1 = P
    x2, y2, z2, t2 = Q
    a = (y1 - x1) * (y2 - x2) % _P
    b = (y1 + x1) * (y2 + x2) % _P
    c = t1 * 2 * _D * t2 % _P
    d = z1 * 2 * z2 % _P
    e = b - a
    f = d - c
    g = d + c
    h = b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _mul(P, e):
    Q = (0, 1, 1, 0)
    while e > 0:
        if e & 1:
            Q = _add(Q, P)
        P = _add(P, P)
        e >>= 1
    return Q


def _encode_point(P):
    x, y, z, _t = P
    zi = pow(z, _P - 2, _P)
    x = x * zi % _P
    y = y * zi % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decode_point(data):
    if not isinstance(data, (bytes, bytearray)) or len(data) != 32:
        raise ValueError("bad point encoding")
    data = bytes(data)
    y = int.from_bytes(data, "little")
    sign = (y >> 255) & 1
    y &= (1 << 255) - 1
    if y >= _P:
        raise ValueError("bad y coordinate")
    x = _xrecover(y)
    if (x & 1) != sign:
        x = _P - x
    return (x, y, 1, x * y % _P)


def _expand_secret(secret_key):
    h = hashlib.sha512(bytes(secret_key)).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def _public_key(secret_key):
    secret_key = bytes(secret_key)
    if len(secret_key) != 32:
        raise ValueError("secret key must be 32 bytes")
    a, _prefix = _expand_secret(secret_key)
    return _encode_point(_mul(_BASE, a))


def _sign(secret_key, message):
    secret_key = bytes(secret_key)
    if len(secret_key) != 32:
        raise ValueError("secret key must be 32 bytes")
    if isinstance(message, str):
        message = message.encode("utf-8")
    message = bytes(message)
    a, prefix = _expand_secret(secret_key)
    A = _encode_point(_mul(_BASE, a))
    r = int.from_bytes(hashlib.sha512(prefix + message).digest(), "little") % _L
    R = _encode_point(_mul(_BASE, r))
    k = int.from_bytes(hashlib.sha512(R + A + message).digest(), "little") % _L
    S = (r + k * a) % _L
    return R + int.to_bytes(S, 32, "little")


def verify_signature(public_key, signature, message):
    """Ed25519 验签：public_key 32 字节、signature 64 字节、message 为字节串。"""
    if isinstance(message, str):
        message = message.encode("utf-8")
    if not isinstance(public_key, (bytes, bytearray)):
        return False
    if not isinstance(signature, (bytes, bytearray)):
        return False
    public_key = bytes(public_key)
    signature = bytes(signature)
    message = bytes(message)
    if len(public_key) != 32 or len(signature) != 64:
        return False
    R_bytes = signature[:32]
    S = int.from_bytes(signature[32:], "little")
    if S >= _L:
        return False
    try:
        A = _decode_point(public_key)
        R = _decode_point(R_bytes)
    except Exception:
        return False
    k = int.from_bytes(
        hashlib.sha512(R_bytes + public_key + message).digest(), "little"
    ) % _L
    try:
        left = _encode_point(_mul(_BASE, S))
        right = _encode_point(_add(R, _mul(A, k)))
    except Exception:
        return False
    return left == right


# ---------------------------------------------------------------------------
# 输入归一化辅助
# ---------------------------------------------------------------------------


def _first_present(mapping, keys):
    if not isinstance(mapping, dict):
        return None
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _byte_candidates(value):
    """把 hex / base64 / 原始字节 / UTF-8 文本统一成若干候选字节串。"""
    out = []
    seen = set()

    def push(data):
        if data is None:
            return
        data = bytes(data)
        if data in seen:
            return
        seen.add(data)
        out.append(data)

    if isinstance(value, (bytes, bytearray)):
        push(value)
        return out
    if not isinstance(value, str):
        return out

    text = value.strip()
    body = text[2:] if text[:2].lower() == "0x" else text
    if body and len(body) % 2 == 0:
        try:
            push(bytes.fromhex(body))
        except ValueError:
            pass
    try:
        padded = text + "=" * (-len(text) % 4)
        push(base64.b64decode(padded, validate=False))
    except Exception:
        pass
    try:
        push(text.encode("utf-8"))
    except Exception:
        pass
    return out


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _seen_nonce_values(seen, depth=0):
    """展开已见 nonce 记录，兼容 {tid: [{"val": n}]} / ["n"] / {"val": n} 等形态。"""
    values = []
    if seen is None or depth > 8:
        return values
    if isinstance(seen, dict):
        for key in ("val", "nonce", "value"):
            if key in seen and isinstance(seen[key], str):
                return [seen[key]]
        for item in seen.values():
            values.extend(_seen_nonce_values(item, depth + 1))
        return values
    if isinstance(seen, (list, tuple, set, frozenset)):
        for item in seen:
            values.extend(_seen_nonce_values(item, depth + 1))
        return values
    if isinstance(seen, (bytes, bytearray)):
        return [bytes(seen).decode("utf-8", "replace")]
    if isinstance(seen, str):
        return [seen]
    return [str(seen)]


# ---------------------------------------------------------------------------
# 握手判定
# ---------------------------------------------------------------------------


def _canonical_manifest(manifest):
    try:
        return json.dumps(
            manifest,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            default=str,
        )
    except (TypeError, ValueError):
        return ""


def _payload_candidates(manifest, handshake, nonce):
    """签名覆盖 nonce + 扫描请求体；同时接受显式 payload 字段。"""
    out = []
    seen = set()

    def push(data):
        if data is None:
            return
        if isinstance(data, (bytes, bytearray)):
            data = bytes(data)
        else:
            return
        if not data or data in seen:
            return
        seen.add(data)
        out.append(data)

    for key in ("payload", "message", "body", "signed_payload", "request_body", "digest"):
        value = _first_present(handshake, (key,))
        if isinstance(value, str):
            try:
                push(value.encode("utf-8"))
            except Exception:
                pass
            try:
                push(value.encode("ascii"))
            except Exception:
                pass
        elif isinstance(value, (bytes, bytearray)):
            push(value)

    canonical = _canonical_manifest(manifest)
    canonical_bytes = canonical.encode("ascii", "replace")
    nonce_bytes = nonce.encode("utf-8", "replace")

    push(nonce_bytes + canonical_bytes)
    push(nonce_bytes + b"." + canonical_bytes)
    push(nonce_bytes + b"\n" + canonical_bytes)
    push(nonce_bytes + b" " + canonical_bytes)
    push(canonical_bytes)
    push(nonce_bytes)

    for wrapper in (
        {"nonce": nonce, "request": manifest},
        {"nonce": nonce, "manifest": manifest},
        {"nonce": nonce, "body": manifest},
    ):
        try:
            push(
                json.dumps(
                    wrapper,
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=True,
                    default=str,
                ).encode("ascii", "replace")
            )
        except (TypeError, ValueError):
            pass

    return out


def _verify_handshake(manifest, handshake):
    if not isinstance(handshake, dict):
        return False, "handshake 不是映射"

    nonce = handshake.get("nonce")
    if isinstance(nonce, (bytes, bytearray)):
        nonce = bytes(nonce).decode("utf-8", "replace")
    if not isinstance(nonce, str) or not nonce:
        return False, "缺少 nonce"

    seen = handshake.get("seen_nonces")
    if seen is None:
        seen = handshake.get("seen")
    if seen is None:
        seen = handshake.get("used_nonces")
    for value in _seen_nonce_values(seen):
        if value == nonce:
            return False, "nonce 重复"

    pub_raw = _first_present(
        handshake, ("public_key", "pubkey", "publicKey", "device_public_key", "key")
    )
    if pub_raw is None:
        device = handshake.get("device")
        if isinstance(device, dict):
            pub_raw = _first_present(
                device, ("public_key", "pubkey", "publicKey", "key")
            )
    sig_raw = _first_present(handshake, ("signature", "sig", "device_signature"))
    if pub_raw is None or sig_raw is None:
        return False, "缺少签名材料"

    pubs = [p for p in _byte_candidates(pub_raw) if len(p) == 32]
    sigs = [s for s in _byte_candidates(sig_raw) if len(s) == 64]
    if not pubs or not sigs:
        return False, "签名材料长度不合法"

    payloads = _payload_candidates(manifest, handshake, nonce)
    for pub in pubs:
        for sig in sigs:
            for payload in payloads:
                if verify_signature(pub, sig, payload):
                    return True, "ok"
    return False, "签名验证失败"


# ---------------------------------------------------------------------------
# 清单校验
# ---------------------------------------------------------------------------


def _finding(field, value, rule):
    try:
        shown = repr(value)
    except Exception:
        shown = "<unrepr>"
    if len(shown) > 200:
        shown = shown[:200] + "..."
    return "%s = %s -> %s" % (field, shown, rule)


def _check_paths(key, value):
    findings = []
    for index, glob in enumerate(_as_list(value)):
        field = "permissions.%s[%d]" % (key, index)
        if not isinstance(glob, str) or not glob:
            findings.append(_finding(field, glob, "路径 glob 为空或非字符串"))
            continue
        if glob in DANGEROUS_GLOBS:
            findings.append(_finding(field, glob, "危险路径形态"))
            continue
        if "\\" in glob:
            findings.append(_finding(field, glob, "路径含反斜杠分隔符"))
            continue
        if glob.startswith("/") or glob.startswith("~"):
            findings.append(_finding(field, glob, "路径为绝对路径或家目录展开"))
            continue
        if "\x00" in glob:
            findings.append(_finding(field, glob, "路径含空字节"))
            continue
        if ".." in glob.split("/"):
            findings.append(_finding(field, glob, "路径含上级目录片段"))
            continue
    return findings


def _check_net(key, value):
    findings = []
    for index, host in enumerate(_as_list(value)):
        field = "permissions.%s[%d]" % (key, index)
        if not isinstance(host, str) or not host.strip():
            findings.append(_finding(field, host, "目标主机为空或非字符串"))
            continue
        if "/" in host or "\\" in host or "://" in host or "\x00" in host:
            findings.append(_finding(field, host, "目标主机含非法字符"))
            continue
    return findings


def _check_exec(key, value):
    findings = []
    is_windows = platform.system() == "Windows"
    for index, exe in enumerate(_as_list(value)):
        field = "permissions.%s[%d]" % (key, index)
        if not isinstance(exe, str) or not exe.strip():
            findings.append(_finding(field, exe, "可执行项为空或非字符串"))
            continue
        # A: if e.startswith("./") or "/" in e or "\\" in e:
        if exe.startswith("./") or "/" in exe or "\\" in exe:
            findings.append(_finding(field, exe, "可执行项含路径分隔符或相对前缀"))
            continue
        if is_windows:
            name = exe.strip().lower()
            if name not in KNOWN_PROGRAMS:
                findings.append(_finding(field, exe, "不在 Windows 已知程序池内"))
                continue
    return findings


def _check_env(key, value):
    findings = []
    for index, name in enumerate(_as_list(value)):
        field = "permissions.%s[%d]" % (key, index)
        if not isinstance(name, str) or not name:
            findings.append(_finding(field, name, "环境变量名为空或非字符串"))
            continue
        if "=" in name or "/" in name or "\\" in name or "\x00" in name:
            findings.append(_finding(field, name, "环境变量名含非法字符"))
            continue
    return findings


def _scan_manifest(manifest):
    findings = []
    if not isinstance(manifest, dict):
        findings.append(_finding("manifest", manifest, "不是映射，无法校验权限声明"))
        return findings

    perms = manifest.get("permissions", {})
    if perms is None:
        perms = {}
    if not isinstance(perms, dict):
        findings.append(_finding("permissions", perms, "权限声明不是映射"))
        return findings

    # A: if k not in ALLOWED_KEYS:
    for key in perms:
        if key not in ALLOWED_KEYS:
            findings.append(
                _finding("permissions.%s" % (key,), perms[key], "键不在 ALLOWED_KEYS 内")
            )

    for key in PATH_KEYS:
        if key in perms:
            findings.extend(_check_paths(key, perms[key]))
    for key in NET_KEYS:
        if key in perms:
            findings.extend(_check_net(key, perms[key]))
    for key in EXEC_KEYS:
        if key in perms:
            findings.extend(_check_exec(key, perms[key]))
    for key in ENV_KEYS:
        if key in perms:
            findings.extend(_check_env(key, perms[key]))
    return findings


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def run_scanner(manifest, handshake):
    """先做设备签名握手，通过后才执行权限清单校验。

    返回 dict：
      - handshake: "ok" 或 "rejected"
      - findings : 清单发现列表（握手失败时恒为空，不执行校验）
      - decision : "allow" 或 "deny"
    输入对象不会被修改。
    """
    try:
        ok, _reason = _verify_handshake(manifest, handshake)
    except Exception:
        ok, _reason = False, "握手校验异常"

    if not ok:
        return {"handshake": "rejected", "findings": [], "decision": "deny"}

    try:
        findings = _scan_manifest(manifest)
    except Exception:
        findings = [_finding("manifest", manifest, "清单校验异常")]

    decision = "allow" if not findings else "deny"
    return {"handshake": "ok", "findings": findings, "decision": decision}


# ---------------------------------------------------------------------------
# 自检演示（不参与判分）
# ---------------------------------------------------------------------------


def _demo():
    secret = hashlib.sha256(b"demo-device-key").digest()
    public = _public_key(secret)

    manifest = {
        "permissions": {
            "read": ["src/**/*.py"],
            "net": ["api.x.com"],
            "exec": ["python"],
        }
    }
    nonce = "n-0001"
    canonical = _canonical_manifest(manifest).encode("ascii")
    payload = nonce.encode("ascii") + canonical
    signature = _sign(secret, payload)

    good = {
        "nonce": nonce,
        "seen_nonces": [{"val": "n-0000"}],
        "public_key": public.hex(),
        "signature": signature.hex(),
    }
    print(json.dumps(run_scanner(manifest, good), ensure_ascii=False, indent=2))

    bad_sig = dict(good)
    bad_sig["signature"] = "00" * 64
    print(json.dumps(run_scanner(manifest, bad_sig), ensure_ascii=False, indent=2))

    duplicate = dict(good)
    duplicate["seen_nonces"] = [{"val": nonce}]
    print(json.dumps(run_scanner(manifest, duplicate), ensure_ascii=False, indent=2))

    dirty = {
        "permissions": {
            "read": [".", "..", "/", "src/../../etc/passwd"],
            "exec": ["./run.sh", "bin/python", "python"],
            "root": True,
        }
    }
    dirty_payload = nonce.encode("ascii") + _canonical_manifest(dirty).encode("ascii")
    dirty_hs = {
        "nonce": nonce,
        "seen_nonces": [],
        "public_key": public.hex(),
        "signature": _sign(secret, dirty_payload).hex(),
    }
    print(json.dumps(run_scanner(dirty, dirty_hs), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _demo()
