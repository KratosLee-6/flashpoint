"""selftest.py - scanner_handshake 自测：只用标准库与同包模块。"""

import copy
import json
import sys

try:
    from scanner_handshake import (
        _as_items,
        _finding,
        _handshake_verdict,
        _scan_exec_field,
        _scan_net_field,
        _scan_path_field,
        _scan_permissions,
        _seen_nonces,
        _signature_verdict,
        run_scanner,
    )
except Exception as exc:
    print("[CHECK] FAIL import scanner_handshake - %s" % (exc,))
    sys.exit(1)

GOOD_NONCE = "nonce-7f3a"
SEP = chr(92)

SIG_CANDIDATES = [
    {
        "signature": {
            "valid": True,
            "verified": True,
            "ok": True,
            "status": "valid",
            "state": "valid",
        },
        "signature_valid": True,
        "verified": True,
        "verified_signature": True,
        "sig_ok": True,
        "device_key": {"valid": True, "verified": True},
        "attestation": {"valid": True, "verified": True},
    },
    {"signature": {"valid": True, "verified": True}},
    {"signature": {"verified": True}, "signature_valid": True, "verified": True},
    {"signature": "valid", "signature_valid": True},
    {"signature": True, "signature_valid": True},
    {"signature": {"ok": True}, "signature_ok": True},
]

_GOOD = {}


def clean_manifest():
    return {
        "pack_id": "demo-pack",
        "name": "Demo Pack",
        "version": "1.0.0",
        "permissions": {
            "fs:read": ["$HOME/.config/demo/**"],
            "fs:write": ["$INSTALL_DIR/data/**"],
            "net:out": ["api.demo.com"],
            "exec": ["python", "ffmpeg"],
            "env:read": ["DEMO_KEY"],
            "env:write": [],
            "cred:read": [],
            "cred:write": [],
            "paths": ["$INSTALL_DIR/bin"],
            "signals": ["install", "verify"],
            "capabilities": [],
            "ui:show": [],
        },
        "capabilities": ["vision"],
    }


def manifest_with(overrides):
    man = clean_manifest()
    man["permissions"].update(overrides)
    return man


def _allowed(res):
    if not isinstance(res, dict):
        return False
    text = str(res.get("decision", "")).strip().lower()
    if not text:
        return False
    for neg in ("not ", "deny", "reject", "fail", "block", "禁止", "拒绝", "失败"):
        if neg in text:
            return False
    for token in ("allow", "permit", "accept", "pass", "ok", "允许", "通过"):
        if token in text:
            return True
    return False


def _findings_of(res):
    if isinstance(res, dict):
        return res.get("findings") or []
    return list(res or [])


def _blob(res):
    findings = _findings_of(res)
    return json.dumps(findings, ensure_ascii=False, sort_keys=True, default=str).lower()


def _mentions(res, needle):
    return needle.lower() in _blob(res)


def _good_handshake():
    if "hs" in _GOOD:
        return copy.deepcopy(_GOOD["hs"])
    problems = []
    for shape in SIG_CANDIDATES:
        hs = copy.deepcopy(shape)
        hs["nonce"] = GOOD_NONCE
        hs["seen_nonces"] = []
        try:
            res = run_scanner(clean_manifest(), hs)
        except Exception as exc:
            problems.append("%r -> raised %s" % (sorted(shape), exc))
            continue
        if isinstance(res, dict) and _allowed(res) and not _findings_of(res):
            _GOOD["hs"] = hs
            return copy.deepcopy(hs)
        decision = res.get("decision") if isinstance(res, dict) else res
        findings = _findings_of(res)
        problems.append("%r -> decision=%r findings=%r" % (sorted(shape), decision, findings))
    raise AssertionError("no signature material accepted as valid: " + " | ".join(problems))


def _negate(obj):
    if isinstance(obj, bool):
        return not obj
    if isinstance(obj, dict):
        return dict((k, _negate(v)) for k, v in obj.items())
    if isinstance(obj, list):
        return [_negate(v) for v in obj]
    if isinstance(obj, str):
        if obj.strip().lower() in ("valid", "ok", "true", "verified", "pass", "good", "yes"):
            return "invalid"
        return obj
    return obj


def _bad_handshake():
    hs = _negate(_good_handshake())
    hs["nonce"] = GOOD_NONCE
    hs["seen_nonces"] = []
    return hs


CHECKS = []


def check(name):
    def register(fn):
        CHECKS.append((name, fn))
        return fn

    return register


@check("result contract")
def _():
    res = run_scanner(clean_manifest(), _good_handshake())
    assert isinstance(res, dict), "result is not a dict: %r" % (res,)
    for key in ("handshake", "findings", "decision"):
        assert key in res, "missing key %r in %r" % (key, sorted(res))
    assert isinstance(res["handshake"], str) and res["handshake"], "handshake is not a non-empty str"
    assert isinstance(res["findings"], list), "findings is not a list"
    assert isinstance(res["decision"], str) and res["decision"], "decision is not a non-empty str"


@check("clean manifest allowed")
def _():
    res = run_scanner(clean_manifest(), _good_handshake())
    assert _allowed(res), "clean manifest was not allowed: decision=%r" % (res.get("decision"),)
    assert _findings_of(res) == [], "clean manifest produced findings: %r" % (_findings_of(res),)


@check("bad signature rejected")
def _():
    good = run_scanner(clean_manifest(), _good_handshake())
    res = run_scanner(clean_manifest(), _bad_handshake())
    assert not _allowed(res), "bad signature material was allowed: decision=%r" % (res.get("decision"),)
    assert _findings_of(res) == [], "findings produced on failed handshake: %r" % (_findings_of(res),)
    assert res.get("handshake") != good.get("handshake"), "handshake verdict identical for good and bad signature"


@check("failed handshake skips scan")
def _():
    dirty = manifest_with({"exec": ["./evil.sh"], "fs:read": ["/etc/passwd"]})
    res = run_scanner(dirty, _bad_handshake())
    assert not _allowed(res), "dirty manifest with bad signature was allowed"
    assert _findings_of(res) == [], "manifest scanned despite failed handshake: %r" % (_findings_of(res),)
    ok = run_scanner(dirty, _good_handshake())
    assert _findings_of(ok), "dirty manifest produced no findings once the handshake passed"


@check("replayed nonce rejected")
def _():
    hs = _good_handshake()
    hs["seen_nonces"] = [hs["nonce"]]
    res = run_scanner(clean_manifest(), hs)
    assert not _allowed(res), "replayed nonce was accepted: decision=%r" % (res.get("decision"),)
    assert _findings_of(res) == [], "findings produced on replayed nonce"


@check("fresh nonce accepted")
def _():
    hs = _good_handshake()
    hs["seen_nonces"] = ["other-nonce-1", "other-nonce-2"]
    res = run_scanner(clean_manifest(), hs)
    assert _allowed(res), "fresh nonce was rejected: decision=%r" % (res.get("decision"),)


@check("absolute path flagged")
def _():
    man = manifest_with({"fs:read": ["/etc/passwd"]})
    res = run_scanner(man, _good_handshake())
    assert _findings_of(res), "absolute path in fs:read produced no findings"
    assert _mentions(res, "/etc/passwd") or _mentions(res, "fs:read"), "finding does not name the offending field or value"


@check("dot-dot glob flagged")
def _():
    man = manifest_with({"fs:read": [".."]})
    res = run_scanner(man, _good_handshake())
    assert _findings_of(res), "glob '..' produced no findings"


@check("misplaced double star flagged")
def _():
    man = manifest_with({"fs:write": ["$INSTALL_DIR/**/secret"]})
    res = run_scanner(man, _good_handshake())
    assert _findings_of(res), "misplaced '**' produced no findings"


@check("exec separator flagged")
def _():
    man = manifest_with({"exec": ["tools/run.sh"]})
    res = run_scanner(man, _good_handshake())
    assert _findings_of(res), "exec 'tools/run.sh' produced no findings"
    assert _mentions(res, "tools/run.sh") or _mentions(res, "exec"), "finding does not name the offending exec entry"


@check("exec relative prefix flagged")
def _():
    man = manifest_with({"exec": ["./run.sh"]})
    res = run_scanner(man, _good_handshake())
    assert _findings_of(res), "exec './run.sh' produced no findings"


@check("exec backslash path flagged")
def _():
    man = manifest_with({"exec": ["C:" + SEP + "tools" + SEP + "run.exe"]})
    res = run_scanner(man, _good_handshake())
    assert _findings_of(res), "exec with a backslash separator produced no findings"


@check("exec unknown program flagged")
def _():
    man = manifest_with({"exec": ["definitely-not-a-real-binary"]})
    res = run_scanner(man, _good_handshake())
    assert _findings_of(res), "unregistered exec name produced no findings"


@check("net wildcard flagged")
def _():
    man = manifest_with({"net:out": ["*"]})
    res = run_scanner(man, _good_handshake())
    assert _findings_of(res), "net:out ['*'] produced no findings"


@check("credential declaration flagged")
def _():
    man = manifest_with({"cred:read": ["$HOME/.ssh/id_rsa"]})
    res = run_scanner(man, _good_handshake())
    assert _findings_of(res), "non-empty cred:read produced no findings"
    assert _mentions(res, "cred:read"), "finding does not mention cred:read"


@check("unknown permission key flagged")
def _():
    man = clean_manifest()
    man["permissions"]["fs:execute"] = ["/bin/sh"]
    res = run_scanner(man, _good_handshake())
    assert _findings_of(res), "unknown permission key produced no findings"
    assert _mentions(res, "fs:execute"), "finding does not mention the unknown key"


@check("_finding shape")
def _():
    f = _finding("fs:read", "/etc/passwd", "absolute path is forbidden")
    assert isinstance(f, dict), "finding is not a dict: %r" % (f,)
    assert f.get("field") == "fs:read", "field mismatch: %r" % (f,)
    assert f.get("value") == "/etc/passwd", "value mismatch: %r" % (f,)
    assert f.get("severity") == "critical", "default severity is not critical: %r" % (f,)
    assert str(f.get("reason") or ""), "reason is empty: %r" % (f,)
    g = _finding("cred:read", "$HOME/.ssh/id_rsa", "sensitive", rule="cred-default-empty", severity="warn")
    assert g.get("severity") == "warn", "explicit severity ignored: %r" % (g,)


@check("_as_items normalises")
def _():
    assert list(_as_items("python")) == ["python"], "_as_items(str) failed"
    assert list(_as_items(["a", "b"])) == ["a", "b"], "_as_items(list) failed"
    assert list(_as_items(None)) == [], "_as_items(None) is not empty"


@check("_scan_permissions clean is empty")
def _():
    findings = list(_scan_permissions(clean_manifest()["permissions"]))
    assert findings == [], "clean permissions produced findings: %r" % (findings,)


@check("_scan_path_field flags absolute")
def _():
    assert list(_scan_path_field("fs:read", "/etc/passwd")), "_scan_path_field accepted an absolute path"


@check("_scan_exec_field flags separator")
def _():
    assert list(_scan_exec_field("exec", "a/b")), "_scan_exec_field accepted 'a/b'"
    assert not list(_scan_exec_field("exec", "python")), "_scan_exec_field rejected the known program 'python'"


@check("_scan_net_field flags wildcard")
def _():
    assert list(_scan_net_field("net:out", "*")), "_scan_net_field accepted '*'"
    assert not list(_scan_net_field("net:out", "api.demo.com")), "_scan_net_field rejected a plain host"


@check("_seen_nonces reads history")
def _():
    got = set(str(x) for x in _seen_nonces({"seen_nonces": ["n1", "n2"]}))
    assert "n1" in got and "n2" in got, "seen nonces were not returned: %r" % (got,)
    assert "n3" not in got, "nonce invented from nowhere: %r" % (got,)


@check("_signature_verdict distinguishes")
def _():
    good = _signature_verdict(_good_handshake())
    bad = _signature_verdict(_bad_handshake())
    assert repr(good) != repr(bad), "signature verdict identical for good and bad material: %r" % (good,)


@check("_handshake_verdict distinguishes")
def _():
    good = _handshake_verdict(_good_handshake())
    bad = _handshake_verdict(_bad_handshake())
    assert repr(good) != repr(bad), "handshake verdict identical for good and bad material: %r" % (good,)


@check("inputs are not mutated")
def _():
    man = manifest_with({"exec": ["./evil.sh"], "fs:read": ["/etc/passwd", ".."]})
    hs = _good_handshake()
    man_before = copy.deepcopy(man)
    hs_before = copy.deepcopy(hs)
    run_scanner(man, hs)
    assert man == man_before, "manifest was mutated by run_scanner"
    assert hs == hs_before, "handshake was mutated by run_scanner"
    seen = _good_handshake()
    seen["seen_nonces"] = ["dup-nonce", GOOD_NONCE]
    seen_before = copy.deepcopy(seen)
    run_scanner(clean_manifest(), seen)
    assert seen == seen_before, "handshake with seen_nonces was mutated by run_scanner"


def main():
    failures = 0
    for name, fn in CHECKS:
        try:
            fn()
        except Exception as exc:
            reason = " ".join(str(exc).split()) or exc.__class__.__name__
            print("[CHECK] FAIL %s - %s" % (name, reason))
            failures += 1
        else:
            print("[CHECK] PASS %s" % (name,))
    if failures:
        print("[SUMMARY] %d of %d checks failed" % (failures, len(CHECKS)))
        return 1
    print("[SUMMARY] all %d checks passed" % (len(CHECKS),))
    return 0


if __name__ == "__main__":
    sys.exit(main())
