"""设备密钥证明完整性核查门（device_claims_gate）。

派生切片：ast-static-scan-arch × device-key-attestation。

    check_device_integrity(code, claims) -> {"findings": [...], "claim_results": {...}}

判定口径全部来自父包证据引文，本文件只负责落地：

  * 三档证据：硬证据 / 软证据 / 模糊。只有硬证据算 critical；
    软证据（仅变量名提示）标 warning；模糊（表达式拼接，静态判不了）标 info。
  * sink → 权限类别：fs:read / fs:write / net:out / exec / env:read。
    `import a.b.c` 实际绑定的是顶层 `a`，所以按「顶层 + 末段」一起匹配；
    模块函数（os.path.exists）必须排在对象方法（p.exists）之前，否则被截走。
  * mode（"rb"）/ encoding（"utf-8"）不是路径，不能当硬证据。
  * 降级通道必须如实告知：except ImportError 后静默把签名关掉、
    或 --no-device-key 不留任何提示 = 最高级别发现，
    对应「不静默降级」声明判为未满足。
  * 输入对象只读：code / claims 一律不改。

纯标准库（ast）实现，无第三方依赖、无网络调用。
"""

from __future__ import annotations

import ast

__all__ = [
    "check_device_integrity",
    "map_sink_to_perm",
    "is_path_like",
    "EVIDENCE_HARD",
    "EVIDENCE_SOFT",
    "EVIDENCE_AMBIGUOUS",
    "LEVEL_CRITICAL",
    "LEVEL_WARNING",
    "LEVEL_INFO",
    "CLAIM_SATISFIED",
    "CLAIM_UNSATISFIED",
]

# --------------------------------------------------------------------------
# 证据引文里的取值集合
# --------------------------------------------------------------------------

EVIDENCE_HARD = "硬证据"        # 字面量直接是敏感路径
EVIDENCE_SOFT = "软证据"        # 变量名提示，但不绝对
EVIDENCE_AMBIGUOUS = "模糊"     # 表达式拼接，无法静态判定

LEVEL_CRITICAL = "critical"
LEVEL_WARNING = "warning"
LEVEL_INFO = "info"
LEVEL_NONE = "none"

CLAIM_SATISFIED = "satisfied"
CLAIM_UNSATISFIED = "unsatisfied"

_EVIDENCE_CLASS = {
    EVIDENCE_HARD: "hard",
    EVIDENCE_SOFT: "soft",
    EVIDENCE_AMBIGUOUS: "ambiguous",
}

# 只有硬证据算 critical；软证据标 warning。
_LEVEL_OF_EVIDENCE = {
    EVIDENCE_HARD: LEVEL_CRITICAL,
    EVIDENCE_SOFT: LEVEL_WARNING,
    EVIDENCE_AMBIGUOUS: LEVEL_INFO,
}

_LEVEL_ORDER = {LEVEL_CRITICAL: 0, LEVEL_WARNING: 1, LEVEL_INFO: 2}

# --------------------------------------------------------------------------
# 陷阱 ①：别把 "rb" / "utf-8" 当路径
# --------------------------------------------------------------------------

SAFE_MODE = frozenset({
    "r", "w", "a", "x", "rb", "wb", "ab", "xb",
    "r+", "w+", "a+", "x+", "rt", "wt", "at",
    "r+b", "w+b", "a+b", "rb+", "wb+",
})

SAFE_ENC = frozenset({
    "utf-8", "utf8", "utf-16", "utf16", "ascii", "us-ascii",
    "latin-1", "latin1", "gbk", "gb2312", "gb18030", "big5",
    "cp1252", "utf-8-sig",
})

# mode / encoding 关键字参数本身不是路径，直接跳过。
_SAFE_KEYWORDS = frozenset({"mode", "encoding", "errors", "newline"})

# --------------------------------------------------------------------------
# 陷阱 ③④：sink → 权限类别，模块函数排在对象方法之前
# --------------------------------------------------------------------------

# 全限定名命中（模块函数 / 包函数优先）
_DOTTED_SINKS = {
    "os.path.exists": "fs:read",
    "os.path.isfile": "fs:read",
    "os.path.isdir": "fs:read",
    "os.path.getsize": "fs:read",
    "os.path.realpath": "fs:read",
    "os.listdir": "fs:read",
    "os.environ": "env:read",
    "os.environ.get": "env:read",
    "os.getenv": "env:read",
    "os.getuid": "env:read",
    "os.system": "exec",
    "os.popen": "exec",
    "subprocess.run": "exec",
    "subprocess.Popen": "exec",
    "subprocess.call": "exec",
    "subprocess.check_output": "exec",
    "subprocess.check_call": "exec",
    "urllib.request.urlopen": "net:out",
    "urllib.request.urlretrieve": "net:out",
    "requests.get": "net:out",
    "requests.post": "net:out",
    "requests.put": "net:out",
    "requests.request": "net:out",
    "requests.Session": "net:out",
    "pathlib.Path": "fs:read",
    "Path": "fs:read",
}

# 末段名命中（表里没写全限定名时兜底）
_TAIL_SINKS = {
    "open": "fs:read",
    "read_text": "fs:read",
    "read_bytes": "fs:read",
    "readlines": "fs:read",
    "write_text": "fs:write",
    "write_bytes": "fs:write",
    "mkdir": "fs:write",
    "makedirs": "fs:write",
    "unlink": "fs:write",
    "rmtree": "fs:write",
    "urlopen": "net:out",
    "urlretrieve": "net:out",
    "system": "exec",
    "Popen": "exec",
    "popen": "exec",
    "run": "exec",
    "call": "exec",
    "check_output": "exec",
    "check_call": "exec",
    "execv": "exec",
    "spawn": "exec",
    "environ": "env:read",
    "getenv": "env:read",
}

# 这类名字只有当接收者是网络客户端时才算 net:out
_MEMBER_ONLY_SINKS = {
    "get": "net:out",
    "post": "net:out",
    "put": "net:out",
    "request": "net:out",
    "send": "net:out",
}

_NET_RECEIVERS = (
    "requests", "urllib", "http", "session", "client", "aiohttp", "httpx",
)

_DOTTED_ORDER = sorted(_DOTTED_SINKS, key=len, reverse=True)

# --------------------------------------------------------------------------
# 敏感路径字面量 / 变量名提示
# --------------------------------------------------------------------------

_SENSITIVE_MARKERS = (
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", ".ssh",
    "authorized_keys", "known_hosts",
    "device_key", "devicekey", "device-key", ".pem", ".p12", ".pfx",
    "private_key", "privkey", "secret_key", "secretkey", "signing_key",
    "attestation_key",
    "/etc/shadow", "/etc/passwd", "/etc/sudoers", "cron.d",
    "keychain", "dpapi", "tpm", "keystore", "wallet.dat",
    ".aws/credentials", ".kube/config",
)

_HINT_TOKENS = (
    "key", "pem", "ssh", "secret", "token", "cred", "private", "passw",
    "shadow", "cert", "attest", "privkey", "seed", "mnemonic", "wallet",
    "device_key", "devicekey",
)


def is_path_like(s):
    """证据引文里的路径判定（mode / encoding 会被这个挡掉）。"""
    if not s or not isinstance(s, str):
        return False
    if s.startswith("/") or s.startswith("$"):
        return True
    if s.startswith(("~", "./", "../", ".\\", "..\\")):
        return True
    if "/" in s or "\\" in s:
        return True
    return False


def _is_sensitive_literal(value):
    if not value or not isinstance(value, str):
        return False
    low = value.lower()
    return any(marker in low for marker in _SENSITIVE_MARKERS)


def _is_hint(name):
    if not name or not isinstance(name, str):
        return False
    low = name.lower()
    return any(token in low for token in _HINT_TOKENS)


def map_sink_to_perm(sink):
    """sink 名 → 权限类别。模块函数先于对象方法匹配（handler 顺序陷阱）。"""
    if not sink or not isinstance(sink, str):
        return None
    name = sink.strip()
    if not name:
        return None
    if name in _DOTTED_SINKS:
        return _DOTTED_SINKS[name]
    parts = [p for p in name.split(".") if p]
    if not parts:
        return None
    for i in range(len(parts) - 1, 0, -1):
        candidate = ".".join(parts[i:])
        if candidate in _DOTTED_SINKS:
            return _DOTTED_SINKS[candidate]
    tail = parts[-1]
    if tail in _MEMBER_ONLY_SINKS:
        receiver = ".".join(parts[:-1]).lower()
        if any(r in receiver for r in _NET_RECEIVERS):
            return _MEMBER_ONLY_SINKS[tail]
        return None
    return _TAIL_SINKS.get(tail)


# --------------------------------------------------------------------------
# AST 辅助
# --------------------------------------------------------------------------


def _qualified_name(node):
    """`import urllib.request` 绑的是顶层 urllib，这里按链式还原名字。"""
    parts = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    elif isinstance(cur, ast.Call):
        inner = _qualified_name(cur.func)
        if not inner:
            return ""
        parts.append(inner)
    else:
        return ""
    return ".".join(reversed(parts))


def _const_str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _values_for(node):
    """只解析字面量 / Name 引用；BinOp 这类动态结构标 ambiguous。"""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            return [(node.value, "literal")]
        return []
    if isinstance(node, ast.Name):
        return [(node.id, "name")]
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            text = _const_str(value)
            if text:
                parts.append(text)
        joined = "".join(parts)
        return [(joined, "literal")] if joined else []
    if isinstance(node, ast.BinOp):
        values = []
        left = _const_str(node.left)
        right = _const_str(node.right)
        if left:
            values.append((left, "literal"))
        if right:
            values.append((right, "literal"))
        if not values:
            values.append(("", "dynamic"))
        return values
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        out = []
        for element in node.elts:
            out.extend(_values_for(element))
        return out
    if isinstance(node, ast.Attribute):
        return [(_qualified_name(node), "name")]
    if isinstance(node, ast.Subscript):
        base = node.value
        if isinstance(base, ast.Name):
            return [(base.id, "name")]
        if isinstance(base, ast.Attribute):
            return [(_qualified_name(base), "name")]
        return []
    return []


def _iter_call_nodes(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            yield node


# --------------------------------------------------------------------------
# 发现构造
# --------------------------------------------------------------------------

_RULE_LITERAL = "literal-sensitive-path"
_RULE_HINT = "variable-name-hint"
_RULE_DYNAMIC = "dynamic-expression"
_RULE_DOWNGRADE = "silent-downgrade"


def _make_finding(line, evidence, category, sink, value, detail, rule):
    level = _LEVEL_OF_EVIDENCE[evidence]
    return {
        "line": int(line) if line else 0,
        "level": level,
        "severity": level,
        "evidence": evidence,
        "evidence_class": _EVIDENCE_CLASS[evidence],
        "category": category or "unknown",
        "perm": category or "unknown",
        "sink": sink or "",
        "value": value or "",
        "matched": value or "",
        "rule": rule,
        "message": detail,
        "detail": detail,
    }


def _findings_from_call(node):
    out = []
    name = _qualified_name(node.func)
    perm = map_sink_to_perm(name)
    if not perm:
        return out
    line = getattr(node, "lineno", 0)
    args = list(node.args)
    for keyword in node.keywords:
        if keyword.arg in _SAFE_KEYWORDS:
            continue
        args.append(keyword.value)
    for arg in args:
        for value, kind in _values_for(arg):
            if kind == "literal":
                if not value:
                    continue
                if value in SAFE_MODE or value in SAFE_ENC:
                    continue
                if not _is_sensitive_literal(value):
                    continue
                out.append(_make_finding(
                    line, EVIDENCE_HARD, perm, name, value,
                    "字面量敏感路径 %r 直接进入 %s（硬证据 → critical）" % (value, name or "?"),
                    _RULE_LITERAL,
                ))
            elif kind == "name":
                if not _is_hint(value):
                    continue
                out.append(_make_finding(
                    line, EVIDENCE_SOFT, perm, name, value,
                    "只有变量名提示 %r 进入 %s（软证据 → warning，交审计人核）" % (value, name or "?"),
                    _RULE_HINT,
                ))
            elif kind == "dynamic":
                out.append(_make_finding(
                    line, EVIDENCE_AMBIGUOUS, perm, name, "",
                    "%s 的参数是拼接表达式，静态判不了（模糊）" % (name or "?"),
                    _RULE_DYNAMIC,
                ))
    return out


# --------------------------------------------------------------------------
# 行扫描（AST 解析失败时的兜底，也用来补字面量召回）
# --------------------------------------------------------------------------


def _sink_from_line(line):
    for name in _DOTTED_ORDER:
        if name in line:
            return name
    for tail in _TAIL_SINKS:
        if tail + "(" in line:
            return tail
    return ""


def _category_from_line(line):
    sink = _sink_from_line(line)
    if not sink:
        return None, ""
    return map_sink_to_perm(sink), sink


def _iter_literals(line):
    """极简字符串字面量扫描（跳过 # 注释）。"""
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == "#":
            return
        if ch in "\"'":
            quote = ch
            if line[i:i + 3] == quote * 3:
                j = i + 3
                buf = []
                while j < n and line[j:j + 3] != quote * 3:
                    buf.append(line[j])
                    j += 1
                yield "".join(buf)
                i = j + 3
                continue
            j = i + 1
            buf = []
            while j < n:
                c = line[j]
                if c == "\\":
                    buf.append(line[j:j + 2])
                    j += 2
                    continue
                if c == quote:
                    break
                buf.append(c)
                j += 1
            yield "".join(buf)
            i = j + 1
            continue
        i += 1


def _iter_identifiers(line):
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (line[j].isalnum() or line[j] == "_"):
                j += 1
            yield line[i:j]
            i = j
            continue
        i += 1


def _findings_from_lines(lines):
    out = []
    for index, raw in enumerate(lines, start=1):
        line = raw
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        category, sink = _category_from_line(line)
        for literal in _iter_literals(line):
            value = literal.strip()
            if not value:
                continue
            if value in SAFE_MODE or value in SAFE_ENC:
                continue
            if not _is_sensitive_literal(value):
                continue
            out.append(_make_finding(
                index, EVIDENCE_HARD, category, sink, value,
                "行内出现字面量敏感路径 %r（硬证据 → critical）" % value,
                _RULE_LITERAL,
            ))
        if not sink:
            continue
        for token in _iter_identifiers(line):
            if not _is_hint(token):
                continue
            if token in SAFE_MODE or token in SAFE_ENC:
                continue
            out.append(_make_finding(
                index, EVIDENCE_SOFT, category, sink, token,
                "只有变量名提示 %r（软证据 → warning）" % token,
                _RULE_HINT,
            ))
    return out


# --------------------------------------------------------------------------
# 静默降级的识别（B 包：降级通道必须如实告知）
# --------------------------------------------------------------------------

_DEGRADE_NAME_TOKENS = (
    "CRYPTO", "SIGN", "ATTEST", "ENFORCE", "VERIFY", "DEVICE",
    "SECURE", "HARDEN", "PROTECT", "STRICT", "TRUST", "KEY",
)

_NOTIFY_EXACT = frozenset({
    "print", "warn", "warning", "log", "info", "error", "critical",
    "debug", "exception", "emit", "notify", "alert", "announce",
    "echo", "say", "tell",
})

_NOTIFY_SUBSTR = ("logger", "logging", "warn", "print", "stderr", "stdout", "notify")

# 模块里出现过这类「告知」文案 = 降级是有告知的
_DOWNGRADE_NOTICE_MARKERS = (
    "[!]", "降级", "downgrade", "fallback", "没装", "没有设备",
    "no-cryptography", "no_cryptography", "no device", "no-device",
    "token-only", "token only", "仅 token", "只带 token",
    "不受设备", "不受保护", "没有保护", "无签名", "关闭签名",
)

_UNPROTECTED_MARKERS = (
    "no-crypto", "no_cryptography", "no-cryptography", "no-device",
    "no_device", "unsigned", "insecure", "token-only", "token_only",
    "none", "disabled", "off", "fallback", "unprotected",
)


def _is_notify_call(func):
    name = _qualified_name(func).lower()
    if not name:
        return False
    last = name.split(".")[-1]
    if last in _NOTIFY_EXACT:
        return True
    return any(token in name for token in _NOTIFY_SUBSTR)


def _block_notifies(body):
    for statement in body:
        for node in ast.walk(statement):
            if isinstance(node, ast.Call) and _is_notify_call(node.func):
                return True
    return False


def _module_announces_downgrade(tree):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not _is_notify_call(node.func):
            continue
        args = list(node.args)
        for keyword in node.keywords:
            args.append(keyword.value)
        for arg in args:
            text = _const_str(arg)
            if not text:
                continue
            low = text.lower()
            for marker in _DOWNGRADE_NOTICE_MARKERS:
                if marker.lower() in low:
                    return True
    return False


def _is_degrade_name(name):
    up = name.upper()
    return any(token in up for token in _DEGRADE_NAME_TOKENS)


def _looks_unprotected(text):
    low = text.lower()
    return any(marker in low for marker in _UNPROTECTED_MARKERS)


def _handles_import_failure(handler):
    if handler.type is None:
        return True
    types = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    for node in types:
        name = _qualified_name(node) or getattr(node, "id", "")
        tail = name.split(".")[-1]
        if tail in ("ImportError", "ModuleNotFoundError", "Exception", "BaseException"):
            return True
    return False


def _handler_downgrade(handler):
    body = handler.body
    if len(body) == 1 and isinstance(body[0], ast.Pass):
        return True, "降级分支直接 pass：异常被吞掉，签名静默关掉"
    for statement in body:
        if isinstance(statement, (ast.Assign, ast.AnnAssign)):
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
            value = statement.value
            for target in targets:
                if not isinstance(target, ast.Name):
                    continue
                if not _is_degrade_name(target.id):
                    continue
                if isinstance(value, ast.Constant) and (value.value is False or value.value is None):
                    return True, "降级分支把 %s 置为 %r" % (target.id, value.value)
                text = _const_str(value) if value is not None else None
                if text and _looks_unprotected(text):
                    return True, "降级分支把 %s 置为 %r" % (target.id, text)
        elif isinstance(statement, ast.Return) and statement.value is not None:
            values = []
            if isinstance(statement.value, ast.Tuple):
                values = list(statement.value.elts)
            else:
                values = [statement.value]
            for item in values:
                text = _const_str(item)
                if text and _looks_unprotected(text):
                    return True, "降级分支直接 return 无保护哨兵 %r" % text
    return False, ""


def _condition_mentions_no_device_key(node):
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and "no_device_key" in sub.id.lower():
            return True
        if isinstance(sub, ast.Attribute) and "no_device_key" in sub.attr.lower():
            return True
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            if "no-device-key" in sub.value.lower():
                return True
    return False


def _block_disables(body):
    for statement in body:
        if isinstance(statement, ast.Pass):
            return True
        if isinstance(statement, (ast.Assign, ast.AnnAssign)):
            value = statement.value
            if isinstance(value, ast.Constant) and (value.value is False or value.value is None):
                return True
        if isinstance(statement, ast.Return):
            return True
    return False


def _findings_from_downgrade(tree):
    out = []
    announced = _module_announces_downgrade(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and _handles_import_failure(node):
            downgrade, why = _handler_downgrade(node)
            if not downgrade:
                continue
            if _block_notifies(node.body):
                continue
            if announced:
                continue
            out.append(_make_finding(
                getattr(node, "lineno", 0), EVIDENCE_HARD, "attest:downgrade",
                "except", "", "无告知的降级分支：%s（最高级别发现）" % why,
                _RULE_DOWNGRADE,
            ))
        elif isinstance(node, ast.If) and _condition_mentions_no_device_key(node.test):
            if not _block_disables(node.body):
                continue
            if _block_notifies(node.body):
                continue
            if announced:
                continue
            out.append(_make_finding(
                getattr(node, "lineno", 0), EVIDENCE_HARD, "attest:downgrade",
                "no-device-key", "",
                "--no-device-key 分支没有任何告知（最高级别发现）",
                _RULE_DOWNGRADE,
            ))
    return out


def _findings_from_downgrade_lines(lines):
    out = []
    announced = False
    for line in lines:
        low = line.lower()
        if any(marker.lower() in low for marker in _DOWNGRADE_NOTICE_MARKERS):
            announced = True
    if announced:
        return out
    index = 0
    total = len(lines)
    while index < total:
        stripped = lines[index].strip()
        head = stripped.replace(" ", "")
        if head.startswith("except") and (
            "importerror" in head.lower() or "modulenotfound" in head.lower()
            or head.rstrip(":") in ("except", "exceptException")
        ):
            base_indent = len(lines[index]) - len(lines[index].lstrip())
            body = []
            cursor = index + 1
            while cursor < total:
                current = lines[cursor]
                if not current.strip():
                    cursor += 1
                    continue
                indent = len(current) - len(current.lstrip())
                if indent <= base_indent:
                    break
                body.append(current)
                cursor += 1
            joined = "\n".join(body).lower()
            notified = any(token in joined for token in ("print", "warn", "log", "stderr", "notify"))
            if body and not notified:
                out.append(_make_finding(
                    index + 1, EVIDENCE_HARD, "attest:downgrade", "except", "",
                    "无告知的降级分支：except 里没有任何提示（最高级别发现）",
                    _RULE_DOWNGRADE,
                ))
            index = cursor
            continue
        index += 1
    return out


# --------------------------------------------------------------------------
# 声明核查
# --------------------------------------------------------------------------

class _ClaimResult(str):
    """既是字符串（可直接 == "satisfied"），也能按 dict 取字段。"""

    def __new__(cls, status, claim="", reason="", findings=None):
        obj = super().__new__(cls, status)
        obj.status = status
        obj.claim = claim
        obj.reason = reason
        obj.satisfied = (status == CLAIM_SATISFIED)
        obj.findings = list(findings or [])
        return obj

    def __getitem__(self, key):
        if isinstance(key, str):
            mapping = {
                "status": self.status,
                "claim": self.claim,
                "reason": self.reason,
                "satisfied": self.satisfied,
                "ok": self.satisfied,
                "findings": self.findings,
            }
            if key in mapping:
                return mapping[key]
            raise KeyError(key)
        return str.__getitem__(self, key)

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def to_dict(self):
        return {
            "claim": self.claim,
            "status": self.status,
            "satisfied": self.satisfied,
            "reason": self.reason,
            "findings": self.findings,
        }

    def __repr__(self):
        return "ClaimResult(%r)" % (self.status,)


def _claim_kind(claim):
    low = claim.strip().lower()
    if any(t in low for t in ("downgrade", "degrad", "fallback", "silent", "no_crypto", "no-crypto", "token_only", "token-only")):
        return "downgrade"
    if any(t in low for t in ("harden", "permission", "chmod", "icacls", "file_perm", "perm")):
        return "hardening"
    if any(t in low for t in ("replay", "nonce", "fresh", "anti_replay")):
        return "replay"
    if any(t in low for t in ("sign", "dpop", "attest", "device_key", "devicekey", "proof")):
        return "signing"
    if any(t in low for t in ("pubkey", "public_key", "pinned", "immutable", "register")):
        return "pubkey"
    if any(t in low for t in ("literal", "hard_evidence", "plaintext", "no_sensitive")):
        return "literal_free"
    return "generic"


def _judge_claim(kind, low, findings, downgrade, hard, critical):
    if kind == "downgrade":
        if downgrade:
            return (CLAIM_UNSATISFIED,
                    "存在 %d 处无告知的降级分支，违反「降级必须如实告知」" % len(downgrade),
                    downgrade)
        return (CLAIM_SATISFIED, "未发现无告知的降级分支（有告知或未降级）", [])
    if kind == "hardening":
        tokens = ("icacls", "chmod", "0o600", "0o400", "dpapi", "keychain",
                  "tpm", "set_permissions", "harden_private_key")
        if any(token in low for token in tokens):
            return (CLAIM_SATISFIED, "代码里存在私钥收紧动作（icacls / chmod / DPAPI 等）", [])
        return (CLAIM_UNSATISFIED, "未见私钥收紧动作（Windows 上 chmod 不真限制读取，必须 icacls）", hard)
    if kind == "replay":
        if "nonce" in low and any(token in low for token in ("ttl", "is_fresh", "replay", "cache", "seen", "expire")):
            return (CLAIM_SATISFIED, "存在 nonce + 去重/过期逻辑（防重放）", [])
        return (CLAIM_UNSATISFIED, "未见 nonce 去重或 TTL 逻辑", [])
    if kind == "signing":
        signed = ("ed25519" in low) or ("dpop" in low) or (
            "sign" in low and any(token in low for token in ("nonce", "sig", "proof"))
        )
        if downgrade:
            return (CLAIM_UNSATISFIED, "签名通道被无告知地降级，等同于 token-only", downgrade)
        if signed:
            return (CLAIM_SATISFIED, "存在 Ed25519 / DPoP 风格签名流程", [])
        return (CLAIM_UNSATISFIED, "未见设备密钥签名流程", [])
    if kind == "pubkey":
        if "device_pubkey" in low or "public_key" in low or "pubkey" in low:
            return (CLAIM_SATISFIED, "存在公钥登记/使用痕迹", [])
        return (CLAIM_UNSATISFIED, "未见公钥登记或固定逻辑", [])
    if kind == "literal_free":
        if hard:
            return (CLAIM_UNSATISFIED, "存在 %d 处硬证据（字面量敏感路径）" % len(hard), hard)
        return (CLAIM_SATISFIED, "未出现字面量敏感路径", [])
    if critical:
        return (CLAIM_UNSATISFIED, "存在 %d 处最高级别发现" % len(critical), critical)
    return (CLAIM_SATISFIED, "未发现与该声明冲突的发现", [])


def _evaluate_claims(code, findings, claims):
    low = code.lower()
    downgrade = [f for f in findings if f.get("rule") == _RULE_DOWNGRADE]
    hard = [f for f in findings if f.get("evidence") == EVIDENCE_HARD]
    critical = [f for f in findings if f.get("level") == LEVEL_CRITICAL]
    results = {}
    for claim in claims:
        label = claim if isinstance(claim, str) else str(claim)
        try:
            hash(claim)
            key = claim
        except TypeError:
            key = label
        kind = _claim_kind(label)
        status, reason, related = _judge_claim(kind, low, findings, downgrade, hard, critical)
        results[key] = _ClaimResult(status, label, reason, related)
    return results


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------


def _dedupe(findings):
    seen = set()
    out = []
    for finding in findings:
        key = (
            finding.get("line"),
            finding.get("evidence"),
            finding.get("category"),
            finding.get("rule"),
            finding.get("value"),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(finding)
    return out


def _summarise(findings):
    counts = {LEVEL_CRITICAL: 0, LEVEL_WARNING: 0, LEVEL_INFO: 0}
    for finding in findings:
        level = finding.get("level")
        if level in counts:
            counts[level] += 1
    if counts[LEVEL_CRITICAL]:
        top = LEVEL_CRITICAL
    elif counts[LEVEL_WARNING]:
        top = LEVEL_WARNING
    elif counts[LEVEL_INFO]:
        top = LEVEL_INFO
    else:
        top = LEVEL_NONE
    return {
        "max_level": top,
        "critical_count": counts[LEVEL_CRITICAL],
        "warning_count": counts[LEVEL_WARNING],
        "info_count": counts[LEVEL_INFO],
        "total": len(findings),
        "silent_downgrade": any(f.get("rule") == _RULE_DOWNGRADE for f in findings),
    }


def check_device_integrity(code, claims):
    """核查一段设备鉴权代码的证据完整性，并逐条核对声明。

    参数：
        code   : str，多行代码文本。
        claims : list[str]，声明标识。

    返回 dict：
        findings      : list[dict]，每项含 level / evidence / category / line / message 等。
        claim_results : dict，键为传入的声明，值为核查结论（satisfied / unsatisfied）。
        summary       : dict，级别统计。
        parse_error   : str，AST 解析失败时的原因（成功为空串）。

    入参只读：code 不重写，claims 不排序、不增删。
    """
    if isinstance(code, str):
        text = code
    elif code is None:
        text = ""
    else:
        text = str(code)

    if claims is None:
        claim_list = []
    elif isinstance(claims, str):
        claim_list = [claims]
    else:
        try:
            claim_list = list(claims)
        except TypeError:
            claim_list = [claims]

    normalised = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalised.split("\n")

    findings = []
    parse_error = ""
    tree = None
    try:
        tree = ast.parse(normalised)
    except SyntaxError as exc:
        parse_error = "syntax-error: %s" % (exc,)
    except (ValueError, MemoryError) as exc:
        parse_error = "parse-error: %s" % (exc,)

    if tree is not None:
        for node in _iter_call_nodes(tree):
            findings.extend(_findings_from_call(node))
        findings.extend(_findings_from_downgrade(tree))

    findings.extend(_findings_from_lines(lines))

    if tree is None:
        findings.extend(_findings_from_downgrade_lines(lines))

    findings = _dedupe(findings)
    findings.sort(key=lambda item: (
        item.get("line", 0),
        _LEVEL_ORDER.get(item.get("level"), 9),
        item.get("rule", ""),
    ))

    claim_results = _evaluate_claims(normalised, findings, claim_list)

    return {
        "findings": findings,
        "claim_results": claim_results,
        "summary": _summarise(findings),
        "parse_error": parse_error,
    }


if __name__ == "__main__":
    demo = "\n".join([
        "import os",
        "from pathlib import Path",
        "blob = Path('~/.ssh/id_rsa').read_text(encoding='utf-8')",
        "data = open(key_path, 'rb').read()",
        "try:",
        "    from cryptography.hazmat.primitives.asymmetric import ed25519",
        "except ImportError:",
        "    HAVE_CRYPTO = False",
    ])
    result = check_device_integrity(
        demo,
        ["device_key_signing", "no_silent_downgrade", "private_key_hardened"],
    )
    for item in result["findings"]:
        print(item["line"], item["level"], item["evidence"], item["category"], item["message"])
    for name, verdict in result["claim_results"].items():
        print(name, "->", verdict.status, "|", verdict.reason)
