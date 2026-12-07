LEGAL = {"fs:read", "fs:write", "net:out", "exec", "env:read", "env:write", "cred:read", "cred:write", "paths", "signals", "capabilities", "ui:show"}
ORDER = ["none", "weak", "partial", "strong"]


def check_isolation(manifest, facts):
    # 等级量出来：报告等级只来自实测 probes，声明 claims 一律不采信
    probes = facts.get("probes", {})
    levels = [v for v in probes.values() if v in ORDER]
    # 取最弱，不是最强
    report_level = min(levels, key=lambda x: ORDER.index(x)) if levels else "none"

    warnings = []
    claims = manifest.get("claims", {})
    if claims.get("sandbox") and report_level != "strong":
        warnings.append("declared sandbox=true but measured isolation is %s - not silent downgrade" % report_level)
    for probe, level in probes.items():
        if level == "none":
            warnings.append("probe %s measured none: declared isolation unsupported on this platform" % probe)

    risks = [k for k in manifest.get("permissions", {}) if k not in LEGAL]

    note = ""
    if facts.get("platform") == "windows":
        note = "Windows caps at PROCESS_JAIL - this is not a sandbox; say so honestly"
    return {"report_level": report_level, "warnings": warnings,
            "risk_fields": risks, "platform_note": note}
