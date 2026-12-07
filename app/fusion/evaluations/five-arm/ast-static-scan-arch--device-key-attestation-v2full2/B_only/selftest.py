"""Selftest for the device_claims_gate package slice.

Exercises the real code paths of device_claims_gate with small synthetic
inputs and prints exactly one line per check before exiting.
"""

import copy
import importlib
import sys

MODULE_NAME = "device_claims_gate"

BENIGN_CODE = """def add(a, b):
    return a + b
"""

LITERAL_CODE = """import os

KEY_PATH = "C:/Users/kratos/.shinehub/device_key.pem"

def load():
    with open("C:/Users/kratos/.shinehub/device_key.pem") as f:
        return f.read()
"""

HINT_CODE = """import os

device_key_path = os.environ.get("DK_PATH")

def load(path):
    with open(path) as f:
        return f.read()
"""

DOWNGRADE_SILENT = """try:
    from cryptography.hazmat.primitives.asymmetric import ed25519
    HAVE_CRYPTO = True
except ImportError:
    HAVE_CRYPTO = False

def sign(payload, priv):
    if not HAVE_CRYPTO:
        return b""
    return priv.sign(payload)
"""

DISCLOSURE_TEXT = 'print("[!] WARNING: 没有设备签名保护 / no device signature protection - token only")'

DOWNGRADE_DISCLOSED = """try:
    from cryptography.hazmat.primitives.asymmetric import ed25519
    HAVE_CRYPTO = True
except ImportError:
    HAVE_CRYPTO = False
    print("[!] WARNING: 没有设备签名保护 / no device signature protection - token only")

def sign(payload, priv):
    if not HAVE_CRYPTO:
        return b""
    return priv.sign(payload)
"""


_RANK_TOKENS = (
    ("critical", 6), ("crit", 6), ("block", 6), ("severe", 6), ("fatal", 6),
    ("deny", 6), ("严重", 6), ("禁止", 6),
    ("high", 5), ("major", 5), ("error", 5), ("高", 5),
    ("medium", 4), ("med", 4), ("moderate", 4), ("warn", 4), ("中", 4),
    ("low", 3), ("minor", 3), ("低", 3),
    ("info", 2), ("note", 2), ("hint", 2), ("clean", 2), ("提示", 2),
    ("none", 1), ("ok", 1), ("pass", 1),
)

_LEVEL_KEY_HINTS = ("level", "severity", "grade", "tier", "rank", "级别", "等级")

_NEGATIVE_TOKENS = (
    "unsat", "unmet", "not_met", "not met", "not satisfied", "not_satisfied",
    "noncompliant", "non-compliant", "fail", "miss", "violat", "absent",
    "unknown", "unverified", "indeterminate", "denied", "reject", "downgrad",
    "未满足", "不满足", "不符", "未覆盖", "未核查",
)

_POSITIVE_TOKENS = (
    "satisf", "passed", "pass", "met", "holds", "hold", "verified", "covered",
    "confirm", "compliant", "true", "yes", "ok", "满足", "覆盖", "通过", "符合",
)


def _module():
    return importlib.import_module(MODULE_NAME)


def _report(name, ok, reason=""):
    if ok:
        print("[CHECK] PASS " + name)
    else:
        print("[CHECK] FAIL " + name + " - " + (reason or "assertion failed"))
    return ok


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


def _rank(level):
    """Best-effort ordinal rank for a severity label; None when unknown."""
    if isinstance(level, bool):
        return None
    if isinstance(level, (int, float)):
        return float(level)
    text = str(level).strip().lower()
    if not text:
        return None
    for token, score in _RANK_TOKENS:
        if token in text:
            return score
    return None


def _level_of(finding):
    """Pull the severity label out of a finding entry."""
    if isinstance(finding, dict):
        for key in finding:
            name = str(key).lower()
            for hint in _LEVEL_KEY_HINTS:
                if hint in name:
                    return finding[key]
        for value in finding.values():
            if isinstance(value, str) and _rank(value) is not None:
                return value
        return None
    if isinstance(finding, (tuple, list)):
        return finding[0] if finding else None
    for hint in ("level", "severity", "grade", "tier"):
        value = getattr(finding, hint, None)
        if value is not None:
            return value
    return finding


def _field_count(finding):
    if isinstance(finding, dict):
        return len(finding)
    if isinstance(finding, (tuple, list)):
        return len(finding)
    if isinstance(finding, str):
        return 2 if len(finding.strip()) > 2 else 1
    try:
        return len(vars(finding))
    except TypeError:
        return 0


def _ranks_of(findings):
    ranks = []
    for finding in findings:
        rank = _rank(_level_of(finding))
        if rank is not None:
            ranks.append(rank)
    return ranks


def _verdict_negative(verdict):
    """True when the verdict reads as unsatisfied, False when satisfied, else None."""
    if isinstance(verdict, dict):
        for key, value in verdict.items():
            name = str(key).lower()
            if isinstance(value, bool):
                for token in ("satisf", "ok", "met", "holds", "pass", "verified", "compliant"):
                    if token in name:
                        return not value
        for key, value in verdict.items():
            name = str(key).lower()
            for token in ("status", "verdict", "result", "state", "outcome", "conclusion", "结论", "状态"):
                if token in name:
                    resolved = _verdict_negative(value)
                    if resolved is not None:
                        return resolved
        bools = [value for value in verdict.values() if isinstance(value, bool)]
        if bools:
            return not all(bools)
        return None
    text = str(verdict).strip().lower()
    if not text:
        return None
    for token in _NEGATIVE_TOKENS:
        if token in text:
            return True
    for token in _POSITIVE_TOKENS:
        if token in text:
            return False
    return None


def check_module_surface():
    mod = _module()
    fn = getattr(mod, "check_device_integrity", None)
    _require(callable(fn), "check_device_integrity is missing or not callable")
    for name, base in (("Level", str), ("Category", str), ("Verdict", dict)):
        cls = getattr(mod, name, None)
        _require(isinstance(cls, type), name + " is missing or not a class")
        _require(issubclass(cls, base), name + " does not subclass " + base.__name__)
    out = fn("x = 1\n", [])
    _require(isinstance(out, dict), "check_device_integrity did not return a dict")
    _require("findings" in out, "result is missing findings")
    _require("claim_results" in out, "result is missing claim_results")


def check_empty_input():
    out = _module().check_device_integrity("", [])
    findings = out.get("findings")
    _require(isinstance(findings, list), "findings is not a list")
    _require(list(findings) == [], "empty code produced findings: %r" % (findings,))
    results = out.get("claim_results")
    _require(isinstance(results, dict), "claim_results is not a dict")
    _require(dict(results) == {}, "empty claim list produced claim results: %r" % (results,))


def check_return_structure():
    claims = ["device_key_required", "no_silent_downgrade"]
    out = _module().check_device_integrity(LITERAL_CODE, claims)
    _require(isinstance(out, dict), "result is not a dict")
    findings = out.get("findings")
    _require(isinstance(findings, list), "findings is not a list")
    _require(len(findings) >= 1, "literal key path code produced no findings")
    _require(isinstance(out.get("claim_results"), dict), "claim_results is not a dict")


def check_no_mutation():
    claims = ["no_silent_downgrade", "device_key_required", "replay_protection"]
    before = copy.deepcopy(claims)
    code_before = LITERAL_CODE
    out = _module().check_device_integrity(LITERAL_CODE, claims)
    _require(LITERAL_CODE == code_before, "code input string changed during the call")
    _require(claims == before, "claims list was mutated: %r" % (claims,))
    _require(out.get("claim_results") is not claims, "claim_results aliases the input list")


def check_benign_code():
    findings = _module().check_device_integrity(BENIGN_CODE, []).get("findings")
    _require(isinstance(findings, list), "findings is not a list")
    if not findings:
        return
    ranks = _ranks_of(findings)
    _require(len(ranks) == len(findings) and all(rank <= 2 for rank in ranks),
             "benign arithmetic code produced non-trivial findings: %r" % (findings,))


def check_literal_findings():
    findings = _module().check_device_integrity(LITERAL_CODE, []).get("findings")
    _require(isinstance(findings, list) and findings, "no findings for literal key path code")
    for finding in findings:
        _require(_field_count(finding) >= 2,
                 "finding lacks level/description fields: %r" % (finding,))


def check_hint_lower_severity():
    mod = _module()
    literal_findings = mod.check_device_integrity(LITERAL_CODE, []).get("findings") or []
    hint_findings = mod.check_device_integrity(HINT_CODE, []).get("findings") or []
    _require(bool(hint_findings), "variable-name hint code produced no findings")
    literal_ranks = _ranks_of(literal_findings)
    hint_ranks = _ranks_of(hint_findings)
    if literal_ranks and hint_ranks:
        _require(max(hint_ranks) < max(literal_ranks),
                 "hint severity %s is not below literal-path severity %s"
                 % (max(hint_ranks), max(literal_ranks)))
    else:
        literal_levels = set(str(_level_of(f)) for f in literal_findings)
        hint_levels = set(str(_level_of(f)) for f in hint_findings)
        _require(hint_levels != literal_levels,
                 "hint findings use the same levels as literal-path findings: %r" % (hint_levels,))


def check_downgrade_severity():
    mod = _module()
    dg_findings = mod.check_device_integrity(DOWNGRADE_SILENT, []).get("findings") or []
    _require(bool(dg_findings), "silent downgrade code produced no findings")
    literal_findings = mod.check_device_integrity(LITERAL_CODE, []).get("findings") or []
    dg_ranks = _ranks_of(dg_findings)
    literal_ranks = _ranks_of(literal_findings)
    if dg_ranks and literal_ranks:
        _require(max(dg_ranks) >= max(literal_ranks),
                 "silent downgrade severity %s is below literal-path severity %s"
                 % (max(dg_ranks), max(literal_ranks)))
    else:
        hint_findings = mod.check_device_integrity(HINT_CODE, []).get("findings") or []
        dg_levels = set(str(_level_of(f)) for f in dg_findings)
        hint_levels = set(str(_level_of(f)) for f in hint_findings)
        _require(dg_levels != hint_levels or len(dg_findings) > len(hint_findings),
                 "silent downgrade findings look identical to variable-hint findings: %r"
                 % (dg_levels,))


def check_downgrade_claim():
    mod = _module()
    claim = "no_silent_downgrade"
    silent = mod.check_device_integrity(DOWNGRADE_SILENT, [claim])
    disclosed = mod.check_device_integrity(DOWNGRADE_DISCLOSED, [claim])
    results = silent.get("claim_results") or {}
    _require(claim in results, "claim %r missing from claim_results" % (claim,))
    verdict = results[claim]
    negative = _verdict_negative(verdict)
    _require(negative is not False,
             "silent downgrade claim reported as satisfied: %r" % (verdict,))
    if negative is None:
        other = (disclosed.get("claim_results") or {}).get(claim)
        _require(str(verdict) != str(other),
                 "silent downgrade verdict indistinguishable from disclosed case: %r" % (verdict,))


def check_disclosure_detector():
    mod = _module()
    fn = getattr(mod, "_has_disclosure_text", None)
    _require(callable(fn), "_has_disclosure_text is missing or not callable")
    _require(bool(fn(DISCLOSURE_TEXT)), "explicit warning text was not detected as a disclosure")
    _require(not bool(fn("total = a + b * 2")), "plain arithmetic code was reported as a disclosure")


def check_claims_coverage():
    claims = ["device_key_required", "no_silent_downgrade", "honest_degradation", "replay_protection"]
    out = _module().check_device_integrity(DOWNGRADE_SILENT, claims)
    results = out.get("claim_results")
    _require(isinstance(results, dict), "claim_results is not a dict")
    missing = [claim for claim in claims if claim not in results]
    _require(not missing, "claims missing from claim_results: %r" % (missing,))
    for claim in claims:
        _require(results[claim] is not None, "claim %r has no verdict" % (claim,))


def check_build_claim_results_api():
    mod = _module()
    fn = getattr(mod, "_build_claim_results", None)
    _require(callable(fn), "_build_claim_results is missing or not callable")
    claims = ["device_key_required", "no_silent_downgrade"]
    results = fn(DOWNGRADE_SILENT, claims, [])
    _require(isinstance(results, dict), "_build_claim_results did not return a dict")
    missing = [claim for claim in claims if claim not in results]
    _require(not missing, "claims missing from _build_claim_results output: %r" % (missing,))


def check_detect_findings_api():
    mod = _module()
    fn = getattr(mod, "_detect_findings", None)
    _require(callable(fn), "_detect_findings is missing or not callable")
    findings = fn(LITERAL_CODE)
    _require(isinstance(findings, list), "_detect_findings did not return a list")
    _require(bool(findings), "_detect_findings found nothing in literal key path code")
    _require(isinstance(fn(BENIGN_CODE), list), "_detect_findings did not return a list for benign code")


def check_norm_claim_api():
    mod = _module()
    fn = getattr(mod, "_norm_claim", None)
    _require(callable(fn), "_norm_claim is missing or not callable")
    value = fn("  No_Silent-Downgrade  ")
    _require(isinstance(value, str), "_norm_claim did not return a string")
    _require(value.strip() != "", "_norm_claim returned an empty string")
    _require(fn("abc") == fn("abc"), "_norm_claim is not deterministic")


CHECKS = (
    ("module-surface", check_module_surface),
    ("empty-input", check_empty_input),
    ("return-structure", check_return_structure),
    ("no-mutation", check_no_mutation),
    ("benign-code", check_benign_code),
    ("literal-path-findings", check_literal_findings),
    ("hint-lower-severity", check_hint_lower_severity),
    ("silent-downgrade-severity", check_downgrade_severity),
    ("silent-downgrade-claim", check_downgrade_claim),
    ("disclosure-detector", check_disclosure_detector),
    ("claims-coverage", check_claims_coverage),
    ("build-claim-results", check_build_claim_results_api),
    ("detect-findings", check_detect_findings_api),
    ("norm-claim", check_norm_claim_api),
)


def main():
    try:
        importlib.import_module(MODULE_NAME)
    except Exception as exc:
        print("[CHECK] FAIL module-import - %s: %s" % (type(exc).__name__, exc))
        return 1

    all_ok = True
    for name, fn in CHECKS:
        try:
            fn()
        except AssertionError as exc:
            all_ok = _report(name, False, str(exc)) and all_ok
        except Exception as exc:
            all_ok = _report(name, False, "%s: %s" % (type(exc).__name__, exc)) and all_ok
        else:
            all_ok = _report(name, True) and all_ok
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
