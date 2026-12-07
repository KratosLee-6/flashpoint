import importlib.util
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
checks = []
try:
    source = root / "signal_audit.py"
    spec = importlib.util.spec_from_file_location("slice_signal_audit", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    data = json.loads((root / "slice-signal-route-input.json").read_text(encoding="utf-8"))
    original = json.dumps(data, sort_keys=True)
    result = module.evaluate_events(data["events"])
    checks.append(("rankable_count", result.get("rankable_count") == 1))
    checks.append(("blocked_count", result.get("blocked_count") == 3))
    ranked = result.get("rankable_events") or []
    checks.append(("only_valid_verified_ranked", len(ranked) == 1 and ranked[0].get("pack_id") == "P1"))
    checks.append(("input_unchanged", json.dumps(data, sort_keys=True) == original))
    summary = result.get("audit_summary")
    checks.append(("audit_summary_present", isinstance(summary, (list, dict))))
except Exception as exc:
    checks.append(("slice_execution", False))
    error = type(exc).__name__ + ": " + str(exc)
else:
    error = ""
for name, passed in checks:
    suffix = "" if passed or not error else " - " + error
    print("[CHECK] %s %s%s" % ("PASS" if passed else "FAIL", name, suffix))
sys.exit(0 if checks and all(passed for _, passed in checks) else 1)
