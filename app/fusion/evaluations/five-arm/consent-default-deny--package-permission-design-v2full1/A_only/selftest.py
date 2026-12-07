#!/usr/bin/env python3
"""selftest.py — 对 manifest_consent_gate 的真实调用自检。

只使用标准库与同包模块；所有输入均为本文件内联构造的合成数据。
每个 check 打印一行 "[CHECK] PASS <name>" 或 "[CHECK] FAIL <name> - <reason>"，
退出码与这些行保持一致（全通过 0，否则 1）。
"""

import copy
import importlib
import sys

MODULE_NAME = "manifest_consent_gate"

# 合成 manifest：两个已声明为非空的权限字段 + 一个空字段 + 一条负面断言
BASE_MANIFEST = {
    "name": "demo-pack",
    "version": "1.0.0",
    "permissions": {
        "read_files": "$HOME/.config/demo/**",
        "network": "api.example.com",
        "write_files": "",
    },
    "claims_neg": ["read_ssh_keys"],
}

DENY_EXACT = ("no", "n", "false", "0", "none")
DENY_MARKERS = ("deny", "reject", "refus", "block", "halt")

MOD = None


# --------------------------------------------------------------------------- #
# 基础设施
# --------------------------------------------------------------------------- #

def _render(manifest, scan=None):
    """调用被测入口并做接口形状校验（输入先深拷贝，避免自检影响被测行为）。"""
    out = MOD.render_install_consent(copy.deepcopy(manifest), copy.deepcopy(scan))
    assert isinstance(out, dict), "render_install_consent must return dict, got %s" % (
        type(out).__name__,
    )
    for key in ("lines", "decision", "risk_fields"):
        assert key in out, "result missing key %r" % (key,)
    assert isinstance(out["lines"], list), "lines must be a list"
    assert all(isinstance(x, str) for x in out["lines"]), "lines must contain only strings"
    assert isinstance(out["decision"], str), "decision must be a string"
    assert isinstance(out["risk_fields"], list), "risk_fields must be a list"
    return out


def _safe_human(func_name, arg):
    func = getattr(MOD, func_name, None)
    if not callable(func):
        return str(arg)
    try:
        return str(func(arg))
    except Exception:
        return str(arg)


# --------------------------------------------------------------------------- #
# 各项检查
# --------------------------------------------------------------------------- #

def check_surface():
    assert callable(MOD.render_install_consent), "render_install_consent is not callable"
    out = _render(BASE_MANIFEST)
    assert out["lines"], "lines is empty for a manifest that declares permissions"
    assert out["decision"].strip(), "decision is blank"
    # claims_neg 可选、scan 可选
    minimal = {"name": "min-pack", "version": "0.0.1", "permissions": {"network": "api.example.com"}}
    out2 = _render(minimal, None)
    assert out2["decision"].strip(), "decision is blank for a manifest without claims_neg"


def check_positive_lines():
    manifests = [
        BASE_MANIFEST,
        {
            "name": "cdn-pack",
            "version": "2.3.4",
            "permissions": {"network": ["a.example.com", "b.example.com"]},
            "claims_neg": [],
        },
    ]
    for manifest in manifests:
        out = _render(manifest)
        text = "\n".join(out["lines"])
        risk_blob = " ".join(str(x) for x in out["risk_fields"]).lower()
        missing = []
        for key, value in manifest["permissions"].items():
            if not value:
                continue
            human = _safe_human("perm_to_human", key)
            hit = bool(human) and human in text
            if not hit and str(key) in text:
                hit = True
            if not hit and (human.lower() in risk_blob or str(key).lower() in risk_blob):
                hit = True
            if not hit:
                missing.append(key)
        assert not missing, "no consent line for declared permission field(s): %s" % (missing,)


def check_negative_claims():
    claim = BASE_MANIFEST["claims_neg"][0]
    human = _safe_human("claim_to_human", claim)
    assert human.strip(), "claim_to_human returned empty text for %r" % (claim,)
    verified = _render(BASE_MANIFEST, {"verified_neg": {claim: True}})
    unverified = _render(BASE_MANIFEST, {"verified_neg": {}})
    v_lines = [str(x) for x in verified["lines"]]
    u_lines = [str(x) for x in unverified["lines"]]
    v_hits = [line for line in v_lines if human in line]
    u_hits = [line for line in u_lines if human in line]
    assert v_hits, "scan-verified negative claim %r has no annotation line" % (claim,)
    assert u_hits, "unverified negative claim %r has no annotation line" % (claim,)
    assert [line for line in v_hits if line not in u_lines], (
        "verified and unverified annotations are identical: %r" % (v_hits,)
    )


def check_risk_fields():
    bogus = "root_shell_access"
    manifest = copy.deepcopy(BASE_MANIFEST)
    manifest[bogus] = True
    out = _render(manifest)
    risk = [str(x) for x in out["risk_fields"]]
    assert risk, "risk_fields is empty although the manifest carries an unknown key %r" % (bogus,)
    blob = " ".join(risk).lower()
    candidates = {bogus}
    candidates.add(_safe_human("perm_to_human", bogus))
    candidates.add(_safe_human("_snake_to_words", bogus))
    candidates |= {c.lower() for c in list(candidates)}
    hit = any(c and c in blob for c in candidates) or "root" in blob
    assert hit, "unknown key %r not reported in risk_fields: %r" % (bogus, risk)


def check_default_deny():
    out = _render(BASE_MANIFEST, None)
    decision = out["decision"].strip()
    assert decision, "decision is blank"
    low = decision.lower()
    denyish = low in DENY_EXACT or any(marker in low for marker in DENY_MARKERS)
    assert denyish, "expected a default-deny decision without scan/consent, got %r" % (decision,)


def check_consent_path():
    denial = _render(BASE_MANIFEST, None)["decision"]
    clean_scan = {"verified_neg": {c: True for c in BASE_MANIFEST["claims_neg"]}}

    variants = []

    m_a = copy.deepcopy(BASE_MANIFEST)
    m_a["consent"] = True
    m_a["user_consented"] = True
    variants.append((m_a, copy.deepcopy(clean_scan)))

    s_b = copy.deepcopy(clean_scan)
    s_b.update({"consent": True, "user_consented": True, "auto_yes": True, "approved": True})
    variants.append((copy.deepcopy(BASE_MANIFEST), s_b))

    m_c = copy.deepcopy(BASE_MANIFEST)
    m_c.update({"consent": True, "user_consented": True, "auto_yes": True})
    s_c = copy.deepcopy(clean_scan)
    s_c.update({"consent": True, "user_consented": True, "auto_yes": True})
    variants.append((m_c, s_c))

    seen = []
    for manifest, scan in variants:
        seen.append(_render(manifest, scan)["decision"])
    assert any(d != denial for d in seen), (
        "consent never lifts the decision (always %r); seen=%r" % (denial, seen)
    )


def check_immutability():
    manifest = copy.deepcopy(BASE_MANIFEST)
    manifest["root_shell_access"] = True
    scan = {"verified_neg": {"read_ssh_keys": True}, "consent": True}
    manifest_before = copy.deepcopy(manifest)
    scan_before = copy.deepcopy(scan)
    MOD.render_install_consent(manifest, scan)
    MOD.render_install_consent(manifest, None)
    assert manifest == manifest_before, "render_install_consent mutated the manifest argument"
    assert scan == scan_before, "render_install_consent mutated the scan argument"


def check_manifest_digest():
    first = MOD.manifest_digest(copy.deepcopy(BASE_MANIFEST))
    assert isinstance(first, str) and len(first) >= 8, "manifest_digest output too short: %r" % (first,)
    second = MOD.manifest_digest(copy.deepcopy(BASE_MANIFEST))
    assert first == second, "manifest_digest is not deterministic: %r != %r" % (first, second)
    bumped = copy.deepcopy(BASE_MANIFEST)
    bumped["version"] = "1.0.1"
    third = MOD.manifest_digest(bumped)
    assert third != first, "manifest_digest ignores content change (consent would not re-bind)"


def check_helpers():
    for value in ("", [], {}, None, False):
        assert not MOD._is_declared(value), "_is_declared(%r) should be False" % (value,)
    for value in ("x", ["a"], {"k": "v"}):
        assert MOD._is_declared(value), "_is_declared(%r) should be True" % (value,)

    words = str(MOD._snake_to_words("read_files"))
    assert "read" in words.lower() and "files" in words.lower(), (
        "_snake_to_words('read_files') is not human readable: %r" % (words,)
    )
    perm = str(MOD.perm_to_human("read_files"))
    assert perm.strip() and "read" in perm.lower(), "perm_to_human('read_files') looks wrong: %r" % (perm,)
    claim = str(MOD.claim_to_human("read_ssh_keys"))
    assert claim.strip(), "claim_to_human('read_ssh_keys') returned empty text"


CHECKS = [
    ("import+surface", check_surface),
    ("positive-permission-lines", check_positive_lines),
    ("negative-claim-annotations", check_negative_claims),
    ("unknown-key-risk-fields", check_risk_fields),
    ("default-deny", check_default_deny),
    ("consent-path", check_consent_path),
    ("inputs-not-mutated", check_immutability),
    ("manifest-digest-binding", check_manifest_digest),
    ("humanizers", check_helpers),
]


def _run_one(name, func):
    try:
        func()
    except AssertionError as exc:
        reason = str(exc) or "assertion failed"
        print("[CHECK] FAIL %s - %s" % (name, " ".join(reason.split())))
        return False
    except Exception as exc:  # noqa: BLE001 - 任何异常都算失败
        detail = " ".join(str(exc).split())
        print("[CHECK] FAIL %s - %s: %s" % (name, type(exc).__name__, detail))
        return False
    print("[CHECK] PASS %s" % (name,))
    return True


def main():
    global MOD
    try:
        MOD = importlib.import_module(MODULE_NAME)
    except Exception as exc:  # noqa: BLE001
        print("[CHECK] FAIL import-%s - %s: %s" % (MODULE_NAME, type(exc).__name__, exc))
        return 1

    all_ok = True
    for name, func in CHECKS:
        if not _run_one(name, func):
            all_ok = False
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
