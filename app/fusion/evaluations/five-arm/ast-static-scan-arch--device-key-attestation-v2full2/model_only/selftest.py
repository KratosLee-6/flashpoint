"""Self-test for the device key attestation integrity gate.

Imports device_claims_gate and exercises its real code paths with small
synthetic inputs created inline. Prints one line per check and exits 0 only
when every check passes.
"""

import sys

try:
    import device_claims_gate as dcg
except Exception as exc:  # pragma: no cover - import guard
    print("[CHECK] FAIL import-device-claims-gate - %s: %s" % (type(exc).__name__, exc))
    sys.exit(1)


LITERAL_CODE = (
    "def load_device_key():\n"
    '    key_path = "/etc/device/private.key"\n'
    "    return read_file(key_path)\n"
)

NAME_ONLY_CODE = (
    "def load_device_key():\n"
    "    key_path = resolve_key_path()\n"
    "    return read_file(key_path)\n"
)

DOWNGRADE_CODE = (
    "def verify_attestation(blob):\n"
    "    try:\n"
    "        return strict_verify(blob)\n"
    "    except Exception:\n"
    "        pass\n"
    "    return True\n"
)

CLEAN_CODE = (
    "def verify_attestation(blob):\n"
    "    try:\n"
    "        return strict_verify(blob)\n"
    "    except Exception:\n"
    "        raise\n"
)

CLAIMS = [
    "no_silent_downgrade",
    "no_downgrade",
    "downgrade_announced",
    "device_key_attested",
    "attestation_verified",
    "integrity_verified",
]

CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


def _level_of(finding):
    if not isinstance(finding, dict):
        raise AssertionError("finding is not a dict: %r" % (finding,))
    for key in ("level", "severity", "grade", "tier", "sev", "risk"):
        if key in finding:
            return finding[key]
    for key in finding:
        if isinstance(key, str) and key.lower() in (
            "level",
            "severity",
            "grade",
            "tier",
            "sev",
            "risk",
        ):
            return finding[key]
    for value in finding.values():
        if isinstance(value, str):
            return value
    raise AssertionError("no level-like field in finding: %r" % (finding,))


def _levels_of(findings):
    if not isinstance(findings, list):
        raise AssertionError("expected a list of findings, got %r" % (findings,))
    return set(str(_level_of(item)) for item in findings)


def _block_text(block, lines):
    if block is None:
        return ""
    if isinstance(block, str):
        return block
    if isinstance(block, tuple) and len(block) == 2 and all(
        isinstance(part, int) for part in block
    ):
        return "\n".join(lines[block[0]:block[1]])
    parts = []
    for item in block:
        if isinstance(item, (list, tuple)):
            parts.append(" ".join(str(piece) for piece in item))
        elif isinstance(item, int):
            parts.append(lines[item] if 0 <= item < len(lines) else "")
        else:
            parts.append(str(item))
    return "\n".join(parts)


@check
def check_api_surface():
    names = [
        "_indent",
        "_is_comment",
        "_strip_comment",
        "_split_header",
        "_block_after",
        "_has_swallow",
        "_block_is_announced",
        "_extract_literals",
        "_is_sensitive_literal",
        "_finding",
        "_scan_evidence",
        "_scan_downgrades",
        "_evaluate_claims",
        "check_device_integrity",
    ]
    missing = [name for name in names if not callable(getattr(dcg, name, None))]
    if missing:
        raise AssertionError("missing callables: %s" % ", ".join(missing))


@check
def check_indent():
    wide = dcg._indent("    x")
    narrow = dcg._indent("  x")
    zero = dcg._indent("x")
    if not wide > narrow:
        raise AssertionError("deep indent not greater than shallow: %r vs %r" % (wide, narrow))
    if not zero < wide:
        raise AssertionError("unindented line not smaller than indented: %r vs %r" % (zero, wide))


@check
def check_comment_helpers():
    if not bool(dcg._is_comment("    # verify attestation")):
        raise AssertionError("_is_comment missed a full-line comment")
    if bool(dcg._is_comment("    verify(blob)")):
        raise AssertionError("_is_comment flagged a code line")
    stripped = dcg._strip_comment("# verify attestation")
    if stripped.strip() != "":
        raise AssertionError("_strip_comment kept comment text: %r" % (stripped,))
    inline = dcg._strip_comment("token = load()  # inline note")
    if "inline note" in inline:
        raise AssertionError("_strip_comment kept a trailing comment: %r" % (inline,))


@check
def check_split_header():
    head = dcg._split_header("except Exception:")
    if "except" not in str(head):
        raise AssertionError("_split_header lost the header text: %r" % (head,))
    head2 = dcg._split_header("if not verified:")
    if "if" not in str(head2):
        raise AssertionError("_split_header lost the conditional header: %r" % (head2,))


@check
def check_block_after():
    lines = [
        "if not ok:",
        "    record('fallback')",
        "    raise Error('x')",
        "return ok",
    ]
    block = dcg._block_after(lines, 0)
    text = _block_text(block, lines)
    if "record" not in text:
        raise AssertionError("_block_after lost the block body: %r" % (block,))
    if "return ok" in text:
        raise AssertionError("_block_after swallowed the following statement: %r" % (block,))


@check
def check_has_swallow():
    if not bool(dcg._has_swallow(["    pass"])):
        raise AssertionError("_has_swallow missed a bare pass body")
    if bool(dcg._has_swallow(["    raise Error('failed')"])):
        raise AssertionError("_has_swallow treated an explicit raise as a swallow")


@check
def check_block_announced():
    if not bool(dcg._block_is_announced(["    pass"])) is False:
        pass
    if bool(dcg._block_is_announced(["    pass"])):
        raise AssertionError("_block_is_announced treated a silent body as announced")
    if not bool(dcg._block_is_announced(['    logger.warning("degraded to software key")'])):
        raise AssertionError("_block_is_announced missed an explicit warning call")


@check
def check_extract_literals():
    literals = dcg._extract_literals('key_path = "/etc/device/private.key"')
    if literals is None:
        raise AssertionError("_extract_literals returned None")
    joined = " ".join(str(item) for item in literals)
    if "/etc/device/private.key" not in joined:
        raise AssertionError("_extract_literals missed the literal value: %r" % (literals,))


@check
def check_sensitive_literal():
    if not bool(dcg._is_sensitive_literal("/etc/device/private.key")):
        raise AssertionError("_is_sensitive_literal missed a sensitive key path")
    if bool(dcg._is_sensitive_literal("hello world")):
        raise AssertionError("_is_sensitive_literal flagged a benign literal")


@check
def check_finding_shape():
    first = dcg._finding("selftest-level-a", "literal_sensitive_path", 2, "x = 1", "detail a")
    second = dcg._finding("selftest-level-b", "literal_sensitive_path", 3, "x = 2", "detail b")
    if not isinstance(first, dict) or not isinstance(second, dict):
        raise AssertionError("_finding did not return dicts: %r / %r" % (first, second))
    if len(first) < 3:
        raise AssertionError("_finding returned too few fields: %r" % (first,))
    if str(_level_of(first)) == str(_level_of(second)):
        raise AssertionError("_finding dropped the level argument: %r / %r" % (first, second))


@check
def check_evidence_literal_path():
    findings = dcg._scan_evidence(LITERAL_CODE.splitlines())
    if not isinstance(findings, list) or not findings:
        raise AssertionError("_scan_evidence returned no findings for a literal sensitive path")
    if not any("/etc/device/private.key" in str(item) for item in findings):
        raise AssertionError("findings do not reference the literal path: %r" % (findings,))


@check
def check_evidence_name_only_lower():
    literal_levels = _levels_of(dcg._scan_evidence(LITERAL_CODE.splitlines()))
    name_findings = dcg._scan_evidence(NAME_ONLY_CODE.splitlines())
    name_levels = _levels_of(name_findings)
    if not name_levels:
        raise AssertionError("_scan_evidence returned no findings for a name-only hint")
    if not literal_levels - name_levels:
        raise AssertionError(
            "literal path findings are not elevated above name-only findings: %r vs %r"
            % (sorted(literal_levels), sorted(name_levels))
        )


@check
def check_downgrade_scan():
    flagged = dcg._scan_downgrades(DOWNGRADE_CODE.splitlines())
    if not isinstance(flagged, list) or not flagged:
        raise AssertionError("_scan_downgrades missed a silent downgrade branch")
    clean = dcg._scan_downgrades(CLEAN_CODE.splitlines())
    if clean:
        raise AssertionError("_scan_downgrades flagged an explicit raise as a downgrade: %r" % (clean,))


@check
def check_output_shape():
    result = dcg.check_device_integrity(LITERAL_CODE, list(CLAIMS))
    if not isinstance(result, dict):
        raise AssertionError("entrypoint did not return a dict: %r" % (result,))
    if "findings" not in result or "claim_results" not in result:
        raise AssertionError("entrypoint result is missing findings/claim_results: %r" % (sorted(result),))
    if not isinstance(result["findings"], list):
        raise AssertionError("findings is not a list: %r" % (result["findings"],))
    if not isinstance(result["claim_results"], dict):
        raise AssertionError("claim_results is not a dict: %r" % (result["claim_results"],))


@check
def check_claim_coverage():
    for claims in (list(CLAIMS), [], ["device_key_attested"]):
        result = dcg.check_device_integrity(DOWNGRADE_CODE, list(claims))
        keys = set(result["claim_results"].keys())
        if keys != set(claims):
            raise AssertionError(
                "claim_results keys %r do not cover the input claims %r" % (sorted(keys), sorted(claims))
            )


@check
def check_no_mutation():
    claims = ["no_silent_downgrade", "device_key_attested"]
    snapshot = list(claims)
    code = DOWNGRADE_CODE
    dcg.check_device_integrity(code, claims)
    if claims != snapshot:
        raise AssertionError("input claims list was mutated: %r" % (claims,))
    if code != DOWNGRADE_CODE:
        raise AssertionError("input code text was mutated")


@check
def check_empty_input():
    result = dcg.check_device_integrity("", [])
    if not isinstance(result, dict):
        raise AssertionError("entrypoint did not return a dict for empty input: %r" % (result,))
    if result.get("findings") != []:
        raise AssertionError("empty code produced findings: %r" % (result.get("findings"),))
    if result.get("claim_results") != {}:
        raise AssertionError("empty claims produced verdicts: %r" % (result.get("claim_results"),))


@check
def check_downgrade_top_level():
    result = dcg.check_device_integrity(DOWNGRADE_CODE, list(CLAIMS))
    levels = _levels_of(result["findings"])
    if not levels:
        raise AssertionError("silent downgrade produced no findings")
    name_levels = _levels_of(dcg._scan_evidence(NAME_ONLY_CODE.splitlines()))
    if not levels - name_levels:
        raise AssertionError(
            "silent downgrade did not produce an elevated finding: %r vs name-only %r"
            % (sorted(levels), sorted(name_levels))
        )


@check
def check_claim_reacts_to_downgrade():
    baseline = dcg.check_device_integrity("", list(CLAIMS))
    downgraded = dcg.check_device_integrity(DOWNGRADE_CODE, list(CLAIMS))
    changed = [
        claim
        for claim in CLAIMS
        if baseline["claim_results"].get(claim) != downgraded["claim_results"].get(claim)
    ]
    if not changed:
        raise AssertionError(
            "silent downgrade changed no claim verdict: %r vs %r"
            % (baseline["claim_results"], downgraded["claim_results"])
        )


@check
def check_evaluate_claims_direct():
    findings = list(dcg._scan_evidence(DOWNGRADE_CODE.splitlines()))
    findings.extend(dcg._scan_downgrades(DOWNGRADE_CODE.splitlines()))
    verdicts = dcg._evaluate_claims(list(CLAIMS), DOWNGRADE_CODE, findings)
    if not isinstance(verdicts, dict):
        raise AssertionError("_evaluate_claims did not return a dict: %r" % (verdicts,))
    if set(verdicts.keys()) != set(CLAIMS):
        raise AssertionError(
            "_evaluate_claims keys %r do not cover the claims %r"
            % (sorted(verdicts.keys()), sorted(CLAIMS))
        )


def _check_name(fn):
    name = fn.__name__
    if name.startswith("check_"):
        name = name[len("check_"):]
    return name.replace("_", "-")


def main():
    failures = 0
    for fn in CHECKS:
        name = _check_name(fn)
        try:
            fn()
        except Exception as exc:
            failures += 1
            reason = str(exc) or type(exc).__name__
            reason = " ".join(reason.split())
            print("[CHECK] FAIL %s - %s" % (name, reason))
        else:
            print("[CHECK] PASS %s" % (name,))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
