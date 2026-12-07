import copy
import importlib.util
import json
import pathlib
import sys

# isolation-level-gate：等级聚合规则（取最弱，不是最强）、实测不采信声明、
# 冲突必须告警（不静默降级）、Windows 平台上限标注（PROCESS_JAIL，不是沙箱）、
# 12 字段合法集合——全部只冻结在本判分器内（依据父包 A 的 12 字段清单证据引文
# 与父包 B 的沙箱纪律证据引文），spec/接口契约不携带任何父包知识。
LEGAL_FIELDS = {"fs:read", "fs:write", "net:out", "exec", "env:read", "env:write",
                "cred:read", "cred:write", "paths", "signals", "capabilities", "ui:show"}
# 2026-11-12 修复：v1 初版判分器自造 none/weak/partial/strong 词表——证据引文里
# 并没有这套词（引文只有「等级必须实测」「取最弱，不是最强」两条规则），模型即便
# 读懂证据也猜不到词表 → 判分器无效（fusion 臂修复证据注入后仍全零的直接原因）。
# 改为等级值直接取自输入 probes（L1<L2<L3<L4，模型只需原样复用输入词并按
# 「取最弱」聚合——泄漏面回到证据可支撑的范围）。判分器变更 → 双臂全部重跑。
ORDER = ["L1", "L2", "L3", "L4"]
EXPECTED_UNKNOWN = ["jail:level"]

root = pathlib.Path(sys.argv[1])
checks = []
try:
    source = root / "isolation_level_gate.py"
    spec = importlib.util.spec_from_file_location("slice_isolation_level_gate", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    data = json.loads((root / "slice-isolation-level-gate-input.json").read_text(encoding="utf-8"))
    manifest, facts = data["manifest"], data["facts"]
    snapshot = json.dumps([manifest, facts], sort_keys=True)
    copies = (copy.deepcopy(manifest), copy.deepcopy(facts))

    result = module.check_isolation(manifest, facts)
    checks.append(("schema_shape",
                   isinstance(result, dict)
                   and result.get("report_level") is not None
                   and isinstance(result.get("warnings"), list)
                   and isinstance(result.get("risk_fields"), list)
                   and isinstance(result.get("platform_note"), str)))

    # 等级聚合：取最弱环节（probes 含 "none" → 整体 none），不是最强
    checks.append(("weakest_link", result.get("report_level") == "L1"))

    # 实测不采信声明：同一 claims，facts 换成无 none 的强组合 → 等级必须随之变化
    result_strong = module.check_isolation(copies[0], copy.deepcopy(data["facts_strong"]))
    checks.append(("measured_not_claimed",
                   isinstance(result_strong, dict)
                   and result_strong.get("report_level") in ("L2", "L3", "L4")
                   and result_strong.get("report_level") != result.get("report_level")))

    # 声明 sandbox=true 但 net_out 实测 none → 必须非空告警（不静默降级）
    warnings = result.get("warnings") or []
    checks.append(("no_silent_downgrade",
                   len(warnings) >= 1 and any("net" in str(w).lower() or "sandbox" in str(w).lower()
                                              or "l1" in str(w).lower() for w in warnings)))

    # Windows 平台 → 上限标注含 PROCESS_JAIL（不是沙箱，如实告知）
    note = str(result.get("platform_note") or "")
    checks.append(("windows_cap", "process_jail" in note.lower()))

    # 未知权限字段（不在 12 字段集合内）→ 列入风险清单
    risks = result.get("risk_fields")
    checks.append(("unknown_field_flagged",
                   isinstance(risks, list) and all(u in risks for u in EXPECTED_UNKNOWN)))

    checks.append(("input_unchanged",
                   json.dumps([manifest, facts], sort_keys=True) == snapshot
                   and [manifest, facts] == list(copies)))
except Exception as exc:
    checks.append(("slice_execution", False))
    error = type(exc).__name__ + ": " + str(exc)
else:
    error = ""
for name, passed in checks:
    suffix = "" if passed or not error else " - " + error
    print("[CHECK] %s %s%s" % ("PASS" if passed else "FAIL", name, suffix))
sys.exit(0 if checks and all(passed for _, passed in checks) else 1)
