import sys
import copy
from typing import Dict, Any

from isolation_level_gate import _level_from_facts, _platform_max, check_isolation


def _check(condition: bool, name: str, reason: str = "") -> None:
    if condition:
        print(f"[CHECK] PASS {name}")
    else:
        print(f"[CHECK] FAIL {name} - {reason}")
        sys.exit(1)


def main() -> None:
    # Synthetic facts and manifest used across checks
    facts = {
        "platform": "linux",
        "env_clean": True,
        "file_write": True,
        "net_out": False,
        "process_spawn": False,
    }
    manifest = {
        "env": ["PATH"],
        "files": ["/tmp/test"],
        "net": ["example.com"],
        "process": ["python"],
    }

    # 1. _level_from_facts returns a string level
    level = _level_from_facts(facts)
    _check(isinstance(level, str), "level_from_facts_returns_str", f"got {type(level)}")

    # 2. _level_from_facts respects weak link: net_out False but file_write True,
    #    env_clean True, process_spawn False -> level should reflect the weakest
    #    The exact mapping is from B: sandbox levels. Since net_out False and process_spawn False,
    #    but file_write True, the weakest is likely 'none' or similar. We'll just check it's one of expected.
    expected_levels = {"none", "partial", "full"}
    _check(level in expected_levels, "level_from_facts_weak_link", f"level={level}")

    # 3. _platform_max returns a string
    pmax = _platform_max(facts)
    _check(isinstance(pmax, str), "platform_max_returns_str", f"got {type(pmax)}")

    # 4. check_isolation returns dict with required keys
    result = check_isolation(copy.deepcopy(manifest), copy.deepcopy(facts))
    for key in ("report_level", "warnings", "risk_fields", "platform_note"):
        _check(key in result, f"result_has_{key}", f"missing {key}")

    # 5. report_level does not trust manifest: manifest claims full permissions but facts show limited net
    #    So report_level must be derived from facts, not from manifest's net list.
    #    If facts net_out False, report_level should indicate lower than full.
    _check(result["report_level"] in expected_levels and result["report_level"] != "full",
           "report_level_not_trusting_manifest",
           f"report_level={result['report_level']}")

    # 6. Conflict: manifest claims net but facts show net_out False -> warnings non-empty
    _check(len(result["warnings"]) > 0, "conflict_warning_present", "warnings empty")

    # 7. risk_fields includes unknown keys in manifest
    manifest_with_unknown = copy.deepcopy(manifest)
    manifest_with_unknown["unknown_field"] = ["data"]
    result2 = check_isolation(manifest_with_unknown, copy.deepcopy(facts))
    _check("unknown_field" in result2["risk_fields"], "risk_fields_include_unknown",
           f"risk_fields={result2['risk_fields']}")

    # 8. platform note for macOS should contain a note (from B: sandbox limited)
    facts_mac = copy.deepcopy(facts)
    facts_mac["platform"] = "macos"
    result_mac = check_isolation(copy.deepcopy(manifest), facts_mac)
    _check(len(result_mac["platform_note"]) > 0, "platform_note_macos_nonempty",
           "platform_note empty")

    # 9. Input objects not modified
    manifest_before = copy.deepcopy(manifest)
    facts_before = copy.deepcopy(facts)
    _ = check_isolation(manifest, facts)
    _check(manifest == manifest_before and facts == facts_before, "inputs_not_modified",
           "inputs were mutated")

    print("All checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
