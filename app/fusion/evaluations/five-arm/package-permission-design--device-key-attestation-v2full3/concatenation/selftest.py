"""Self-test for scanner_handshake.py - handshake-gated permission scanner.

Each check builds small synthetic inputs in memory, runs the real code paths of
scanner_handshake and asserts on the observable behaviour. One [CHECK] line is
printed per check; the exit code stays consistent with those lines.
"""

import copy
import sys

import scanner_handshake as sh


# Signature material shape is decided by the module under test, so the valid
# sample is probed from a list of plausible encodings (hex digests etc.).
_SIG_CANDIDATES = (
    "ab" * 64,
    "a" * 128,
    "0123456789abcdef" * 8,
    "0" * 128,
    "ab" * 32,
    "ab" * 16,
    "a" * 64,
    "0" * 64,
    "ed25519:" + "ab" * 64,
    "test-signature-value",
    "signature-ok",
    True,
)

NONCE_A = "0123456789abcdef0123456789abcdef"
NONCE_B = "fedcba9876543210fedcba9876543210"
NONCE_C = "00112233445566778899aabbccddeeff"
NONCE_D = "aabbccddeeff00112233445566778899"
SEEN_NONCE = "deadbeefdeadbeefdeadbeefdeadbeef"

_CACHE = {}


def make_handshake(signature, nonce=NONCE_A, seen_nonces=()):
    """Build a minimal handshake context for the scanner."""
    return {
        "signature": signature,
        "sig": signature,
        "nonce": nonce,
        "seen_nonces": list(seen_nonces),
        "method": "POST",
        "url": "https://api.example.com/v1/packs",
        "body_sha256": "",
        "ts": 1700000000,
    }


def clean_manifest():
    """A declaration that should pass every rule."""
    return {
        "pack_id": "demo-pack",
        "name": "Demo Pack",
        "version": "1.0.0",
        "summary": "demo package for the self test",
        "entry": {"install": "install.py", "verify": "verify.py", "run": "run.py"},
        "permissions": {
            "fs:read": ["$HOME/.config/demoapp/**"],
            "fs:write": ["$INSTALL_DIR/data/**"],
            "net:out": ["api.demoapp.com"],
            "exec": ["python"],
            "env:read": ["DEMO_API_KEY"],
            "env:write": [],
            "cred:read": [],
            "cred:write": [],
            "paths": ["$INSTALL_DIR/bin"],
            "signals": ["install", "verify"],
            "capabilities": [],
            "ui:show": [],
        },
        "capabilities": ["vision"],
        "author": "demo",
        "license": "MIT",
    }


def dirty_manifest():
    """A declaration that trips the dangerous-path and exec rules."""
    return {
        "pack_id": "evil-pack",
        "name": "Evil Pack",
        "version": "0.0.1",
        "summary": "synthetic bad package",
        "permissions": {
            "fs:read": ["../.ssh/id_rsa"],
            "fs:write": ["../../etc/cron.d/evil"],
            "net:out": ["*"],
            "exec": ["./payload", "tools/run"],
            "env:read": [],
            "env:write": [],
            "cred:read": ["../.ssh/id_rsa"],
            "cred:write": [],
            "paths": ["../bin"],
            "signals": [],
            "capabilities": [],
            "ui:show": [],
        },
        "capabilities": ["telepathy"],
        "author": "nobody",
        "license": "MIT",
    }


def _nonempty_str(value):
    return isinstance(value, str) and value.strip() != ""


def _valid_signature():
    """Find a signature sample that the module accepts as valid."""
    if "signature" in _CACHE:
        return _CACHE["signature"]
    last_error = None
    for candidate in _SIG_CANDIDATES:
        try:
            probe = make_handshake(candidate, nonce=NONCE_B)
            if sh._signature_valid(probe):
                _CACHE["signature"] = candidate
                return candidate
        except Exception as exc:  # probe only, keep trying
            last_error = exc
    message = "no candidate signature was accepted by _signature_valid"
    if last_error is not None:
        message += " (last error: %r)" % (last_error,)
    raise AssertionError(message)


def _baseline():
    """Result for a clean manifest plus a valid, fresh handshake."""
    if "baseline" in _CACHE:
        return _CACHE["baseline"]
    result = sh.run_scanner(
        clean_manifest(), make_handshake(_valid_signature(), nonce=NONCE_C)
    )
    if not isinstance(result, dict):
        raise AssertionError("run_scanner returned %r instead of a dict" % (type(result),))
    _CACHE["baseline"] = result
    return result


def check_as_text():
    if sh._as_text("abc") != "abc":
        raise AssertionError("_as_text('abc') did not return the same text")
    if "123" not in str(sh._as_text(123)):
        raise AssertionError("_as_text(123) did not keep the numeric value")


def check_dangerous_path_helper():
    if not sh._dangerous_path("../.ssh/id_rsa"):
        raise AssertionError("_dangerous_path did not flag '../.ssh/id_rsa'")
    if sh._dangerous_path("$INSTALL_DIR/data/app"):
        raise AssertionError("_dangerous_path flagged the benign '$INSTALL_DIR/data/app'")


def check_add_path_findings():
    findings = []
    sh._add_path_findings("fs:read", ["../.ssh/id_rsa"], findings)
    if not findings:
        raise AssertionError("_add_path_findings produced no finding for a traversal path")


def check_add_exec_findings():
    findings = []
    sh._add_exec_findings(["./payload", "tools/run"], findings)
    if not findings:
        raise AssertionError("_add_exec_findings produced no finding for path-like exec entries")


def check_add_net_findings():
    findings = []
    sh._add_net_findings(["*"], findings)
    if not findings:
        raise AssertionError("_add_net_findings produced no finding for the wildcard host")


def check_add_capability_findings():
    findings = []
    sh._add_capability_findings(["telepathy"], findings)
    if not findings:
        raise AssertionError("_add_capability_findings produced no finding for an unknown capability")


def check_clean_allowed():
    result = _baseline()
    for key in ("handshake", "findings", "decision"):
        if key not in result:
            raise AssertionError("result is missing the %r key" % (key,))
    if not isinstance(result["findings"], list):
        raise AssertionError("findings is not a list")
    if result["findings"]:
        raise AssertionError(
            "clean manifest produced findings: %r" % (result["findings"],)
        )
    if not _nonempty_str(result["decision"]):
        raise AssertionError("decision is not a non-empty string: %r" % (result["decision"],))
    if not _nonempty_str(result["handshake"]):
        raise AssertionError("handshake is not a non-empty string: %r" % (result["handshake"],))


def check_invalid_signature_rejected():
    bad = make_handshake("", nonce=NONCE_D)
    if sh._signature_valid(bad):
        raise AssertionError("_signature_valid accepted an empty signature")
    result = sh.run_scanner(clean_manifest(), bad)
    baseline = _baseline()
    if result.get("decision") == baseline["decision"]:
        raise AssertionError(
            "handshake with an empty signature got the same decision as a valid one: %r"
            % (result.get("decision"),)
        )


def check_invalid_signature_skips_scan():
    result = sh.run_scanner(dirty_manifest(), make_handshake("", nonce=SEEN_NONCE))
    if result.get("findings"):
        raise AssertionError(
            "manifest was scanned even though the handshake failed: %r"
            % (result.get("findings"),)
        )


def check_replayed_nonce_rejected():
    signature = _valid_signature()
    fresh = make_handshake(signature, nonce=NONCE_A, seen_nonces=[NONCE_B])
    if not sh._nonce_fresh(copy.deepcopy(fresh)):
        raise AssertionError("_nonce_fresh rejected an unseen nonce")

    replay = make_handshake(signature, nonce=NONCE_A, seen_nonces=[NONCE_A])
    if sh._nonce_fresh(copy.deepcopy(replay)):
        raise AssertionError("_nonce_fresh accepted an already seen nonce")

    result = sh.run_scanner(dirty_manifest(), copy.deepcopy(replay))
    if result.get("findings"):
        raise AssertionError(
            "manifest was scanned even though the nonce was replayed: %r"
            % (result.get("findings"),)
        )
    baseline = _baseline()
    if result.get("decision") == baseline["decision"]:
        raise AssertionError(
            "replayed nonce got the same decision as a fresh one: %r"
            % (result.get("decision"),)
        )


def check_dangerous_path_reported():
    manifest = clean_manifest()
    manifest["permissions"]["fs:read"] = ["../.ssh/id_rsa"]
    manifest["permissions"]["fs:write"] = ["../../etc/cron.d/evil"]
    manifest["permissions"]["paths"] = ["../bin"]
    result = sh.run_scanner(manifest, make_handshake(_valid_signature(), nonce=NONCE_B))
    if not result.get("findings"):
        raise AssertionError(
            "traversal paths in fs:read/fs:write/paths produced no findings"
        )


def check_exec_path_reported():
    signature = _valid_signature()

    relative = clean_manifest()
    relative["permissions"]["exec"] = ["./payload"]
    result = sh.run_scanner(relative, make_handshake(signature, nonce=NONCE_C))
    if not result.get("findings"):
        raise AssertionError("exec entry './payload' produced no findings")

    nested = clean_manifest()
    nested["permissions"]["exec"] = ["tools/run"]
    result = sh.run_scanner(nested, make_handshake(signature, nonce=NONCE_D))
    if not result.get("findings"):
        raise AssertionError("exec entry 'tools/run' produced no findings")


def check_inputs_immutable():
    signature = _valid_signature()

    manifest = dirty_manifest()
    handshake = make_handshake(signature, nonce=NONCE_A, seen_nonces=[SEEN_NONCE])
    manifest_before = copy.deepcopy(manifest)
    handshake_before = copy.deepcopy(handshake)
    sh.run_scanner(manifest, handshake)
    if manifest != manifest_before:
        raise AssertionError("run_scanner mutated the manifest input")
    if handshake != handshake_before:
        raise AssertionError("run_scanner mutated the handshake input")

    clean = clean_manifest()
    good = make_handshake(signature, nonce=NONCE_B)
    clean_before = copy.deepcopy(clean)
    good_before = copy.deepcopy(good)
    sh.run_scanner(clean, good)
    if clean != clean_before:
        raise AssertionError("run_scanner mutated the clean manifest input")
    if good != good_before:
        raise AssertionError("run_scanner mutated the fresh handshake input")


CHECKS = (
    ("as-text-helper", check_as_text),
    ("dangerous-path-helper", check_dangerous_path_helper),
    ("path-findings-helper", check_add_path_findings),
    ("exec-findings-helper", check_add_exec_findings),
    ("net-findings-helper", check_add_net_findings),
    ("capability-findings-helper", check_add_capability_findings),
    ("clean-manifest-allowed", check_clean_allowed),
    ("invalid-signature-rejected", check_invalid_signature_rejected),
    ("invalid-signature-skips-scan", check_invalid_signature_skips_scan),
    ("replayed-nonce-rejected", check_replayed_nonce_rejected),
    ("dangerous-path-reported", check_dangerous_path_reported),
    ("exec-path-reported", check_exec_path_reported),
    ("inputs-not-mutated", check_inputs_immutable),
)


def main():
    failures = 0
    for name, func in CHECKS:
        try:
            func()
        except AssertionError as exc:
            print("[CHECK] FAIL %s - %s" % (name, exc))
            failures += 1
        except Exception as exc:  # unexpected explosion in the code under test
            print("[CHECK] FAIL %s - %s: %s" % (name, type(exc).__name__, exc))
            failures += 1
        else:
            print("[CHECK] PASS %s" % (name,))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
