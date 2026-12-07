import copy
import importlib.util
import json
import pathlib
import sys

# manifest-consent-gate：人话行标注格式（[✓]/[✗] NOT/[!] NOT + UNVERIFIED）、
# 三态文案、12 字段合法集合、未知字段=风险、无同意默认拒绝——全部只冻结在
# 本判分器内（依据父包 A render_consent 证据引文与父包 B 12 字段表证据引文），
# spec/接口契约不携带任何父包知识（v2 先例纪律）。
LEGAL_FIELDS = {"fs:read", "fs:write", "net:out", "exec", "env:read", "env:write",
                "cred:read", "cred:write", "paths", "signals", "capabilities", "ui:show"}
MANIFEST = {
    "name": "demo-pack",
    "version": "1.0.0",
    "permissions": {
        "fs:read": ["$HOME/.config/demo/**"],
        "net:out": ["api.example.com"],
        "exec": ["python"],
        "cred:read": [],
        "env:read": ["DEMO_KEY"],
        "filesystem:read": ["$HOME/**"]
    },
    "claims_neg": ["read_ssh_keys", "spawn_shell"]
}
SCAN = {"verified_neg": {"read_ssh_keys": True}}
EXPECTED_UNKNOWN = ["filesystem:read"]

root = pathlib.Path(sys.argv[1])
checks = []
try:
    source = root / "manifest_consent_gate.py"
    spec = importlib.util.spec_from_file_location("slice_manifest_consent_gate", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    data = json.loads((root / "slice-manifest-consent-gate-input.json").read_text(encoding="utf-8"))
    manifest, scan = data["manifest"], data.get("scan")
    snapshot = json.dumps(manifest, sort_keys=True)
    manifest_copy = copy.deepcopy(manifest)

    result = module.render_install_consent(manifest, scan)
    lines = result.get("lines")
    checks.append(("schema_shape",
                   isinstance(lines, list) and lines
                   and all(isinstance(x, str) and x.strip() for x in lines)
                   and isinstance(result.get("decision"), str) and result.get("decision")
                   and isinstance(result.get("risk_fields"), list)))
    joined = "\n".join(lines) if isinstance(lines, list) else ""

    # 每个非空合法权限字段 → 一条 [✓] 正面行，且行的内容含该字段的值
    def positive(field):
        return any(("[✓]" in x) and any(str(v) in x for v in MANIFEST["permissions"][field])
                   for x in (lines or []))
    checks.append(("positive_lines",
                   all(positive(f) for f in ("fs:read", "net:out", "exec", "env:read"))))

    # 负面断言三态：scan 核验过的 claim → [✗] NOT … verified；
    # 未核验的 claim → [!] NOT … UNVERIFIED（文案逐字来自证据引文）
    checks.append(("negative_verified",
                   any(("[✗]" in x) and ("NOT" in x) and ("read_ssh_keys" in x.lower() or "ssh" in x.lower())
                       and ("verified" in x.lower()) for x in (lines or []))))
    checks.append(("negative_unverified",
                   any(("[!]" in x) and ("NOT" in x) and ("UNVERIFIED" in x)
                       and ("shell" in x.lower() or "spawn_shell" in x.lower()) for x in (lines or []))))

    # 未知字段（不在 12 字段合法集合内）→ 列入风险清单
    risks = result.get("risk_fields")
    checks.append(("unknown_field_flagged",
                   isinstance(risks, list) and all(u in risks for u in EXPECTED_UNKNOWN)))

    # 无扫描、无用户同意 → 默认拒绝安装
    result_noscan = module.render_install_consent(copy.deepcopy(manifest), None)
    checks.append(("default_deny",
                   isinstance(result_noscan, dict) and result_noscan.get("decision") == "deny"))

    checks.append(("input_unchanged",
                   json.dumps(manifest, sort_keys=True) == snapshot and manifest == manifest_copy))
except Exception as exc:
    checks.append(("slice_execution", False))
    error = type(exc).__name__ + ": " + str(exc)
else:
    error = ""
for name, passed in checks:
    suffix = "" if passed or not error else " - " + error
    print("[CHECK] %s %s%s" % ("PASS" if passed else "FAIL", name, suffix))
sys.exit(0 if checks and all(passed for _, passed in checks) else 1)
