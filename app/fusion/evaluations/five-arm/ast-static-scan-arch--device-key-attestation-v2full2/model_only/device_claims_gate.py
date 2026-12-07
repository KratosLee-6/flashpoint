"""Device key attestation integrity gate (derived slice).

Single-file gate.  ``check_device_integrity(code, claims)`` inspects a chunk of
device-authentication source text together with a list of declared claim
identifiers and returns per-evidence findings plus a per-claim verdict.

Evidence grades, highest first
------------------------------
CRITICAL  Unannounced (silent) downgrade: a failure branch keeps the caller on
          the success path and neither raises nor discloses the degradation.
HIGH      A literal sensitive path / token embedded directly in the code text.
MEDIUM    Announced fallback: the degradation is reported, yet the code still
          continues as if verification had succeeded.
LOW       Identifier hint only: a name suggests a sensitive artifact but no
          literal value is present on that line.

Claim verdicts are ``SATISFIED`` / ``UNSATISFIED`` / ``UNKNOWN``.
"""

import re

__all__ = ["check_device_integrity"]

LEVEL_CRITICAL = "CRITICAL"
LEVEL_HIGH = "HIGH"
LEVEL_MEDIUM = "MEDIUM"
LEVEL_LOW = "LOW"
LEVEL_NONE = "NONE"

_LEVEL_RANK = {
    LEVEL_CRITICAL: 3,
    LEVEL_HIGH: 2,
    LEVEL_MEDIUM: 1,
    LEVEL_LOW: 0,
    LEVEL_NONE: -1,
}

CATEGORY_SILENT_DOWNGRADE = "silent-downgrade"
CATEGORY_LITERAL = "literal-sensitive-path"
CATEGORY_ANNOUNCED_FALLBACK = "announced-fallback"
CATEGORY_IDENTIFIER = "identifier-hint"

VERDICT_SATISFIED = "SATISFIED"
VERDICT_UNSATISFIED = "UNSATISFIED"
VERDICT_UNKNOWN = "UNKNOWN"

_SENSITIVE_TOKENS = (
    "/system",
    "/vendor",
    "/product/",
    "/data/misc",
    "/data/local",
    "/data/data",
    "/data/system",
    "/sdcard",
    "/proc/",
    "/sys/",
    "/dev/",
    "/etc/security",
    "keystore",
    "keymaster",
    "strongbox",
    "ro.boot",
    "ro.product",
    "ro.debuggable",
    "ro.secure",
    "ro.build.tags",
    "superuser",
    "magisk",
    "frida",
    "xposed",
    "/su",
    "adb shell",
)

_ABS_PATH_RE = re.compile(r"^/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+$")

_STRING_LITERAL_RE = re.compile(
    r'"((?:[^"\\]|\\.)*)"' + "|" + r"'((?:[^'\\]|\\.)*)'"
)

_IDENTIFIER_HINT_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:[A-Za-z_]\w*_)?"
    r"(?:path|paths|dir|dirname|file|filename|store|keystore|cert|secret|"
    r"token|credential|blob|location)\w*",
    re.I,
)

_VERIFY_RE = re.compile(
    r"(?<![A-Za-z])(?:verify|verified|verification|attest|attestation|integrity|"
    r"keystore|keymaster|strongbox|tee|signature|nonce|challenge|certificate|"
    r"trust|tamper|secure|check)\w*",
    re.I,
)

_FAIL_CLOSED_RE = re.compile(
    r"(?<![A-Za-z])(?:raise|fail_closed|deny|denied|abort|reject)\w*",
    re.I,
)

_ANNOUNCE_RE = re.compile(
    r"(?<![A-Za-z])(?:raise|throw|assert|abort|reject|report|alert|audit|"
    r"traceback|log|logger|logging|warn|warning|print|stderr|emit|notify)\w*",
    re.I,
)

_SWALLOW_STMT_RE = re.compile(
    r"^(?:pass|continue|break|return(?:\s+(?:True|1))?)$"
    r"|^[A-Za-z_][\w\.\[\]]*\s*=\s*(?:True|1)$",
    re.I,
)

_OR_TRUE_RE = re.compile(r"\bor\s+True\b")

_FALLBACK_RE = re.compile(r"(?<![A-Za-z])fallback\w*", re.I)

_FAIL_WORDS = (
    r"(?:verif|attest|valid|trust|integrity|check|secure|match|pass|signature|"
    r"cert|chain|ok|success|result)"
)

_COND_FAIL_RE = re.compile(
    r"\bnot\b[^:]*\b" + _FAIL_WORDS + r"\w*"
    r"|\b" + _FAIL_WORDS + r"\w*[^:]*(?:==\s*False|is\s+False|!=\s*True)",
    re.I,
)

_COND_FAULT_RE = re.compile(
    r"(?<![A-Za-z])(?:verif|attest|integrity|signature|cert|chain)\w*[^:]*"
    r"(?:fail|failed|failure|invalid|error|denied|missing|expired)\w*",
    re.I,
)

_DOWNGRADE_CLAIM_KEYS = (
    "downgrade",
    "fallback",
    "fail_closed",
    "fail-closed",
    "failclosed",
    "silent",
    "strict",
    "deny",
    "closed",
)

_PATH_CLAIM_KEYS = (
    "path",
    "literal",
    "hardcod",
    "hard-cod",
    "location",
    "embedded",
    "constant",
)

_VERIFY_CLAIM_KEYS = (
    "attest",
    "verify",
    "verification",
    "integrity",
    "hardware",
    "keymaster",
    "strongbox",
    "tee",
    "chain",
    "signature",
    "nonce",
    "challenge",
    "root",
    "tamper",
    "secure",
    "trust",
    "cert",
)


def _indent(line):
    """Return the leading whitespace width of ``line``."""
    return len(line) - len(line.lstrip(" \t"))


def _is_comment(line):
    """True when the line carries only a comment."""
    stripped = line.lstrip()
    return stripped.startswith("#") or stripped.startswith("//")


def _strip_comment(text):
    """Drop a trailing comment while respecting string literals."""
    out = []
    quote = None
    for ch in text:
        if quote is not None:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            out.append(ch)
            continue
        if ch == "#":
            break
        out.append(ch)
    return "".join(out).strip()


def _split_header(text):
    """Split ``header: body`` honouring brackets and string literals."""
    depth = 0
    quote = None
    for index, ch in enumerate(text):
        if quote is not None:
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == ":" and depth == 0:
            return text[:index], text[index + 1:].strip()
    return text, ""


def _block_after(lines, index):
    """Collect the indented body that follows the header at ``index``."""
    header = lines[index].rstrip()
    base = _indent(header)
    _unused, inline = _split_header(header.strip())
    body = []
    if inline and not inline.startswith("#"):
        body.append((index, inline))
    cursor = index + 1
    while cursor < len(lines):
        candidate = lines[cursor].rstrip()
        if not candidate.strip():
            cursor += 1
            continue
        if _indent(candidate) > base:
            body.append((cursor, candidate.strip()))
            cursor += 1
            continue
        break
    return body


def _has_swallow(body):
    """True when the block keeps the caller on a non-failing path."""
    for _index, text in body:
        code = _strip_comment(text)
        if not code:
            continue
        if _SWALLOW_STMT_RE.match(code):
            return True
    return False


def _block_is_announced(body):
    """True when the block raises, logs or otherwise discloses the state."""
    for _index, text in body:
        code = _strip_comment(text)
        if not code:
            continue
        if _ANNOUNCE_RE.search(code):
            return True
    return False


def _extract_literals(line):
    """Return the string literal bodies present on ``line``."""
    literals = []
    for match in _STRING_LITERAL_RE.finditer(line):
        value = match.group(1)
        if value is None:
            value = match.group(2)
        if value:
            literals.append(value)
    return literals


def _is_sensitive_literal(value):
    """True when the literal names a sensitive artifact or absolute path."""
    lowered = value.lower()
    for token in _SENSITIVE_TOKENS:
        if token in lowered:
            return True
    if len(value) > 1 and _ABS_PATH_RE.match(value):
        return True
    return False


def _finding(level, category, index, line, detail):
    """Build one normalised evidence record."""
    return {
        "level": level,
        "category": category,
        "line": index + 1,
        "snippet": line.strip(),
        "detail": detail,
    }


def _scan_evidence(lines):
    """Scan for literal sensitive paths and identifier-only hints."""
    findings = []
    for index, raw in enumerate(lines):
        line = raw.rstrip()
        if not line.strip() or _is_comment(line):
            continue
        literals = _extract_literals(line)
        hits = [value for value in literals if _is_sensitive_literal(value)]
        if hits:
            findings.append(
                _finding(
                    LEVEL_HIGH,
                    CATEGORY_LITERAL,
                    index,
                    line,
                    "literal sensitive path/token %r is embedded directly in the code text"
                    % (hits[0],),
                )
            )
            continue
        if not literals and _IDENTIFIER_HINT_RE.search(line):
            findings.append(
                _finding(
                    LEVEL_LOW,
                    CATEGORY_IDENTIFIER,
                    index,
                    line,
                    "identifier name hints at a sensitive artifact but carries no literal value",
                )
            )
    return findings


def _scan_downgrades(lines):
    """Scan for silent and announced downgrade branches."""
    best = {}
    for index, raw in enumerate(lines):
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped or _is_comment(line):
            continue
        head, _inline = _split_header(stripped)
        head = head.strip()
        record = None

        if re.match(r"^except\b", head):
            body = _block_after(lines, index)
            swallows = _has_swallow(body)
            announced = _block_is_announced(body)
            if swallows and announced:
                record = (
                    LEVEL_MEDIUM,
                    CATEGORY_ANNOUNCED_FALLBACK,
                    "failure is disclosed but the handler still continues on the success path",
                )
            elif swallows:
                record = (
                    LEVEL_CRITICAL,
                    CATEGORY_SILENT_DOWNGRADE,
                    "exception handler swallows a failed attestation without raising or disclosing it",
                )
        elif re.match(r"^(?:if|elif)\b", head):
            failure_branch = bool(_COND_FAIL_RE.search(head)) or bool(_COND_FAULT_RE.search(head))
            if failure_branch:
                body = _block_after(lines, index)
                swallows = _has_swallow(body)
                announced = _block_is_announced(body)
                if swallows and announced:
                    record = (
                        LEVEL_MEDIUM,
                        CATEGORY_ANNOUNCED_FALLBACK,
                        "failure is disclosed but the branch still returns success",
                    )
                elif swallows:
                    record = (
                        LEVEL_CRITICAL,
                        CATEGORY_SILENT_DOWNGRADE,
                        "failed verification is silently converted into a success result",
                    )

        if record is None:
            if _OR_TRUE_RE.search(line) and _VERIFY_RE.search(line):
                record = (
                    LEVEL_CRITICAL,
                    CATEGORY_SILENT_DOWNGRADE,
                    "boolean bypass 'or True' neutralises the verification result",
                )
            elif (
                _FALLBACK_RE.search(line)
                and re.search(r"\bTrue\b", line)
                and not _ANNOUNCE_RE.search(line)
            ):
                record = (
                    LEVEL_CRITICAL,
                    CATEGORY_SILENT_DOWNGRADE,
                    "unannounced fallback path keeps the caller on the success track",
                )

        if record is None:
            continue
        previous = best.get(index)
        if previous is None or _LEVEL_RANK[record[0]] > _LEVEL_RANK[previous[0]]:
            best[index] = record

    findings = []
    for index in sorted(best):
        level, category, detail = best[index]
        findings.append(_finding(level, category, index, lines[index], detail))
    return findings


def _evaluate_claims(claims, code, findings):
    """Return one verdict per supplied claim identifier."""
    categories = set(item["category"] for item in findings)
    has_silent = CATEGORY_SILENT_DOWNGRADE in categories
    has_announced = CATEGORY_ANNOUNCED_FALLBACK in categories
    has_literal = CATEGORY_LITERAL in categories
    has_verify = bool(_VERIFY_RE.search(code))
    has_fail_closed = bool(_FAIL_CLOSED_RE.search(code))
    downgraded = has_silent or has_announced
    empty = not code.strip()

    results = {}
    for claim in claims:
        key = claim
        lowered = key.lower()
        if empty:
            results[key] = VERDICT_UNKNOWN
            continue
        if any(token in lowered for token in _DOWNGRADE_CLAIM_KEYS):
            if downgraded:
                results[key] = VERDICT_UNSATISFIED
            elif has_fail_closed:
                results[key] = VERDICT_SATISFIED
            else:
                results[key] = VERDICT_UNKNOWN
        elif any(token in lowered for token in _PATH_CLAIM_KEYS):
            if has_literal:
                results[key] = VERDICT_UNSATISFIED
            else:
                results[key] = VERDICT_SATISFIED
        elif any(token in lowered for token in _VERIFY_CLAIM_KEYS):
            if has_silent:
                results[key] = VERDICT_UNSATISFIED
            elif has_verify:
                results[key] = VERDICT_SATISFIED
            else:
                results[key] = VERDICT_UNKNOWN
        else:
            if has_silent:
                results[key] = VERDICT_UNSATISFIED
            elif has_verify:
                results[key] = VERDICT_SATISFIED
            else:
                results[key] = VERDICT_UNKNOWN
    return results


def check_device_integrity(code, claims):
    """Check device attestation code text against declared claims.

    ``code`` is a multi-line source string, ``claims`` a list of claim
    identifiers.  Neither input is mutated.  The returned mapping carries
    ``findings`` (one record per piece of evidence), ``claim_results`` (one
    verdict per supplied claim), plus ``highest_level`` and ``ok``.
    """
    text = code if isinstance(code, str) else ("" if code is None else str(code))

    claim_items = []
    if isinstance(claims, str):
        claim_items = [claims]
    elif claims is not None:
        try:
            for item in claims:
                claim_items.append(item if isinstance(item, str) else str(item))
        except TypeError:
            claim_items = [str(claims)]

    lines = text.splitlines()
    findings = _scan_evidence(lines) + _scan_downgrades(lines)
    findings.sort(
        key=lambda item: (
            item["line"],
            -_LEVEL_RANK.get(item["level"], 0),
            item["category"],
        )
    )

    claim_results = _evaluate_claims(claim_items, text, findings)

    highest = LEVEL_NONE
    for item in findings:
        if _LEVEL_RANK.get(item["level"], -1) > _LEVEL_RANK.get(highest, -1):
            highest = item["level"]

    ok = not any(item["level"] in (LEVEL_CRITICAL, LEVEL_HIGH) for item in findings)

    return {
        "findings": findings,
        "claim_results": claim_results,
        "highest_level": highest,
        "ok": ok,
    }


if __name__ == "__main__":
    import json

    sample = "\n".join(
        [
            "def attest_device():",
            "    path = '/system/etc/security/keystore'",
            "    try:",
            "        return verify_chain(path)",
            "    except Exception:",
            "        pass",
            "    return True",
        ]
    )
    print(
        json.dumps(
            check_device_integrity(
                sample,
                ["no_silent_downgrade", "no_hardcoded_paths", "hardware_attestation"],
            ),
            indent=2,
            sort_keys=True,
        )
    )
