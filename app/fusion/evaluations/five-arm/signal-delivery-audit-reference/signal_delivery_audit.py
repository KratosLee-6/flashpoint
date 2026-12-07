"""参考实现：文本润色交付事件审计门禁（派生切片 signal-delivery-audit-v1）。

规则来自父包 anti-cheat-scoring 证据引文：六类信号分级 + 三条零成本规则。
仅用于判分器可执行门槛。
"""
from __future__ import annotations

LABELS = ("SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED")


def audit_deliveries(events):
    seen_verified_owners = set()
    counts = {label: 0 for label in LABELS}
    results = []
    publishable = []
    for event in events:
        delivery_id = event["delivery_id"]
        if event["terminal_id"] == event["owner"]:
            level, rule_hit = "SELF_TEST", "规则① 本终端自己跑自己"
        elif event["owner"] in seen_verified_owners:
            level, rule_hit = "SAME_OWNER", "规则② 同 owner 已有 VERIFIED"
        elif event["installed"]:
            level, rule_hit = "REPEAT", "规则③ 这台机器已经装过"
        elif event["verify_passed"] and event["hash_matched"]:
            if event["spot_checked"]:
                level, rule_hit = "AUDITED", "VERIFIED + 抽查通过"
            else:
                level, rule_hit = "VERIFIED", "验证通过（verify + 哈希）"
            seen_verified_owners.add(event["owner"])
        else:
            level, rule_hit = "UNVERIFIED", "未经过真验证"
        counts[level] += 1
        ok = level in ("VERIFIED", "AUDITED")
        if ok:
            publishable.append(delivery_id)
        results.append({"delivery_id": delivery_id, "level": level,
                        "rule_hit": rule_hit, "publishable": ok})
    return {"results": results, "counts": counts, "publishable": publishable}
