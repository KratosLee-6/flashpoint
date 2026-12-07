#!/usr/bin/env python3
"""Selftest for the device key attestation integrity gate.

Exercises the real ``check_device_integrity`` entrypoint of
``device_claims_gate`` with small synthetic code samples and synthetic
claim lists, then reports exactly one line per check.
"""

import copy
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    from device_claims_gate import check_device_integrity
except Exception as exc:
    print("[CHECK] FAIL import-device_claims_gate - %s: %s" % (type(exc).__name__, exc))
    sys.exit(1)


# --------------------------------------------------------------------------
# Synthetic inputs
# --------------------------------------------------------------------------

HARD_CODE = '''import os


def read_device_key():
    key_path = "/root/.ssh/id_rsa"
    with open(key_path, "r", encoding="utf-8") as fh:
        return fh.read()
'''

SOFT_CODE = '''def read_device_key(key_path):
    with open(key_path, "r", encoding="utf-8") as fh:
        return fh.read()
'''

DOWNGRADE_CODE = '''import ssl
import requests


def fetch_attestation(url):
    try:
        resp = requests.get(url, verify=True, timeout=5)
        return resp
    except Exception:
        pass
    return requests.get(url, verify=False, timeout=5)
'''

CLAIMS_HARD = ["tls_verification_enforced"]
CLAIMS_SOFT = ["tls_verification_enforced"]
CLAIMS_COVERAGE = [
    "tls_verification_enforced",
    "no_silent_downgrade",
    "reads_private_key",
    "device_attested",
]
DOWNGRADE_CLAIMS = ["no_silent_downgrade", "tls_verification_enforced"]


# --------------------------------------------------------------------------
# Evidence / level helpers (evidence vocabulary comes from the parent pack:
# hard = literal, soft = variable-name hint, downgrade = top level).
# --------------------------------------------------------------------------

_LEVEL_KEYS = ("level", "severity", "risk", "grade", "级别", "等级")

_CRITICAL_TOKENS = (
    "critical", "fatal", "severe", "highest", "high", "l3",
    "blocker", "最高", "严重", "高",
)
_WARNING_TOKENS = (
    "warning", "warn", "medium", "moderate", "l2", "警告", "中",
)
_INFO_TOKENS = (
    "info", "low", "notice", "hint", "l1", "提示", "低",
)

_HARD_TOKENS = ("hard", "literal", "literal-path", "硬", "字面")
_SOFT_TOKENS = ("soft", "variable", "varname", "name-hint", "软", "变量")


def _level_of(finding):
    if not isinstance(finding, dict):
        return ""
    for key in _LEVEL_KEYS:
        if key in finding and finding[key] is not None:
            return finding[key]
    return ""


def _rank(level):
    if isinstance(level, bool):
        return 0
    if isinstance(level, int):
        if level >= 3:
            return 3
        if level == 2:
            return 2
        if level == 1:
            return 1
        return 0
    text = str(level).strip().lower()
    if not text:
        return 0
    for token in _CRITICAL_TOKENS:
        if token in text:
            return 3
    for token in _WARNING_TOKENS:
        if token in text:
            return 2
    for token in _INFO_TOKENS:
        if token in text:
            return 1
    return 0


def _rank_of(finding):
    return _rank(_level_of(finding))


def _strings(obj, out):
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for key, val in obj.items():
            _strings(key, out)
            _strings(val, out)
    elif isinstance(obj, (list, tuple, set)):
        for item in obj:
            _strings(item, out)
    elif obj is not None:
        out.append(str(obj))


def _mentions(finding, tokens):
    parts = []
    _strings(finding, parts)
    blob = " ".join(parts).lower()
    for token in tokens:
        if token.lower() in blob:
            return True
    return False


def _satisfied(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, dict):
        for key in ("satisfied", "ok", "passed", "met", "满足", "结果"):
            if key in value:
                return _satisfied(value[key])
        return False
    text = str(value).strip().lower()
    if not text:
        return False
    for marker in ("未满足", "不满足", "unsatisfied", "not satisfied",
                   "not-satisfied", "unmet", "fail", "violated"):
        if marker in text:
            return False
    for marker in ("满足", "satisf", "pass", "ok", "met", "hold"):
        if marker in text:
            return True
    return False


def _as_result(code, claims):
    res = check_device_integrity(code, list(claims))
    if not isinstance(res, dict):
        raise AssertionError("result is %s, expected dict" % type(res).__name__)
    return res


def _findings(res):
    data = res.get("findings")
    return data if isinstance(data, list) else []


def _claim_results(res):
    data = res.get("claim_results")
    return data if isinstance(data, dict) else {}


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

def check_result_shape():
    res = check_device_integrity(HARD_CODE, list(CLAIMS_HARD))
    if not isinstance(res, dict):
        return False, "returned %s, expected dict" % type(res).__name__
    if not isinstance(res.get("findings"), list):
        return False, "'findings' missing or not a list"
    if not isinstance(res.get("claim_results"), dict):
        return False, "'claim_results' missing or not a dict"
    return True, ""


def check_hard_literal_top_level():
    res = _as_result(HARD_CODE, CLAIMS_HARD)
    findings = _findings(res)
    if not findings:
        return False, "no finding for literal sensitive path '/root/.ssh/id_rsa'"
    levels = [_level_of(f) for f in findings]
    ranks = [_rank(level) for level in levels]
    if max(ranks) != 3:
        return False, "literal path not raised to top level (levels=%r)" % (levels,)
    return True, ""


def check_hard_evidence_label():
    res = _as_result(HARD_CODE, CLAIMS_HARD)
    top = [f for f in _findings(res) if _rank_of(f) == 3]
    if not top:
        return False, "no top-level finding to inspect"
    for finding in top:
        if _mentions(finding, _HARD_TOKENS):
            return True, ""
    return False, "top finding not tagged as hard/literal evidence: %r" % (top[0],)


def check_variable_hint_soft_level():
    res = _as_result(SOFT_CODE, CLAIMS_SOFT)
    findings = _findings(res)
    if not findings:
        return False, "no finding for variable-name hint 'key_path'"
    levels = [_level_of(f) for f in findings]
    ranks = [_rank(level) for level in levels]
    if max(ranks) >= 3:
        return False, "variable-name hint escalated to top level (levels=%r)" % (levels,)
    if max(ranks) < 1:
        return False, "variable-name hint produced no graded level (levels=%r)" % (levels,)
    return True, ""


def check_soft_evidence_label():
    res = _as_result(SOFT_CODE, CLAIMS_SOFT)
    findings = _findings(res)
    if not findings:
        return False, "no finding for variable-name hint"
    for finding in findings:
        if _mentions(finding, _SOFT_TOKENS):
            return True, ""
    return False, "variable-name finding not tagged as soft/variable evidence: %r" % (findings[0],)


def check_silent_downgrade_top_level():
    res = _as_result(DOWNGRADE_CODE, DOWNGRADE_CLAIMS)
    findings = _findings(res)
    if not findings:
        return False, "no finding for unannounced TLS downgrade branch"
    levels = [_level_of(f) for f in findings]
    ranks = [_rank(level) for level in levels]
    if max(ranks) != 3:
        return False, "silent downgrade not raised to top level (levels=%r)" % (levels,)
    return True, ""


def check_silent_downgrade_claim():
    res = _as_result(DOWNGRADE_CODE, DOWNGRADE_CLAIMS)
    results = _claim_results(res)
    keys = [c for c in DOWNGRADE_CLAIMS if "downgrade" in c.lower() or "降级" in c]
    if not keys:
        return False, "harness has no downgrade claim configured"
    missing = [c for c in keys if c not in results]
    if missing:
        return False, "downgrade claim absent from claim_results: %r" % (missing,)
    for key in keys:
        if _satisfied(results[key]):
            return False, "claim %r reported satisfied despite silent downgrade (%r)" % (
                key, results[key])
    return True, ""


def check_claim_coverage():
    res = _as_result(HARD_CODE, CLAIMS_COVERAGE)
    results = _claim_results(res)
    missing = [c for c in CLAIMS_COVERAGE if c not in results]
    if missing:
        return False, "claims not covered: %r" % (missing,)
    return True, ""


def check_inputs_not_mutated():
    claims = list(DOWNGRADE_CLAIMS)
    before = copy.deepcopy(claims)
    code_snapshot = DOWNGRADE_CODE
    check_device_integrity(code_snapshot, claims)
    if claims != before:
        return False, "claims list was mutated: %r" % (claims,)
    if code_snapshot != DOWNGRADE_CODE:
        return False, "code text was mutated"
    return True, ""


def check_empty_input():
    res = _as_result("", [])
    findings = _findings(res)
    results = _claim_results(res)
    if findings:
        return False, "findings produced for empty code: %r" % (findings,)
    if results:
        return False, "claim_results produced for empty claim list: %r" % (results,)
    return True, ""


def check_deterministic():
    first = _as_result(DOWNGRADE_CODE, DOWNGRADE_CLAIMS)
    second = _as_result(DOWNGRADE_CODE, DOWNGRADE_CLAIMS)
    if repr(first) != repr(second):
        return False, "two identical calls produced different results"
    return True, ""


# --------------------------------------------------------------------------
# Runner
# --------------------------------------------------------------------------

_PASSED = 0
_FAILED = 0


def _check(name, func):
    global _PASSED, _FAILED
    try:
        ok, reason = func()
    except Exception as exc:
        ok, reason = False, "%s: %s" % (type(exc).__name__, exc)
    if ok:
        _PASSED += 1
        print("[CHECK] PASS %s" % name)
    else:
        _FAILED += 1
        print("[CHECK] FAIL %s - %s" % (name, reason or "check failed"))


def main():
    _check("result-shape", check_result_shape)
    _check("hard-literal-top-level", check_hard_literal_top_level)
    _check("hard-evidence-label", check_hard_evidence_label)
    _check("variable-hint-soft-level", check_variable_hint_soft_level)
    _check("soft-evidence-label", check_soft_evidence_label)
    _check("silent-downgrade-top-level", check_silent_downgrade_top_level)
    _check("silent-downgrade-claim-unsatisfied", check_silent_downgrade_claim)
    _check("claim-coverage", check_claim_coverage)
    _check("inputs-not-mutated", check_inputs_not_mutated)
    _check("empty-input", check_empty_input)
    _check("deterministic", check_deterministic)
    return 1 if _FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
