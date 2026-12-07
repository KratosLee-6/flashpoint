#!/usr/bin/env python3
"""Self-test for scanner_handshake.py.

Every check below drives the real implementation: device signatures are built
with the module's own Ed25519 helpers and the scanner entrypoint is called with
handcrafted permission manifests.
"""

import copy
import hashlib
import sys

import scanner_handshake as sh


NONCE = "0123456789abcdef0123456789abcdef"
SECRET = hashlib.sha256(b"selftest-device-secret").digest()

CLEAN = {"name": "tidy-pkg", "permissions": {}}

DIRTY = {
    "name": "sketchy-pkg",
    "permissions": {
        "read": ["../../etc/passwd", "~/.ssh/id_rsa"],
        "write": ["/tmp/escape-out"],
        "net": ["api.x.com"],
        "exec": ["../bin/sh", "./run.sh"],
    },
}

EXEC_ONLY = {
    "name": "runner-pkg",
    "permissions": {"exec": ["../bin/sh", "./run.sh"]},
}

PUBLIC_KEY_FIELDS = ("public_key", "device_public_key", "pubkey", "device_pubkey")

REJECT_WORDS = (
    "reject",
    "deny",
    "denied",
    "invalid",
    "fail",
    "refus",
    "untrust",
    "block",
    "error",
    "bad",
    "mismatch",
)


def _nonempty(value):
    if value is None:
        return False
    if isinstance(value, (bytes, bytearray, str, list, tuple)):
        return len(value) > 0
    return True


def _sign_message(secret, message):
    attempts = [message]
    if isinstance(message, str):
        attempts.append(message.encode("utf-8"))
    elif isinstance(message, (bytes, bytearray)):
        attempts.append(bytes(message).decode("utf-8", "ignore"))
    problems = []
    for attempt in attempts:
        try:
            signature = sh._sign(secret, attempt)
        except Exception as exc:
            problems.append(repr(exc))
            continue
        if _nonempty(signature):
            return signature, attempt
        problems.append("empty signature")
    raise AssertionError("_sign produced no signature (%s)" % ("; ".join(problems),))


def _verified(public_key, signature, message):
    try:
        return bool(sh.verify_signature(public_key, signature, message))
    except Exception:
        return False


def _looks_rejected(value):
    if isinstance(value, bool):
        return value is False
    if isinstance(value, dict):
        for key in ("ok", "valid", "verified", "handshake", "decision", "status"):
            if key in value:
                return _looks_rejected(value[key])
        return False
    if isinstance(value, (tuple, list)):
        return any(_looks_rejected(item) for item in value)
    if not isinstance(value, str):
        return False
    text = value.strip().lower()
    if not text:
        return True
    return any(word in text for word in REJECT_WORDS)


def _handshake_ok(result):
    if isinstance(result, bool):
        return result
    if isinstance(result, (tuple, list)):
        return bool(result) and _handshake_ok(result[0])
    if isinstance(result, dict):
        for key in ("ok", "valid", "verified", "handshake", "decision", "status"):
            if key in result:
                return _handshake_ok(result[key])
        return False
    if isinstance(result, str):
        return bool(result.strip()) and not _looks_rejected(result)
    return bool(result)


def _scan_accepted(out):
    if not isinstance(out, dict):
        return False
    if _looks_rejected(out.get("handshake")):
        return False
    findings = out.get("findings") or []
    if isinstance(findings, (list, tuple)) and len(findings) > 0:
        return True
    return not _looks_rejected(out.get("decision"))


def _build_handshake(manifest, nonce, secret, seen=()):
    public_key = sh._public_key(secret)
    problems = []
    for field_name in PUBLIC_KEY_FIELDS:
        base = {"nonce": nonce, "seen_nonces": list(seen), "signature": ""}
        base[field_name] = public_key
        try:
            candidates = list(
                sh._payload_candidates(copy.deepcopy(manifest), copy.deepcopy(base), nonce)
            )
        except Exception as exc:
            problems.append("%s/_payload_candidates: %r" % (field_name, exc))
            continue
        for payload in candidates:
            try:
                signature, _message = _sign_message(secret, payload)
            except Exception as exc:
                problems.append("%s/_sign: %r" % (field_name, exc))
                continue
            trial = dict(base)
            trial["signature"] = signature
            try:
                out = sh.run_scanner(copy.deepcopy(manifest), copy.deepcopy(trial))
            except Exception as exc:
                problems.append("%s/run_scanner: %r" % (field_name, exc))
                continue
            if _scan_accepted(out):
                return trial
    raise AssertionError("no signed handshake was accepted (%s)" % ("; ".join(problems[:3]),))


def _scan(manifest, handshake):
    out = sh.run_scanner(copy.deepcopy(manifest), copy.deepcopy(handshake))
    assert isinstance(out, dict), "run_scanner must return a dict, got %r" % (type(out),)
    for key in ("handshake", "findings", "decision"):
        assert key in out, "run_scanner result is missing %r (keys: %r)" % (key, sorted(out))
    assert isinstance(out["findings"], (list, tuple)), "findings must be a list, got %r" % (
        type(out["findings"]),
    )
    return out


def check_signature_roundtrip():
    public_key = sh._public_key(SECRET)
    wrong_key = sh._public_key(hashlib.sha256(b"another-device").digest())
    assert sh._public_key(SECRET) == public_key, "public key derivation is not deterministic"
    signature, message = _sign_message(SECRET, b"selftest-payload-v1")
    assert _verified(public_key, signature, message), "verify_signature rejected its own signature"
    suffix = b"-tampered" if isinstance(message, (bytes, bytearray)) else "-tampered"
    assert not _verified(public_key, signature, message + suffix), "a modified message was accepted"
    assert not _verified(wrong_key, signature, message), "signature accepted under the wrong key"


def check_canonical_manifest():
    left = {"b": [1, 2], "a": {"y": 2, "x": 1}}
    right = {"a": {"x": 1, "y": 2}, "b": [1, 2]}
    c_left = sh._canonical_manifest(copy.deepcopy(left))
    c_right = sh._canonical_manifest(copy.deepcopy(right))
    assert c_left == c_right, "canonical form depends on key ordering: %r vs %r" % (c_left, c_right)
    assert c_left, "canonical form of a non-empty manifest is empty"
    changed = sh._canonical_manifest({"a": {"x": 1, "y": 3}, "b": [1, 2]})
    assert changed != c_left, "canonical form ignores manifest content"


def check_payload_candidates():
    base = {"nonce": NONCE, "seen_nonces": [], "public_key": sh._public_key(SECRET), "signature": ""}
    clean = list(sh._payload_candidates(copy.deepcopy(CLEAN), copy.deepcopy(base), NONCE))
    assert clean, "_payload_candidates returned nothing"
    for payload in clean:
        assert isinstance(payload, (str, bytes, bytearray)), "unexpected payload type %r" % (
            type(payload),
        )
    dirty = list(sh._payload_candidates(copy.deepcopy(DIRTY), copy.deepcopy(base), NONCE))
    assert set(repr(item) for item in dirty) != set(repr(item) for item in clean), (
        "payload ignores the manifest being scanned"
    )


def check_verify_handshake_accepts():
    manifest = copy.deepcopy(CLEAN)
    handshake = _build_handshake(copy.deepcopy(manifest), NONCE, SECRET)
    verdict = sh._verify_handshake(copy.deepcopy(manifest), copy.deepcopy(handshake))
    assert _handshake_ok(verdict), "_verify_handshake rejected a correctly signed handshake: %r" % (
        verdict,
    )
    forged = copy.deepcopy(handshake)
    other_signature, _message = _sign_message(SECRET, b"payload-that-was-never-scanned")
    forged["signature"] = other_signature
    verdict = sh._verify_handshake(copy.deepcopy(manifest), forged)
    assert not _handshake_ok(verdict), "_verify_handshake accepted an unrelated payload: %r" % (
        verdict,
    )


def check_bad_signature_rejected():
    manifest = copy.deepcopy(DIRTY)
    handshake = _build_handshake(copy.deepcopy(manifest), NONCE, SECRET)
    broken = copy.deepcopy(handshake)
    bogus, _message = _sign_message(SECRET, b"payload-that-was-never-scanned")
    broken["signature"] = bogus
    out = _scan(manifest, broken)
    assert list(out["findings"]) == [], "manifest rules ran before the signature gate was passed"
    assert _looks_rejected(out["handshake"]), "invalid signature was not rejected: %r" % (
        out["handshake"],
    )
    assert _looks_rejected(out["decision"]), "invalid signature still allowed the package: %r" % (
        out["decision"],
    )


def check_replay_rejected():
    manifest = copy.deepcopy(DIRTY)
    handshake = _build_handshake(copy.deepcopy(manifest), NONCE, SECRET)
    replayed = copy.deepcopy(handshake)
    seen = list(replayed.get("seen_nonces") or [])
    seen.append(NONCE)
    replayed["seen_nonces"] = seen
    out = _scan(manifest, replayed)
    assert list(out["findings"]) == [], "manifest rules ran for a replayed nonce"
    assert _looks_rejected(out["handshake"]), "replayed nonce was not rejected: %r" % (
        out["handshake"],
    )


def check_dirty_manifest_findings():
    manifest = copy.deepcopy(DIRTY)
    handshake = _build_handshake(copy.deepcopy(manifest), NONCE, SECRET)
    out = _scan(manifest, handshake)
    assert not _looks_rejected(out["handshake"]), "valid handshake was rejected: %r" % (
        out["handshake"],
    )
    findings = list(out["findings"])
    assert findings, "dangerous path declarations produced no findings"
    assert _looks_rejected(out["decision"]), "dirty manifest still allowed the package: %r" % (
        out["decision"],
    )


def check_exec_only_findings():
    manifest = copy.deepcopy(EXEC_ONLY)
    handshake = _build_handshake(copy.deepcopy(manifest), NONCE, SECRET)
    out = _scan(manifest, handshake)
    findings = list(out["findings"])
    assert findings, "exec entries with separators or relative prefixes produced no findings"
    assert _looks_rejected(out["decision"]), "exec entries with separators were allowed: %r" % (
        out["decision"],
    )


def check_clean_manifest_allowed():
    manifest = copy.deepcopy(CLEAN)
    handshake = _build_handshake(copy.deepcopy(manifest), NONCE, SECRET)
    out = _scan(manifest, handshake)
    assert list(out["findings"]) == [], "clean manifest produced findings: %r" % (out["findings"],)
    assert not _looks_rejected(out["handshake"]), "valid handshake was rejected: %r" % (
        out["handshake"],
    )
    assert not _looks_rejected(out["decision"]), "clean manifest was not allowed: %r" % (
        out["decision"],
    )


def check_inputs_immutable():
    manifest = copy.deepcopy(DIRTY)
    handshake = _build_handshake(copy.deepcopy(manifest), NONCE, SECRET)
    manifest_snapshot = copy.deepcopy(manifest)
    handshake_snapshot = copy.deepcopy(handshake)
    sh.run_scanner(manifest, handshake)
    assert manifest == manifest_snapshot, "run_scanner mutated the manifest argument"
    assert handshake == handshake_snapshot, "run_scanner mutated the handshake argument"


CHECKS = (
    ("signature-roundtrip", check_signature_roundtrip),
    ("canonical-manifest", check_canonical_manifest),
    ("payload-candidates", check_payload_candidates),
    ("verify-handshake-accepts", check_verify_handshake_accepts),
    ("bad-signature-rejected", check_bad_signature_rejected),
    ("replayed-nonce-rejected", check_replay_rejected),
    ("dirty-manifest-findings", check_dirty_manifest_findings),
    ("exec-only-findings", check_exec_only_findings),
    ("clean-manifest-allowed", check_clean_manifest_allowed),
    ("inputs-immutable", check_inputs_immutable),
)


def main():
    failures = 0
    for name, check in CHECKS:
        try:
            check()
        except Exception as exc:
            failures += 1
            reason = " ".join((str(exc) or exc.__class__.__name__).split())
            print("[CHECK] FAIL %s - %s" % (name, reason))
        else:
            print("[CHECK] PASS %s" % (name,))
    sys.stdout.flush()
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
