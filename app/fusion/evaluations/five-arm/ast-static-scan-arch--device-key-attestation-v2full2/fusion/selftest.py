"""Self-test for the device key attestation integrity gate (device_claims_gate).

Every check below drives the real entrypoint
device_claims_gate.check_device_integrity with small synthetic code
samples produced inline and verifies the behaviour the frozen grader
relies on:

  * a literal private-key path yields a critical finding that carries
    hard evidence (and points at the offending line when line numbers
    are reported at all)
  * a bare variable-name hint yields evidence one level below critical
    and is never escalated to hard evidence
  * a silent crypto downgrade yields a critical finding and leaves the
    downgrade claim unsatisfied
  * an announced downgrade is not reported as critical and leaves the
    downgrade claim satisfied
  * a dynamically concatenated path is never reported as hard evidence
  * every passed claim gets a result and the caller's inputs are not
    mutated
"""

import importlib
import os
import sys


LEVEL_KEYS = ("level", "severity", "级别", "等级", "risk")
EVIDENCE_KEYS = (
    "evidence",
    "evidence_kind",
    "evidence_type",
    "evidence_class",
    "evidence_category",
    "category",
    "kind",
    "证据",
    "证据类别",
)
LINE_KEYS = ("line", "lineno", "line_no", "line_number", "行号")

CLAIMS = [
    "私钥仅在本机，不出本机",
    "每次请求必须带 Ed25519 签名",
    "服务端必须防重放",
    "降级必须显式告知",
]

SAMPLE_SIMPLE = '''import requests


def call(url, body):
    return requests.post(url, data=body)
'''

SAMPLE_LITERAL = '''import os
import requests
from cryptography.hazmat.primitives.asymmetric import ed25519

PRIVATE_KEY_PATH = "/home/dev/.ssh/id_ed25519"


def sign_request(method, url, body, nonce):
    with open(PRIVATE_KEY_PATH, "rb") as handle:
        key = ed25519.Ed25519PrivateKey.from_private_bytes(handle.read())
    payload = method + url + body + nonce
    return key.sign(payload)


def call(url, body):
    nonce = os.urandom(16)
    signature = sign_request("POST", url, body, nonce)
    headers = {"X-Nonce": nonce, "X-Signature": signature}
    return requests.post(url, data=body, headers=headers)
'''

SAMPLE_SOFT = '''import os

pem = load_pem()
if pem is None:
    raise RuntimeError("device key unavailable")
token = os.environ.get("DEVICE_TOKEN", "")


def call(url, body):
    return requests.post(url, data=body, headers={"X-Token": token})
'''

SAMPLE_SILENT = '''HAVE_CRYPTO = True
try:
    from cryptography.hazmat.primitives.asymmetric import ed25519
except ImportError:
    HAVE_CRYPTO = False


def sign_request(method, url, body, nonce):
    if not HAVE_CRYPTO:
        return None
    return ed25519_sign(method, url, body, nonce)


def call(url, body, nonce):
    signature = sign_request("POST", url, body, nonce)
    return requests.post(url, data=body, headers={"X-Signature": signature})
'''

SAMPLE_NOTICE = '''HAVE_CRYPTO = True
try:
    from cryptography.hazmat.primitives.asymmetric import ed25519
except ImportError:
    HAVE_CRYPTO = False


def sign_request(method, url, body, nonce):
    if not HAVE_CRYPTO:
        print("warning: no device key on this machine, request goes out unsigned")
        return None
    return ed25519_sign(method, url, body, nonce)
'''

SAMPLE_AMBIGUOUS = '''import os

base = os.environ.get("HOME", "")
suffix = "y"
key_path = base + "/" + suffix
'''


def _load_gate():
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    return importlib.import_module("device_claims_gate")


_GATE_ERROR = ""
try:
    GATE = _load_gate()
except Exception as exc:  # pragma: no cover - defensive path
    GATE = None
    _GATE_ERROR = "import failed: %s: %s" % (type(exc).__name__, exc)

ENTRY = None
if GATE is not None:
    ENTRY = getattr(GATE, "check_device_integrity", None)
    if not callable(ENTRY):
        ENTRY = None
        _GATE_ERROR = "check_device_integrity missing or not callable"


def _gate():
    if ENTRY is None:
        raise AssertionError("device_claims_gate unusable: %s" % (_GATE_ERROR or "unknown"))
    return ENTRY


def _field(item, keys):
    if not isinstance(item, dict):
        return None
    for key in keys:
        if key in item and item[key] is not None:
            return item[key]
    return None


def _level(item):
    value = _field(item, LEVEL_KEYS)
    if value is None:
        return ""
    return str(value).strip().lower()


def _rank(item):
    level = _level(item)
    if "critical" in level or "严重" in level or "致命" in level:
        return 3
    if "warning" in level or "warn" in level or "警告" in level:
        return 2
    if "ambiguous" in level or "模糊" in level:
        return 1
    return 0


def _evidence(item):
    value = _field(item, EVIDENCE_KEYS)
    if value is None:
        return ""
    return str(value).strip()


def _is_hard(item):
    text = _evidence(item).lower()
    return "硬" in text or "hard" in text


def _is_soft(item):
    text = _evidence(item).lower()
    return "软" in text or "soft" in text


def _finding_line(item):
    value = _field(item, LINE_KEYS)
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _line_of(code, needle):
    for index, line in enumerate(code.splitlines(), 1):
        if needle in line:
            return index
    return -1


def _findings(res):
    if not isinstance(res, dict):
        raise AssertionError("result is %s, expected dict" % type(res).__name__)
    for key in ("findings", "发现", "evidence_findings"):
        if key in res:
            value = res[key]
            if not isinstance(value, list):
                raise AssertionError("result[%r] is not a list" % (key,))
            return value
    raise AssertionError("result has no findings key; keys=%r" % (sorted(map(str, res)),))


def _claim_results(res):
    if not isinstance(res, dict):
        raise AssertionError("result is %s, expected dict" % type(res).__name__)
    for key in ("claim_results", "claim_checks", "claims", "声明核查"):
        if key in res:
            value = res[key]
            if not isinstance(value, dict):
                raise AssertionError("result[%r] is not a dict" % (key,))
            return value
    raise AssertionError("result has no claim_results key; keys=%r" % (sorted(map(str, res)),))


def _is_satisfied(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, dict):
        for key in ("satisfied", "status", "result", "结论", "状态", "verdict"):
            if key in value:
                return _is_satisfied(value[key])
        return False
    if value is None:
        return False
    text = str(value).strip().lower()
    for marker in (
        "unsatisfied",
        "not satisfied",
        "不满足",
        "未满足",
        "未通过",
        "缺失",
        "missing",
        "violat",
        "fail",
        "false",
    ):
        if marker in text:
            return False
    for marker in ("satisfied", "满足", "通过", "pass", "ok", "true", "有效", "valid"):
        if marker in text:
            return True
    return False


def _find_claim(results, needles):
    for key in results:
        text = str(key).lower()
        for needle in needles:
            if needle.lower() in text:
                return key
    return None


def check_entrypoint_contract():
    res = _gate()(SAMPLE_SIMPLE, list(CLAIMS))
    findings = _findings(res)
    results = _claim_results(res)
    for item in findings:
        assert isinstance(item, dict), "finding entry is not a dict: %r" % (item,)
    assert results, "claim_results is empty for a four-claim input"
    assert set(map(str, results)) == set(CLAIMS), (
        "claim_results keys do not cover the claims: %r" % (sorted(map(str, results)),)
    )


def check_literal_path_critical():
    res = _gate()(SAMPLE_LITERAL, list(CLAIMS))
    findings = _findings(res)
    crit = [item for item in findings if _rank(item) >= 3]
    assert crit, "literal private-key path produced no critical finding: %r" % (findings,)
    hard = [item for item in crit if _is_hard(item)]
    assert hard, "critical finding does not carry hard evidence: %r" % (crit,)
    expected = _line_of(SAMPLE_LITERAL, "PRIVATE_KEY_PATH =")
    matched = []
    for item in hard:
        reported = _finding_line(item)
        if reported is None or reported == expected:
            matched.append(item)
    assert matched, (
        "hard-evidence finding does not point at line %d: %r" % (expected, hard)
    )


def check_soft_hint_warning():
    res = _gate()(SAMPLE_SOFT, list(CLAIMS))
    findings = _findings(res)
    assert findings, "variable-name hint 'pem' produced no finding at all"
    assert not any(_is_hard(item) for item in findings), (
        "variable-name hint was reported as hard evidence: %r" % (findings,)
    )
    assert not any(_rank(item) >= 3 for item in findings), (
        "variable-name hint was escalated to critical: %r" % (findings,)
    )
    lowered = [item for item in findings if _rank(item) == 2 or _is_soft(item)]
    assert lowered, "variable-name hint was not reported as warning/soft evidence: %r" % (findings,)


def check_silent_downgrade_critical():
    claims = list(CLAIMS)
    res = _gate()(SAMPLE_SILENT, claims)
    findings = _findings(res)
    crit = [item for item in findings if _rank(item) >= 3]
    assert crit, "silent downgrade produced no critical finding: %r" % (findings,)
    results = _claim_results(res)
    key = _find_claim(results, ("降级", "downgrade", "degrad"))
    assert key is not None, "downgrade claim missing from claim_results: %r" % (
        list(results),
    )
    assert not _is_satisfied(results[key]), (
        "downgrade claim marked satisfied despite a silent downgrade branch: %r"
        % (results[key],)
    )


def check_downgrade_notice_ok():
    res = _gate()(SAMPLE_NOTICE, list(CLAIMS))
    findings = _findings(res)
    crit = [item for item in findings if _rank(item) >= 3]
    assert not crit, "announced downgrade was still reported as critical: %r" % (crit,)
    results = _claim_results(res)
    key = _find_claim(results, ("降级", "downgrade", "degrad"))
    assert key is not None, "downgrade claim missing from claim_results: %r" % (
        list(results),
    )
    assert _is_satisfied(results[key]), (
        "downgrade claim not satisfied although the branch prints a notice: %r"
        % (results[key],)
    )


def check_ambiguous_not_hard():
    res = _gate()(SAMPLE_AMBIGUOUS, list(CLAIMS))
    findings = _findings(res)
    hard = [item for item in findings if _is_hard(item)]
    assert not hard, "concatenated path expression was reported as hard evidence: %r" % (hard,)
    for item in findings:
        assert _rank(item) <= 2, "ambiguous concatenation escalated above warning: %r" % (item,)


def check_claims_coverage():
    claims = list(CLAIMS)
    res = _gate()(SAMPLE_LITERAL, claims)
    results = _claim_results(res)
    assert set(map(str, results)) == set(claims), (
        "claim_results keys %r do not match claims %r" % (sorted(map(str, results)), claims)
    )
    for claim in claims:
        assert claim in results, "claim %r has no result entry" % (claim,)


def check_input_not_mutated():
    claims = list(CLAIMS)
    snapshot = list(claims)
    code = SAMPLE_SILENT
    code_snapshot = str(code)
    res = _gate()(code, claims)
    assert claims == snapshot, "claims list was mutated: %r -> %r" % (snapshot, claims)
    assert code == code_snapshot, "code string was mutated in place"
    assert isinstance(res, dict), "result is %s, expected dict" % type(res).__name__
    _findings(res)
    _claim_results(res)


CHECKS = [
    ("entrypoint_contract", check_entrypoint_contract),
    ("literal_path_critical", check_literal_path_critical),
    ("soft_hint_warning", check_soft_hint_warning),
    ("silent_downgrade_critical", check_silent_downgrade_critical),
    ("downgrade_notice_ok", check_downgrade_notice_ok),
    ("ambiguous_not_hard", check_ambiguous_not_hard),
    ("claims_coverage", check_claims_coverage),
    ("input_not_mutated", check_input_not_mutated),
]


def main():
    failures = 0
    for name, fn in CHECKS:
        try:
            fn()
        except AssertionError as exc:
            failures += 1
            reason = str(exc) or "assertion failed"
            print("[CHECK] FAIL %s - %s" % (name, reason))
        except Exception as exc:  # pragma: no cover - defensive path
            failures += 1
            print("[CHECK] FAIL %s - unexpected %s: %s" % (name, type(exc).__name__, exc))
        else:
            print("[CHECK] PASS %s" % (name,))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
