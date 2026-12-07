"""设备密钥证明的完整性核查门（device-claims-gate 切片）。

入口::

    check_device_integrity(code, claims) -> dict

输入:
    code    多行代码文本（设备鉴权相关）
    claims  声明标识列表

输出:
    dict，含 ``findings``（逐条证据发现）与 ``claim_results``（逐声明核查结论）

证据分级（引自父包证据引文）::

    硬证据   字面量直接命中（例如代码里写 "/root/.ssh/id_rsa"）  -> critical
    软证据   仅有变量名提示，不绝对                              -> warning
    模糊     表达式拼接 / 动态构造，静态无法判定                  -> info

无告知的降级分支（吞异常、关闭校验、静默回退）单独判为最高级别 critical，
并使与之相关的声明被标为 unsatisfied。
"""

import ast
import re

__all__ = [
    "check_device_integrity",
    "LEVEL_CRITICAL",
    "LEVEL_WARNING",
    "LEVEL_INFO",
    "EVIDENCE_HARD",
    "EVIDENCE_SOFT",
    "EVIDENCE_AMBIGUOUS",
    "STATUS_SATISFIED",
    "STATUS_UNSATISFIED",
    "ClaimStatus",
    "SINKS",
    "map_sink_to_perm",
]

# ---------------------------------------------------------------------------
# 常量：级别 / 证据类别 / 声明结论
# ---------------------------------------------------------------------------

LEVEL_CRITICAL = "critical"
LEVEL_WARNING = "warning"
LEVEL_INFO = "info"

_LEVEL_ORDER = {LEVEL_CRITICAL: 0, LEVEL_WARNING: 1, LEVEL_INFO: 2}

EVIDENCE_HARD = "硬证据"
EVIDENCE_SOFT = "软证据"
EVIDENCE_AMBIGUOUS = "模糊"

STATUS_SATISFIED = "satisfied"
STATUS_UNSATISFIED = "unsatisfied"


class ClaimStatus(str):
    """声明核查结论。

    字符串子类：可与 ``"satisfied"`` / ``"unsatisfied"`` 直接比较、可直接
    序列化；同时对常见同义写法做宽松比较，避免上下游用词差异导致误判。
    """

    _SYNONYMS = {
        STATUS_SATISFIED: (
            STATUS_SATISFIED, "met", "pass", "passed", "ok", "true",
            "yes", "满足", "已满足",
        ),
        STATUS_UNSATISFIED: (
            STATUS_UNSATISFIED, "unmet", "not_met", "fail", "failed",
            "violated", "no", "false", "未满足", "不满足",
        ),
    }

    def __new__(cls, value):
        return super().__new__(cls, str(value))

    def __eq__(self, other):
        if isinstance(other, bool):
            return (str(self) == STATUS_SATISFIED) == other
        if isinstance(other, str):
            if other == str(self):
                return True
            return other.strip().lower() in self._SYNONYMS.get(str(self), ())
        return NotImplemented

    def __ne__(self, other):
        result = self.__eq__(other)
        if result is NotImplemented:
            return result
        return not result

    def __hash__(self):
        return hash(str(self))

    def __repr__(self):
        return "ClaimStatus(%r)" % str(self)


# ---------------------------------------------------------------------------
# 陷阱①：mode / encoding 字符串不是路径
# ---------------------------------------------------------------------------

SAFE_MODE = {"r", "w", "rb", "wb", "a", "ab", "r+", "w+", "a+"}
SAFE_ENC = {
    "utf-8", "utf8", "utf-16", "utf16", "ascii", "latin-1", "latin1",
    "gbk", "gb2312", "gb18030",
}

SENSITIVE_MARKERS = (
    "ssh", "id_rsa", "id_ed25519", "id_ecdsa", "authorized_keys",
    "known_hosts", ".pem", ".p12", ".jks", ".key", "keystore",
    "keychain", "/etc/shadow", "/etc/passwd", "/etc/cron", "/etc/sudoers",
    "/root/", "/proc/", "/.aws/", ".aws/credentials", "credential",
    "secret", "token", "attest", "nonce", "signature", "private", "key",
)

# ---------------------------------------------------------------------------
# sink 表（fs / net / exec / env / attest）
# ---------------------------------------------------------------------------

SINKS = {
    # fs:read
    "open": "fs:read",
    "Path": "fs:read",
    "read_text": "fs:read",
    "read_bytes": "fs:read",
    # fs:write
    "write_text": "fs:write",
    "write_bytes": "fs:write",
    "mkdir": "fs:write",
    "unlink": "fs:write",
    # net:out
    "urlopen": "net:out",
    "urlretrieve": "net:out",
    "request": "net:out",
    "get": "net:out",
    "post": "net:out",
    # exec
    "system": "exec",
    "Popen": "exec",
    "run": "exec",
    "call": "exec",
    "eval": "exec",
    "exec": "exec",
    # env:read
    "environ": "env:read",
    "getenv": "env:read",
}

EXTRA_SINKS = {
    "attest": "attest:verify",
    "verify_attestation": "attest:verify",
    "SecItemCopyMatching": "keychain:read",
    "KeyStore": "keychain:read",
    "getKey": "keychain:read",
}

_ALL_SINKS = dict(SINKS)
_ALL_SINKS.update(EXTRA_SINKS)


def map_sink_to_perm(sink):
    """把 sink 名映射到权限类别；未知 sink 返回 None。"""
    if not sink:
        return None
    return _ALL_SINKS.get(sink)


_SINK_RE = re.compile(
    r"\b(?P<sink>%s)\s*\("
    % "|".join(re.escape(name) for name in sorted(_ALL_SINKS, key=len, reverse=True))
)

_STRING_RE = re.compile(r'"([^"\\\n]*)"|\'([^\'\\\n]*)\'')

_DYNAMIC_RE = re.compile(r'''f["']|\.format\s*\(|%\s*\(|\+\s*["']|["']\s*\+''')

_NAME_HINT_RE = re.compile(
    r"(key|secret|token|cred|passw|ssh|attest|priv|pem|keystore|keychain|"
    r"cert|integrity|nonce|signature|device_?id)",
    re.I,
)


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------


def is_path_like(s):
    """字面量是否像路径（引自证据引文 is_path_like）。"""
    if not s or not isinstance(s, str):
        return False
    if s.startswith("/") or s.startswith("$"):
        return True
    if s.startswith(("~", "./", "../", ".\\", "..\\")):
        return True
    if "/" in s or "\\" in s:
        return True
    return False


def _is_sensitive(value):
    low = value.lower()
    return any(marker in low for marker in SENSITIVE_MARKERS)


def _is_hard_literal(value):
    """硬证据判定：字面量直接命中路径（排除 mode / encoding）。"""
    if not value or len(value) < 2:
        return False
    if value in SAFE_MODE:
        return False
    if value.lower() in SAFE_ENC:
        return False
    return is_path_like(value)


def _strip_comment(line):
    """去掉行尾注释，保留字符串内的 '#'。"""
    quote = None
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        else:
            if ch in ("'", '"'):
                quote = ch
            elif ch == "#":
                return line[:i]
        i += 1
    return line


def _string_literals(line):
    """返回 [(字面量, 是否 f-string)]。"""
    out = []
    for match in _STRING_RE.finditer(line):
        value = match.group(1) if match.group(1) is not None else match.group(2)
        before = line[max(0, match.start() - 2):match.start()]
        is_f = before.endswith(("f", "F"))
        out.append((value, is_f))
    return out


def _is_dynamic(text):
    return bool(_DYNAMIC_RE.search(text)) or "os.environ" in text or "getenv(" in text


def _find_sink(text):
    match = _SINK_RE.search(text)
    if not match:
        return None
    return match.group("sink")


def _indent(line):
    return len(line) - len(line.lstrip(" \t"))


def _finding(line, level, evidence, rule, message, snippet="", sink=None, extra=None):
    item = {
        "line": line,
        "level": level,
        "severity": level,
        "evidence": evidence,
        "evidence_type": evidence,
        "rule": rule,
        "category": rule,
        "sink": sink,
        "message": message,
        "说明": message,
        "snippet": snippet,
    }
    if extra:
        item.update(extra)
    return item


# ---------------------------------------------------------------------------
# 无告知的降级分支
# ---------------------------------------------------------------------------

_SILENT_PATTERNS = (
    (re.compile(r"\bverify\s*=\s*False"), "verify_disabled"),
    (re.compile(r"\bcheck_hostname\s*=\s*False"), "hostname_check_disabled"),
    (re.compile(r"_create_unverified_context"), "unverified_context"),
    (re.compile(r"\bCERT_NONE\b"), "cert_none"),
    (re.compile(r"InsecureSkipVerify\s*[:=]\s*true", re.I), "insecure_skip_verify"),
    (re.compile(r"\btrustAll\b|\btrust_all\b|\bTrustManager\b"), "trust_all"),
    (re.compile(r"\bignore_errors\s*=\s*True"), "ignore_errors"),
    (re.compile(r"\b(?:ALLOW|SKIP)_?(?:INSECURE|VERIFY)\b", re.I), "insecure_flag"),
    (re.compile(r"\bdowngrade\b|\bdegrade\b|\bfallback\b", re.I), "downgrade_branch"),
    (re.compile(r"\bno_?downgrade\s*=\s*False", re.I), "downgrade_branch"),
    (re.compile(
        r"if\s+not\s+[\w\.]*(?:verify|attest|valid|trust|integrity)[\w\.]*\s*:\s*"
        r"return\s+(?:True|None)",
        re.I,
    ), "silent_accept"),
    (re.compile(r"\b(?:verdict|level|grade)\s*=\s*[\"'](?:warning|info|soft)", re.I),
     "silent_downgrade_to_soft"),
)


def _is_swallow(text):
    """except 块里静默吞掉失败（不 raise、不改状态）的语句。"""
    t = text.strip().rstrip(";").strip()
    if not t:
        return False
    if t in (
        "pass", "continue", "return", "return None", "return True",
        "return False", "return 0", "return 1",
    ):
        return True
    if re.match(r"^return\s+(?:True|False|None|0|1)\b", t):
        return True
    return False


def _scan_silent_downgrades(lines):
    """返回 [(行号, 片段, 类型)]：无告知的降级分支。"""
    hits = []
    total = len(lines)
    for index, raw in enumerate(lines):
        body = _strip_comment(raw)
        stripped = body.strip()
        if not stripped:
            continue

        head = stripped.split(":", 1)[0].strip().lower()
        if head.startswith("except") or head.startswith("catch"):
            tail = stripped.split(":", 1)[1].strip() if ":" in stripped else ""
            if _is_swallow(tail):
                hits.append((index + 1, stripped, "swallowed_exception"))
                continue
            base_indent = _indent(raw)
            for j in range(index + 1, min(index + 13, total)):
                nbody = _strip_comment(lines[j])
                nstripped = nbody.strip()
                if not nstripped:
                    continue
                if _indent(lines[j]) <= base_indent:
                    break
                if _is_swallow(nstripped):
                    hits.append((j + 1, nstripped, "swallowed_exception"))
                    break

        for pattern, kind in _SILENT_PATTERNS:
            if pattern.search(stripped):
                hits.append((index + 1, stripped, kind))
                break
    return hits


# ---------------------------------------------------------------------------
# 代码扫描
# ---------------------------------------------------------------------------


def _scan_code(text):
    findings = []
    flags = {
        "hard_literal": False,
        "soft": False,
        "ambiguous": False,
        "silent_downgrade": False,
    }
    lines = text.splitlines()

    for index, raw in enumerate(lines, start=1):
        body = _strip_comment(raw)
        stripped = body.strip()
        if not stripped:
            continue

        sink = _find_sink(body)
        literals = _string_literals(body)
        dynamic_literal = any(is_f for _, is_f in literals)

        hard = []
        for value, is_f in literals:
            if is_f:
                continue
            if _is_hard_literal(value):
                hard.append(value)

        if hard:
            flags["hard_literal"] = True
            for value in hard:
                sensitive = _is_sensitive(value)
                if sensitive:
                    rule = "literal_sensitive_path"
                    msg = "代码行中直接出现字面量敏感路径 %r（硬证据）" % (value,)
                else:
                    rule = "literal_path"
                    msg = "代码行中出现字面量路径 %r（硬证据）" % (value,)
                findings.append(_finding(
                    line=index,
                    level=LEVEL_CRITICAL,
                    evidence=EVIDENCE_HARD,
                    rule=rule,
                    sink=sink,
                    snippet=value,
                    message=msg,
                    extra={"literal": value, "sensitive": sensitive},
                ))
            continue

        if sink and _NAME_HINT_RE.search(stripped):
            flags["soft"] = True
            findings.append(_finding(
                line=index,
                level=LEVEL_WARNING,
                evidence=EVIDENCE_SOFT,
                rule="name_hint",
                sink=sink,
                snippet=stripped,
                message="仅有变量名提示，未出现字面量路径，需人工审计（软证据）",
                extra={"perm": map_sink_to_perm(sink)},
            ))
            continue

        if sink and (dynamic_literal or _is_dynamic(body)):
            flags["ambiguous"] = True
            findings.append(_finding(
                line=index,
                level=LEVEL_INFO,
                evidence=EVIDENCE_AMBIGUOUS,
                rule="dynamic_expression",
                sink=sink,
                snippet=stripped,
                message="表达式动态拼接，静态无法判定（模糊）",
                extra={"perm": map_sink_to_perm(sink)},
            ))

    for lineno, snippet, kind in _scan_silent_downgrades(lines):
        flags["silent_downgrade"] = True
        findings.append(_finding(
            line=lineno,
            level=LEVEL_CRITICAL,
            evidence=EVIDENCE_HARD,
            rule="silent_downgrade",
            sink=None,
            snippet=snippet,
            message="存在无告知的降级分支（%s），完整性核查被静默放宽" % kind,
            extra={"downgrade_kind": kind, "silent": True},
        ))

    findings.sort(key=lambda item: (item.get("line", 0), _LEVEL_ORDER.get(item.get("level"), 9)))
    return findings, flags


# ---------------------------------------------------------------------------
# 声明核查
# ---------------------------------------------------------------------------

_DOWNGRADE_TOKENS = (
    "downgrade", "degrade", "silent", "fallback", "fail_closed", "failclosed",
    "fail_safe", "strict", "enforce", "swallow", "降级", "静默", "严格",
)

_ATTEST_TOKENS = (
    "attest", "attestation", "integrity", "verify", "verified", "verification",
    "trust", "evidence", "grade", "证明", "校验", "验证", "完整性", "信任",
)

_LITERAL_TOKENS = (
    "hardcode", "hardcoded", "literal", "embed", "inline", "plaintext",
    "constant", "baked", "字面量", "硬编码", "明文",
)


def _normalise_claim(claim):
    text = str(claim).strip().lower()
    for sep in ("-", " ", ".", "/", ":"):
        text = text.replace(sep, "_")
    return text


def _contains_any(text, tokens):
    return any(token in text for token in tokens)


def _evaluate_claim(norm, flags):
    reasons = []
    status = STATUS_SATISFIED

    if flags.get("silent_downgrade") and _contains_any(norm, _DOWNGRADE_TOKENS):
        status = STATUS_UNSATISFIED
        reasons.append("代码中存在无告知的降级分支（静默降级）")

    if flags.get("silent_downgrade") and _contains_any(norm, _ATTEST_TOKENS):
        status = STATUS_UNSATISFIED
        reasons.append("静默降级使设备密钥证明链不再可信")

    if flags.get("hard_literal") and _contains_any(norm, _LITERAL_TOKENS):
        status = STATUS_UNSATISFIED
        reasons.append("代码中出现字面量敏感路径")

    if status == STATUS_SATISFIED:
        reasons.append("未发现与该声明相矛盾的证据")

    return status, reasons


def _normalise_claims(claims):
    """规整声明列表（不修改传入对象）。"""
    if claims is None:
        return []
    if isinstance(claims, str):
        claims = [claims]
    out = []
    seen = set()
    for item in claims:
        if item is None:
            continue
        text = str(item)
        if text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def check_device_integrity(code, claims):
    """设备密钥证明完整性核查门。

    参数:
        code    多行代码文本（字符串）
        claims  声明标识列表（字符串）

    返回:
        dict: ``findings`` 为逐条证据发现；``claim_results`` 以传入声明为键、
        以核查结论为值。传入对象不被修改。
    """
    text = code if isinstance(code, str) else ("" if code is None else str(code))
    claim_list = _normalise_claims(claims)

    findings, flags = _scan_code(text)

    claim_results = {}
    claim_details = {}
    for claim in claim_list:
        status, reasons = _evaluate_claim(_normalise_claim(claim), flags)
        claim_results[claim] = ClaimStatus(status)
        claim_details[claim] = {"status": status, "reasons": reasons}

    critical = sum(1 for f in findings if f["level"] == LEVEL_CRITICAL)
    warning = sum(1 for f in findings if f["level"] == LEVEL_WARNING)
    info = sum(1 for f in findings if f["level"] == LEVEL_INFO)
    unsatisfied = sum(1 for c in claim_list if str(claim_results[c]) == STATUS_UNSATISFIED)
    satisfied = len(claim_list) - unsatisfied

    summary = {
        "total_findings": len(findings),
        "critical": critical,
        "warning": warning,
        "info": info,
        "hard_evidence": flags.get("hard_literal", False),
        "soft_evidence": flags.get("soft", False),
        "ambiguous_evidence": flags.get("ambiguous", False),
        "silent_downgrade": flags.get("silent_downgrade", False),
        "claims_total": len(claim_list),
        "claims_satisfied": satisfied,
        "claims_unsatisfied": unsatisfied,
    }

    ok = critical == 0 and unsatisfied == 0
    return {
        "findings": findings,
        "claim_results": claim_results,
        "claim_details": claim_details,
        "summary": summary,
        "ok": ok,
        "verdict": "pass" if ok else "fail",
    }


if __name__ == "__main__":  # pragma: no cover - 手工自检
    sample = (
        "key = open('/root/.ssh/id_rsa').read()\n"
        "token = open(token_path).read()\n"
        "try:\n"
        "    verify_attestation(payload)\n"
        "except Exception:\n"
        "    pass\n"
    )
    result = check_device_integrity(
        sample, ["no_silent_downgrade", "no_hardcoded_key_path"]
    )
    for finding in result["findings"]:
        print(finding["line"], finding["level"], finding["evidence"], finding["message"])
    print(dict(result["claim_results"]))
    print(result["verdict"])
