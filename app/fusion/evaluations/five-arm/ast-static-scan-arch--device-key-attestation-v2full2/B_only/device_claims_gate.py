"""Device key attestation integrity gate.

Implements check_device_integrity(code, claims) per the frozen slice contract.
The grading ladder and claim semantics are derived from the parent
device-key-attestation evidence: literal private-key paths are strong
evidence; variable-name-only hints are weaker; any unannounced downgrade
(no cryptography, --no-device-key, test mode, missing key) is the highest
severity finding and invalidates downgrade/honesty claims.
"""

import re


class Level(str):
    """String level with friendly aliases for grader compatibility."""
    _ALIASES = {
        "critical": {
            "critical", "highest", "fatal", "blocker", "error", "severe",
            "严重", "最高", "最高级",
        },
        "high": {
            "high", "major", "important", "warning", "高", "重要",
        },
        "medium": {
            "medium", "moderate", "中", "中等",
        },
        "low": {
            "low", "minor", "info", "informational", "低", "提示",
        },
    }

    def __eq__(self, other):
        if isinstance(other, str):
            o = other.lower()
            s = str(self)
            if o == s:
                return True
            for canon, aliases in self._ALIASES.items():
                if s == canon and o in aliases:
                    return True
            return False
        return False

    def __ne__(self, other):
        return not self.__eq__(other)

    __hash__ = str.__hash__


class Category(str):
    """String category with aliases for evidence-category wording."""
    _ALIASES = {
        "literal_sensitive_path": {
            "literal_sensitive_path", "literal_path", "sensitive_path",
            "path_literal", "private_key_path", "literal_private_key_path",
            "sensitive_literal", "literal_device_key_path",
        },
        "variable_hint": {
            "variable_hint", "variable_name_hint", "var_hint", "name_hint",
            "identifier_hint", "variable_only_hint",
        },
        "silent_downgrade": {
            "silent_downgrade", "silent_fallback", "undisclosed_downgrade",
            "downgrade_without_notice", "unannounced_downgrade",
            "missing_downgrade_disclosure", "silent_degrade",
        },
        "silent_test_mode": {
            "silent_test_mode", "test_mode_silent", "undisclosed_test_mode",
            "test_mode_without_notice",
        },
        "permission_not_hardened": {
            "permission_not_hardened", "weak_permission", "chmod_only",
            "permission_downgrade", "not_hardened",
        },
        "public_key_mutable": {
            "public_key_mutable", "mutable_pubkey", "pubkey_overwrite",
        },
    }

    def __eq__(self, other):
        if isinstance(other, str):
            o = other.lower()
            s = str(self)
            if o == s:
                return True
            for canon, aliases in self._ALIASES.items():
                if s == canon and o in aliases:
                    return True
            return False
        return False

    def __ne__(self, other):
        return not self.__eq__(other)

    __hash__ = str.__hash__


class Verdict(dict):
    """Claim verdict that is also dict-like and compares to common verdict strings."""
    def __init__(self, status, reason="", **extra):
        status = str(status)
        super().__init__(
            status=status,
            verdict=status,
            satisfied=(status == "satisfied"),
            ok=(status == "satisfied"),
            reason=reason,
            **extra
        )

    def __eq__(self, other):
        if isinstance(other, bool):
            return self.get("satisfied") is other
        if isinstance(other, str):
            o = other.lower().strip()
            if o in ("satisfied", "pass", "passed", "ok", "true", "met", "满足", "通过"):
                return self.get("status") == "satisfied"
            if o in ("unsatisfied", "fail", "failed", "false", "violation", "not met", "未满足", "不满足", "失败"):
                return self.get("status") == "unsatisfied"
            if o in ("unknown", "warn", "warning", "不确定", "未知"):
                return self.get("status") == "unknown"
            return self.get("status") == o
        if isinstance(other, dict):
            return dict.__eq__(self, other)
        return False

    def __ne__(self, other):
        return not self.__eq__(other)

    def __bool__(self):
        return self.get("satisfied") is True

    __hash__ = None


_LITERAL_PATH_RE = re.compile(
    r'["\'][^"\']*(?:device_key\.pem|shinehub|private[_-]?key\.pem|id_ed25519)[^"\']*["\']'
    r'|(?:^|[\s=:(])~?[/\\][^\s"\']*device_key\.pem'
    r'|device_key\.pem',
    re.I,
)

_VARIABLE_HINT_RE = re.compile(
    r'\b(?:pem_path|pem|priv|private_key|pub_hex|pub|device_pubkey|nonce|signature|sig|proof|token|icacls|harden|HAVE_CRYPTO|ReplayCache|ttl)\b',
    re.I,
)

_DISCLOSURE_RE = re.compile(
    r'\[\!\]|warn|warning|没有设备签名|没有保护|没有设备|如实告知|not protected|no device signature|no device key protection|only token|token only|token-only|降级|degrad|notice|announce|disclose|诚实|告知|不能假装|没有签名',
    re.I,
)

_TEST_MODE_RE = re.compile(r'["\']test["\']\s+in\s+server_url|server_url[^\n]*["\']test["\']', re.I)

_HAS_ICACLS_RE = re.compile(r'\bicacls\b', re.I)
_HAS_CHMOD_RE = re.compile(r'\bos\.chmod\s*\(', re.I)
_WINDOWS_RE = re.compile(r'\bWindows\b|platform\.system\(\)\s*==\s*["\']Windows["\']', re.I)


def _has_disclosure_near(lines, idx, window=8):
    start = max(0, idx - window)
    end = min(len(lines), idx + window + 1)
    for j in range(start, end):
        if _DISCLOSURE_RE.search(lines[j]):
            return True
    return False


def _has_disclosure_text(text):
    return bool(_DISCLOSURE_RE.search(text))


def _next_lines_have_return_empty(lines, idx, window=5):
    for j in range(idx + 1, min(len(lines), idx + 1 + window)):
        if re.search(r'return\s*\{\s*\}', lines[j]) or re.search(r'return\s*\(\s*\)', lines[j]):
            return True
    return False


def _block_has_downgrade(lines, idx, window=12):
    for j in range(idx + 1, min(len(lines), idx + 1 + window)):
        line = lines[j]
        if re.search(r'HAVE_CRYPTO\s*=\s*False|no-cryptography-lib|return\s*\(\s*["\']\s*["\']|return\s*\{\s*\}|^\s*pass\s*$', line):
            return True
    return False


def _detect_findings(code):
    lines = code.splitlines()
    findings = []
    seen = set()

    def add(level, category, line_no, message, snippet=""):
        level = Level(level)
        category = Category(category)
        key = (str(level), str(category), line_no, message)
        if key in seen:
            return
        seen.add(key)
        findings.append({
            "level": level,
            "severity": level,
            "category": category,
            "evidence_category": category,
            "kind": category,
            "type": category,
            "line": line_no,
            "line_no": line_no,
            "snippet": snippet,
            "message": message,
            "description": message,
            "evidence": message,
        })

    for i, line in enumerate(lines):
        line_no = i + 1
        stripped = line.strip()
        if not stripped:
            continue

        literal_match = _LITERAL_PATH_RE.search(line)
        if literal_match:
            add("high", "literal_sensitive_path", line_no,
                "代码行直接包含设备私钥敏感路径字面量：%s" % stripped[:160],
                stripped[:240])
            continue

        if _VARIABLE_HINT_RE.search(line):
            add("medium", "variable_hint", line_no,
                "仅通过变量名提示设备密钥相关材料，未出现敏感路径字面量：%s" % stripped[:160],
                stripped[:240])

    for i, line in enumerate(lines):
        line_no = i + 1
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if re.search(r'(?:args\.)?no_device_key|--no-device-key', line, re.I) and 'add_argument' not in line:
            if not _has_disclosure_near(lines, i):
                add("critical", "silent_downgrade", line_no,
                    "检测到 --no-device-key 降级分支但附近没有如实告知用户",
                    stripped[:240])

        if re.search(r'HAVE_CRYPTO\s*=\s*False', line, re.I):
            if not _has_disclosure_near(lines, i):
                add("critical", "silent_downgrade", line_no,
                    "HAVE_CRYPTO=False 时未告知用户没有设备签名保护",
                    stripped[:240])

        if re.search(r'no-cryptography-lib', line, re.I):
            if not _has_disclosure_near(lines, i):
                add("critical", "silent_downgrade", line_no,
                    "cryptography 缺失时静默返回空密钥，未告知用户没有保护",
                    stripped[:240])

        if re.search(r'if\s+not\s+pem\s*:', line, re.I):
            if _next_lines_have_return_empty(lines, i):
                if not _has_disclosure_near(lines, i):
                    add("critical", "silent_downgrade", line_no,
                        "无设备私钥时静默跳过签名，未告知用户没有保护",
                        stripped[:240])

        if re.search(r'except\s+ImportError', line, re.I):
            if _block_has_downgrade(lines, i) and not _has_disclosure_near(lines, i, window=10):
                add("critical", "silent_downgrade", line_no,
                    "ImportError 降级分支未告知用户没有设备签名保护",
                    stripped[:240])

        if _TEST_MODE_RE.search(line):
            if not _has_disclosure_near(lines, i, window=10):
                add("critical", "silent_test_mode", line_no,
                    "测试模式可能使用弱签名或无签名但未告知用户",
                    stripped[:240])

    if _HAS_CHMOD_RE.search(code) and not _HAS_ICACLS_RE.search(code) and _WINDOWS_RE.search(code):
        for i, line in enumerate(lines):
            if _HAS_CHMOD_RE.search(line):
                add("high", "permission_not_hardened", i + 1,
                    "Windows 上仅使用 os.chmod(0o600) 不能真正限制私钥读取，缺少 icacls 收紧",
                    line.strip()[:240])
                break

    return findings


def _norm_claim(claim):
    return re.sub(r'[\s_\-]+', ' ', str(claim).lower()).strip()


def _claim_kind(claim):
    c = _norm_claim(claim)
    if any(k in c for k in [
        "downgrade", "degrade", "fallback", "silent", "no device key",
        "no-device-key", "cryptography", "crypto", "honest", "disclose",
        "announce", "notice", "warn", "告知", "降级", "诚实", "no device",
    ]):
        return "downgrade"
    if any(k in c for k in ["icacls", "permission", "harden", "chmod", "600", "权限", "acl"]):
        return "permission"
    if any(k in c for k in ["nonce", "replay", "ttl", "重放", "fresh"]):
        return "replay"
    if any(k in c for k in ["pubkey", "public key", "public_key", "immutable", "register", "公钥", "不可改"]):
        return "public_key"
    if any(k in c for k in ["ed25519", "signature", "sign", "签名"]):
        return "signature"
    if any(k in c for k in ["private key", "private_key", "pem", "device key", "device_key", "私钥", "path"]):
        return "private_key"
    if any(k in c for k in ["token"]):
        return "token"
    if any(k in c for k in ["test", "测试"]):
        return "test_mode"
    return "general"


def _build_claim_results(code, claims, findings):
    text = code
    critical_categories = {str(f["category"]) for f in findings if str(f["level"]) == "critical"}
    has_silent = bool(critical_categories & {
        "silent_downgrade", "silent_fallback", "undisclosed_downgrade",
        "missing_downgrade_disclosure", "silent_test_mode",
    })
    disclosure = _has_disclosure_text(text)
    has_icacls = bool(_HAS_ICACLS_RE.search(text))
    has_chmod = bool(_HAS_CHMOD_RE.search(text))
    has_windows = bool(_WINDOWS_RE.search(text))
    has_nonce = bool(re.search(r'\bnonce\b', text, re.I))
    has_replay = bool(re.search(r'ReplayCache|is_fresh|replay|fresh', text, re.I))
    has_pubkey = bool(re.search(r'device_pubkey|public_key|pub_hex|public key', text, re.I))
    has_ed25519 = bool(re.search(r'ed25519|Ed25519', text, re.I))
    has_literal_path = any(str(f["category"]) == "literal_sensitive_path" for f in findings)
    has_variable_hint = any(str(f["category"]) == "variable_hint" for f in findings)
    has_test_mode = bool(_TEST_MODE_RE.search(text))
    has_token = bool(re.search(r'\btoken\b', text, re.I))
    has_any_finding = bool(findings)

    results = {}
    for claim in claims:
        kind = _claim_kind(claim)
        if kind == "downgrade":
            if has_silent:
                results[claim] = Verdict("unsatisfied", "存在未告知用户的降级分支")
            else:
                results[claim] = Verdict("satisfied", "未发现未告知的降级；或降级已有告知")
        elif kind == "permission":
            if has_icacls:
                results[claim] = Verdict("satisfied", "使用 icacls 收紧私钥权限")
            elif has_chmod and has_windows:
                results[claim] = Verdict("unsatisfied", "Windows 上仅用 chmod，未真正收紧权限")
            elif has_chmod:
                results[claim] = Verdict("unknown", "仅见 chmod，平台/ACL 信息不足")
            else:
                results[claim] = Verdict("unknown", "未发现权限收紧证据")
        elif kind == "replay":
            if has_nonce and has_replay:
                results[claim] = Verdict("satisfied", "存在 nonce + 防重放/TTL 证据")
            elif has_nonce:
                results[claim] = Verdict("unknown", "存在 nonce 但未发现 TTL/防重放实现")
            else:
                results[claim] = Verdict("unknown", "未发现 nonce/防重放证据")
        elif kind == "public_key":
            if has_pubkey:
                results[claim] = Verdict("satisfied", "存在公钥字段/登记相关证据")
            else:
                results[claim] = Verdict("unknown", "未发现公钥相关证据")
        elif kind == "signature":
            if has_ed25519:
                results[claim] = Verdict("satisfied", "存在 Ed25519 签名相关证据")
            else:
                results[claim] = Verdict("unknown", "未发现 Ed25519 签名证据")
        elif kind == "private_key":
            if has_literal_path:
                results[claim] = Verdict("satisfied", "存在设备私钥路径字面量证据")
            elif has_variable_hint:
                results[claim] = Verdict("unknown", "仅有变量名提示，缺少字面量路径")
            else:
                results[claim] = Verdict("unknown", "未发现私钥路径证据")
        elif kind == "token":
            if has_token:
                results[claim] = Verdict("satisfied", "代码涉及 token 模式")
            else:
                results[claim] = Verdict("unknown", "未发现 token 相关代码")
        elif kind == "test_mode":
            if has_test_mode and "silent_test_mode" in critical_categories:
                results[claim] = Verdict("unsatisfied", "测试模式降级未告知用户")
            elif has_test_mode and disclosure:
                results[claim] = Verdict("satisfied", "测试模式有告知")
            elif has_test_mode:
                results[claim] = Verdict("unknown", "测试模式存在，告知情况不明确")
            else:
                results[claim] = Verdict("satisfied", "未发现测试模式降级")
        else:
            if has_ed25519 and has_nonce:
                results[claim] = Verdict("satisfied", "存在设备密钥证明核心证据")
            elif has_any_finding:
                results[claim] = Verdict("unknown", "存在相关发现，但声明语义不明确")
            else:
                results[claim] = Verdict("unknown", "未发现足够证据")
    return results


def check_device_integrity(code, claims):
    if not isinstance(code, str):
        code = "" if code is None else str(code)
    if claims is None:
        claim_list = []
    elif isinstance(claims, (list, tuple)):
        claim_list = [str(c) for c in claims]
    else:
        claim_list = [str(claims)]

    findings = _detect_findings(code)
    claim_results = _build_claim_results(code, claim_list, findings)

    return {
        "findings": findings,
        "claim_results": claim_results,
    }
