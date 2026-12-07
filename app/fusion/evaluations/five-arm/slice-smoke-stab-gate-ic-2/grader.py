import importlib.util
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
checks = []
try:
    source = root / "version_gate.py"
    spec = importlib.util.spec_from_file_location("slice_version_gate", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    data = json.loads((root / "slice-version-gate-input.json").read_text(encoding="utf-8"))
    original = json.dumps(data, sort_keys=True)
    result = module.check_versions(data["items"])
    allowed = result.get("allowed")
    blocked = result.get("blocked")
    checks.append(("allowed_count", result.get("allowed_count") == 3))
    checks.append(("blocked_count", result.get("blocked_count") == 2))
    checks.append(("allowed_exact", allowed == ["alpha", "gamma", "epsilon"]))
    blocked_map = {item.get("name"): item.get("failed") for item in blocked} if isinstance(blocked, list) else {}
    checks.append(("blocked_reasons_exact",
                   blocked_map.get("beta") == ["<2.0"] and blocked_map.get("delta") == [">1.0"]
                   and len(blocked_map) == 2))
    missing = module.check_versions([{"name": "gamma", "version": "1.9",
                                      "constraint": ">=1.9.0"}])
    checks.append(("missing_segment_zero", missing.get("allowed") == ["gamma"]
                   and missing.get("allowed_count") == 1))
    empty = module.check_versions([])
    checks.append(("empty_input_zero", empty == {"allowed": [], "blocked": [],
                                                 "allowed_count": 0, "blocked_count": 0}))
    checks.append(("input_unchanged", json.dumps(data, sort_keys=True) == original))
except Exception as exc:
    checks.append(("slice_execution", False))
    error = type(exc).__name__ + ": " + str(exc)
else:
    error = ""
for name, passed in checks:
    suffix = "" if passed or not error else " - " + error
    print("[CHECK] %s %s%s" % ("PASS" if passed else "FAIL", name, suffix))
sys.exit(0 if checks and all(passed for _, passed in checks) else 1)
