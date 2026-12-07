import importlib.util
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
checks = []
try:
    source = root / "booking_merge.py"
    spec = importlib.util.spec_from_file_location("slice_booking_merge", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    data = json.loads((root / "slice-independent-c-input.json").read_text(encoding="utf-8"))
    original = json.dumps(data, sort_keys=True)
    result = module.merge_bookings(data["bookings"])
    merged = result.get("merged")
    expected = [{"start_min": 120, "end_min": 260},
                {"start_min": 540, "end_min": 660},
                {"start_min": 720, "end_min": 840}]
    checks.append(("merged_count", result.get("merged_count") == 3))
    checks.append(("busy_minutes", result.get("busy_minutes") == 380))
    checks.append(("idle_minutes", result.get("idle_minutes") == 340))
    checks.append(("merged_blocks_exact", merged == expected))
    checks.append(("merged_sorted", isinstance(merged, list) and all(
        isinstance(b, dict) and b.get("start_min", 0) <= b.get("end_min", 0) for b in merged)
        and [b["start_min"] for b in merged] == sorted(b["start_min"] for b in merged)))
    empty = module.merge_bookings([])
    checks.append(("empty_input_zero", empty == {"merged_count": 0, "busy_minutes": 0,
                                                 "idle_minutes": 0, "merged": []}))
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
