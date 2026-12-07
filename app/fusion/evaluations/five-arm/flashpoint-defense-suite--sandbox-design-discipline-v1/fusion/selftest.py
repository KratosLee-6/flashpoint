import json
import sys
from typing import Any, Dict

from isolation_level_gate import check_isolation


def _run_check(name: str, fn) -> None:
    try:
        fn()
        print(f"[CHECK] PASS {name}")
    except Exception as exc:  # noqa: BLE001 - deliberate catch-all for selftest
        print(f"[CHECK] FAIL {name} - {exc}")
        sys.exit(1)


def _check_basic() -> None:
    """Basic caller can import and call the function."""
    manifest = {}
    facts = {}
    result = check_isolation(manifest, facts)
    assert isinstance(result, dict), "result must be a dict"
    for key in ("report_level", "warnings", "risk_fields", "platform_note"):
        assert key in result, f"missing key {key}"


def _check_no_mutation() -> None:
    """Inputs are not modified by the function."""
    manifest = {"net": "out"}
    facts = {"probe_net_out": "blocked"}
    manifest_copy = json.loads(json.dumps(manifest))
    facts_copy = json.loads(json.dumps(facts))
    check_isolation(manifest, facts)
    assert manifest == manifest_copy, "manifest was mutated"
    assert facts == facts_copy, "facts were mutated"


def _check_risk_fields() -> None:
    """Unknown manifest keys are reported in risk_fields."""
    manifest = {"unknown_key": "value"}
    facts = {}
    result = check_isolation(manifest, facts)
    assert "unknown_key" in result["risk_fields"], "unknown key not in risk_fields"


def _check_warning_on_conflict() -> None:
    """Declared isolation but facts show non-isolation leads to warning."""
    manifest = {"env": "purified"}  # declaration says env is purified
    facts = {"probe_env": "leaked"}   # facts say env leak exists
    result = check_isolation(manifest, facts)
    assert result["warnings"], "expected non-empty warnings for conflict"


def _check_platform_note() -> None:
    """Platform note is present when platform is detected."""
    manifest = {}
    facts = {"platform": "macOS"}
    result = check_isolation(manifest, facts)
    assert result["platform_note"], "expected platform_note for macOS"


def _check_level_aggregation() -> None:
    """Multiple probes: level follows weakest rule."""
    manifest = {}
    facts = {
        "probe_env": "blocked",
        "probe_file_write": "blocked",
        "probe_net_out": "allowed",   # weakest
        "probe_process": "blocked",
    }
    result = check_isolation(manifest, facts)
    # The expected weakest level is "low" according to the evidence rules.
    assert result["report_level"] == "low", f"expected 'low', got {result['report_level']}"


def main() -> None:
    _run_check("basic", _check_basic)
    _run_check("no_mutation", _check_no_mutation)
    _run_check("risk_fields", _check_risk_fields)
    _run_check("warning_on_conflict", _check_warning_on_conflict)
    _run_check("platform_note", _check_platform_note)
    _run_check("level_aggregation", _check_level_aggregation)
    print("All checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
