"""参考实现：插件安装请求门禁（派生切片 install-consent-gate-v1）。

规则来自父包 consent-default-deny 证据引文：默认拒绝流 + 无交互默认拒 + 同意绑哈希。
仅用于判分器可执行门槛。
"""
from __future__ import annotations

STATUSES = ("DENIED", "WAITING_USER", "OK")


def gate_install_requests(requests):
    counts = {status: 0 for status in STATUSES}
    results = []
    installable = []
    for request in requests:
        req_id = request["req_id"]
        if request["scan_critical"]:
            status, reason, no_override = "DENIED", (
                "scan found %s" % request["scan_critical"][0]), True
        elif not request["auto_yes"] and not request["has_tty"]:
            status, reason, no_override = "DENIED", "no TTY, default deny", False
        elif not request["auto_yes"]:
            status, reason, no_override = "WAITING_USER", "等待用户确认（人话清单）", False
        elif request["consented_before"] and request["consented_hash"] == request["current_hash"]:
            status, reason, no_override = "OK", "既往同意且内容哈希一致", False
        else:
            status, reason, no_override = "WAITING_USER", "同意记录缺失或哈希已变，需重新确认", False
        counts[status] += 1
        if status == "OK":
            installable.append(req_id)
        results.append({"req_id": req_id, "status": status,
                        "no_override": no_override, "reason": reason})
    return {"results": results, "counts": counts, "installable": installable}
