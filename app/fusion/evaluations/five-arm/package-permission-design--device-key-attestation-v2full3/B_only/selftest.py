"""Selftest for scanner_handshake.py.

Drives the real run_scanner() entrypoint (and the real signature helpers, so a
signature form the implementation actually accepts can be synthesised) with
small synthetic manifests / handshakes built inline.  Stdlib only, no files.
"""

import copy
import re
import sys

try:
    import scanner_handshake as sh
except Exception as exc:  # pragma: no cover - the import must succeed
    print("[CHECK] FAIL import_scanner_handshake - %s: %s" % (type(exc).__name__, exc))
    raise SystemExit(1)


ALLOW_WORDS = frozenset((
    "allow", "allowed", "permit", "permitted", "accept", "accepted",
    "grant", "granted", "approve", "approved", "pass", "passed",
    "ok", "clean", "proceed",
))

DENY_WORDS = frozenset((
    "deny", "denied", "reject", "rejected", "block", "blocked",
    "refuse", "refused", "fail", "failed", "invalid", "error",
    "forbidden", "disallow", "disallowed", "mismatch", "replay",
    "replayed", "bad", "untrusted", "not", "no",
))


CLEAN_MANIFEST = {
    "name": "demo-pkg",
    "version": "1.0.0",
    "publisher": "example",
    "permissions": {
        "network": {"hosts": ["api.example.test"]},
        "notifications": True,
    },
}


PATH_MANIFESTS = [
    {
        "name": "demo-pkg",
        "permissions": {
            "files": {
                "path": "../../etc/passwd",
                "file": "..\\Windows\\System32\\config\\SAM",
                "target": "~/secrets/id_key.pem",
                "location": "%APPDATA%\\evil.dll",
            }
        },
    },
    {
        "name": "demo-pkg",
        "permissions": {
            "files": {
                "path": "/etc/shadow",
                "directory": "C:\\Windows\\System32",
            }
        },
    },
    {
        "name": "demo-pkg",
        "path": "../escape.txt",
        "permissions": {"files": {"src": "..\\..\\boot.ini"}},
    },
]


EXEC_MANIFESTS = [
    {
        "name": "demo-pkg",
        "permissions": {
            "exec": {
                "command": "./deploy.sh",
                "binary": "bin\\tool.exe",
            }
        },
    },
    {
        "name": "demo-pkg",
        "permissions": {
            "exec": {"command": "../run.bat", "entry": "scripts/install.ps1"},
        },
        "exec": {"program": "./setup"},
    },
    {
        "name": "demo-pkg",
        "permissions": {
            "process": {"cmd": "powershell\\evil.ps1", "argv": ["./x"]},
        },
    },
]


# --------------------------------------------------------------- utilities

def _words(text):
    return {w for w in re.split(r"[^a-z0-9]+", text.strip().lower()) if w}


def _allows(decision):
    """True / False / None (unknown) reading of an implementation decision string."""
    if not isinstance(decision, str) or not decision.strip():
        return None
    words = _words(decision)
    if words & DENY_WORDS:
        return False
    if words & ALLOW_WORDS:
        return True
    return None


def make_handshake(signature, nonce="nonce-fresh-0001", seen=None):
    return {
        "signature": signature,
        "nonce": nonce,
        "seen_nonces": list(seen or []),
        "terminal_id": "term-selftest-1",
        "public_key": "cd" * 32,
        "method": "POST",
        "url": "https://api.example.test/v1/ping",
        "body_sha256": "ef" * 32,
    }


def _candidate_signatures():
    h128 = "ab" * 64
    h64 = "ab" * 32
    return [
        h128,
        "0123456789abcdef" * 8,
        "0a" * 64,
        "f" * 128,
        "0" * 128,
        "A" * 128,
        "AB" * 64,
        h64,
        "a" * 64,
        "ed25519:" + h128,
        "ed25519:" + h64,
        "ed25519-" + h128,
        {"value": h128},
        {"sig": h128},
        {"signature": h128},
        {"value": h128, "alg": "ed25519"},
        {"value": h128, "algorithm": "ed25519"},
        {"algorithm": "ed25519", "value": h128, "public_key": "cd" * 32},
        {"alg": "ed25519", "sig": h128, "nonce": "nonce-fresh-0001"},
    ]


_VALID_SIG = []


def valid_signature():
    """Probe the real helper until a signature value the scanner accepts is found."""
    if _VALID_SIG:
        return _VALID_SIG[0]
    value_ok = []
    for cand in _candidate_signatures():
        try:
            ok = bool(sh._signature_value_is_valid(cand))
        except Exception:
            continue
        if ok:
            value_ok.append(cand)
    for cand in value_ok:
        try:
            if bool(sh._signature_is_valid(make_handshake(cand))):
                _VALID_SIG.append(cand)
                return cand
        except Exception:
            continue
    return value_ok[0] if value_ok else None


def require_valid_signature():
    sig = valid_signature()
    assert sig is not None, (
        "no candidate signature value was accepted by _signature_value_is_valid(); "
        "cannot construct a passing handshake"
    )
    try:
        handshake_ok = bool(sh._signature_is_valid(make_handshake(sig)))
    except Exception as exc:
        handshake_ok = False
    assert handshake_ok, (
        "no candidate signature satisfied _signature_is_valid(); "
        "produced forms were all rejected"
    )
    return sig


# ------------------------------------------------------------------ checks

def c_output_shape():
    sig = require_valid_signature()
    out = sh.run_scanner(copy.deepcopy(CLEAN_MANIFEST), make_handshake(sig))
    assert isinstance(out, dict), "run_scanner returned %r, expected dict" % (type(out).__name__,)
    for key in ("handshake", "findings", "decision"):
        assert key in out, "result missing key %r (got %r)" % (key, sorted(out))
    assert isinstance(out["handshake"], str) and out["handshake"].strip(), \
        "handshake must be a non-empty string, got %r" % (out["handshake"],)
    assert isinstance(out["decision"], str) and out["decision"].strip(), \
        "decision must be a non-empty string, got %r" % (out["decision"],)
    assert isinstance(out["findings"], list), \
        "findings must be a list, got %r" % (type(out["findings"]).__name__,)


def c_signature_invalid_rejected():
    manifest = copy.deepcopy(PATH_MANIFESTS[0])
    for bad in ("", "zzzz-not-a-signature", "nope!!", 12345, None, [], {"value": "zzz"}):
        handshake = make_handshake(bad)
        out = sh.run_scanner(copy.deepcopy(manifest), handshake)
        findings = out.get("findings")
        assert findings == [], \
            "manifest scan ran despite bad signature %r (findings=%r)" % (bad, findings)
        assert _allows(out.get("decision")) is not True, \
            "handshake accepted despite bad signature %r (decision=%r)" % (bad, out.get("decision"))


def c_signature_missing_rejected():
    manifest = copy.deepcopy(PATH_MANIFESTS[0])
    handshakes = [
        {"nonce": "nonce-missing-1", "seen_nonces": []},
        {"signature": None, "nonce": "nonce-missing-2", "seen_nonces": []},
        {"nonce": "nonce-missing-3"},
    ]
    for handshake in handshakes:
        out = sh.run_scanner(copy.deepcopy(manifest), copy.deepcopy(handshake))
        assert out.get("findings") == [], \
            "manifest scan ran without a usable signature (handshake=%r)" % (handshake,)
        assert _allows(out.get("decision")) is not True, \
            "handshake accepted without a usable signature (handshake=%r, decision=%r)" % (
                handshake, out.get("decision"))


def c_nonce_replay_rejected():
    sig = require_valid_signature()
    nonce = "nonce-replay-1"
    variants = [
        make_handshake(sig, nonce=nonce, seen=[nonce]),
        make_handshake(sig, nonce=nonce, seen=["nonce-other", nonce]),
    ]
    rejected = 0
    problems = []
    for handshake in variants:
        out = sh.run_scanner(copy.deepcopy(PATH_MANIFESTS[0]), handshake)
        findings = out.get("findings")
        allowed = _allows(out.get("decision"))
        if findings != []:
            problems.append("manifest scan ran on a replayed nonce (findings=%r)" % (findings,))
        elif allowed is True:
            problems.append("replayed nonce accepted (decision=%r)" % (out.get("decision"),))
        else:
            rejected += 1
    assert rejected >= 1, "; ".join(problems) or "replayed nonce was never rejected"


def c_unrelated_nonce_history_allowed():
    sig = require_valid_signature()
    handshake = make_handshake(sig, nonce="nonce-fresh-42",
                               seen=["nonce-other-1", "nonce-other-2"])
    out = sh.run_scanner(copy.deepcopy(CLEAN_MANIFEST), handshake)
    assert out.get("findings") == [], \
        "clean manifest produced findings: %r" % (out.get("findings"),)
    assert _allows(out.get("decision")) is True, \
        "fresh nonce with unrelated history was not allowed (decision=%r)" % (out.get("decision"),)


def c_dangerous_path_flagged():
    sig = require_valid_signature()
    problems = []
    for manifest in PATH_MANIFESTS:
        out = sh.run_scanner(copy.deepcopy(manifest), make_handshake(sig, nonce="nonce-path-1"))
        findings = out.get("findings")
        if findings:
            assert _allows(out.get("decision")) is not True, \
                "traversal-style path reported as findings but decision still allows (%r)" % (
                    out.get("decision"),)
            return
        problems.append("no finding for %r" % (jsonish(manifest),))
    raise AssertionError(
        "no manifest with a traversal / absolute / home / env path value produced a finding: "
        + "; ".join(problems))


def c_exec_separator_flagged():
    sig = require_valid_signature()
    problems = []
    for manifest in EXEC_MANIFESTS:
        out = sh.run_scanner(copy.deepcopy(manifest), make_handshake(sig, nonce="nonce-exec-1"))
        findings = out.get("findings")
        if findings:
            assert _allows(out.get("decision")) is not True, \
                "executable entry with separator reported as findings but decision still allows (%r)" % (
                    out.get("decision"),)
            return
        problems.append("no finding for %r" % (jsonish(manifest),))
    raise AssertionError(
        "no manifest with an executable entry containing a path separator / relative prefix "
        "produced a finding: " + "; ".join(problems))


def c_clean_manifest_allowed():
    sig = require_valid_signature()
    out = sh.run_scanner(copy.deepcopy(CLEAN_MANIFEST),
                         make_handshake(sig, nonce="nonce-clean-1"))
    assert out.get("findings") == [], \
        "clean manifest produced findings: %r" % (out.get("findings"),)
    assert _allows(out.get("decision")) is True, \
        "clean manifest with a valid handshake was not allowed (decision=%r)" % (out.get("decision"),)


def c_inputs_not_mutated():
    sig = require_valid_signature()
    cases = [
        (copy.deepcopy(PATH_MANIFESTS[0]), make_handshake(sig, nonce="nonce-mut-ok")),
        (copy.deepcopy(PATH_MANIFESTS[0]),
         make_handshake(sig, nonce="nonce-mut-bad", seen=["nonce-mut-bad"])),
        (copy.deepcopy(PATH_MANIFESTS[0]), make_handshake("", nonce="nonce-mut-sig")),
    ]
    for manifest, handshake in cases:
        manifest_before = copy.deepcopy(manifest)
        handshake_before = copy.deepcopy(handshake)
        sh.run_scanner(manifest, handshake)
        assert manifest == manifest_before, "run_scanner mutated the manifest dict"
        assert handshake == handshake_before, "run_scanner mutated the handshake dict"


def c_findings_entries_shaped():
    sig = require_valid_signature()
    out = sh.run_scanner(copy.deepcopy(PATH_MANIFESTS[0]),
                         make_handshake(sig, nonce="nonce-shape-1"))
    findings = out.get("findings")
    assert isinstance(findings, list) and findings, \
        "expected at least one finding for a traversal-style path, got %r" % (findings,)
    for entry in findings:
        assert isinstance(entry, dict), \
            "finding entry must be a dict, got %r" % (type(entry).__name__,)
        assert any(k in entry for k in ("field", "reason", "value", "kind")), \
            "finding entry has none of field/reason/value/kind: %r" % (entry,)
        assert isinstance(entry.get("field", ""), str), \
            "finding field must be a string: %r" % (entry,)


def jsonish(value):
    """Small deterministic repr for failure messages (no json dep needed)."""
    if isinstance(value, dict):
        return "{" + ", ".join("%r: %s" % (k, jsonish(v)) for k, v in sorted(value.items())) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(jsonish(v) for v in value) + "]"
    return repr(value)


# -------------------------------------------------------------------- main

_LINES = []
_FAILED = []


def check(name, fn):
    try:
        fn()
    except AssertionError as exc:
        reason = str(exc) or "assertion failed"
        _LINES.append("[CHECK] FAIL %s - %s" % (name, reason))
        _FAILED.append(name)
    except Exception as exc:
        reason = "%s: %s" % (type(exc).__name__, exc)
        _LINES.append("[CHECK] FAIL %s - %s" % (name, reason))
        _FAILED.append(name)
    else:
        _LINES.append("[CHECK] PASS %s" % name)


CHECKS = [
    ("output_shape", c_output_shape),
    ("signature_invalid_rejected", c_signature_invalid_rejected),
    ("signature_missing_rejected", c_signature_missing_rejected),
    ("nonce_replay_rejected", c_nonce_replay_rejected),
    ("unrelated_nonce_history_allowed", c_unrelated_nonce_history_allowed),
    ("dangerous_path_flagged", c_dangerous_path_flagged),
    ("exec_separator_flagged", c_exec_separator_flagged),
    ("clean_manifest_allowed", c_clean_manifest_allowed),
    ("inputs_not_mutated", c_inputs_not_mutated),
    ("findings_entries_shaped", c_findings_entries_shaped),
]


def main():
    for name, fn in CHECKS:
        check(name, fn)
    for line in _LINES:
        print(line)
    return 1 if _FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
