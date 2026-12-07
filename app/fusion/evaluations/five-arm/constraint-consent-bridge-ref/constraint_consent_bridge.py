"""constraint_consent_bridge 参照实现（照父包证据引文手写，仅用于判分器双向
验证与可执行门槛，不进跑批）。规则来源：
- A 引文：g 为 ""/"."/ ".."/"/" → 非法 glob；含 "**" 时必须以 "/**" 或 "/**/*"
  结尾，否则非法
- B 引文：scan.critical 非空 → status=DENIED 且 no_override=True；
  claims_neg 已核验 → "[✗] NOT … (verified by static scan)"，
  未核验 → "[!] NOT … (UNVERIFIED — your call)"
"""


def bridge_consent(manifest, scan):
    errors = []
    for g in (manifest.get("permissions", {}).get("fs:read") or []):
        if not g or g in (".", "..", "/"):
            errors.append("非法 glob：%r" % g)
        if "**" in g and not (g.endswith("/**") or g.endswith("/**/*")):
            errors.append("双星必须配 / 目录边界：%s" % g)

    scan = scan or {}
    lines = []
    for claim in manifest.get("claims_neg", []):
        if (scan.get("verified_neg") or {}).get(claim):
            lines.append("  [✗] NOT %s (verified by static scan)" % claim)
        else:
            lines.append("  [!] NOT %s (UNVERIFIED — your call)" % claim)

    if scan.get("critical"):
        return {"errors": errors, "lines": lines, "status": "DENIED",
                "no_override": True}
    status = "DENIED" if errors else "AWAIT_CONSENT"
    return {"errors": errors, "lines": lines, "status": status,
            "no_override": False}
