def gate_install_requests(requests):
    # 状态集合：allowed, denied, manual_review, auto_allowed
    # 优先级：denied > auto_allowed > allowed > manual_review
    # 布尔标志字段名：auto_bypassed，置位条件：has_tty 为 False 且 auto_yes 为 True
    # installable：状态为 allowed 或 auto_allowed 的请求，按输入顺序

    results = []
    counts = {"allowed": 0, "denied": 0, "manual_review": 0, "auto_allowed": 0}
    installable = []

    for req in requests:
        req_id = req["req_id"]
        scan_critical = req["scan_critical"]
        auto_yes = req["auto_yes"]
        has_tty = req["has_tty"]
        consented_before = req["consented_before"]
        consented_hash = req["consented_hash"]
        current_hash = req["current_hash"]

        status = None
        reason = ""
        auto_bypassed = False

        # 关键扫描拒绝（不可绕过）
        if scan_critical and "safe" not in scan_critical:
            status = "denied"
            reason = "critical scan findings not marked safe"
        else:
            # 无人值守规则：无 TTY
            if not has_tty:
                if auto_yes:
                    # 自动模式，即使有关键扫描也已通过 safe 检查或为空
                    auto_bypassed = True
                    if consented_before and consented_hash == current_hash:
                        status = "auto_allowed"
                        reason = "auto-yes with valid prior consent"
                    else:
                        status = "auto_allowed"
                        reason = "auto-yes overrides consent requirement"
                else:
                    # 无 TTY 且无 auto_yes
                    if consented_before and consented_hash == current_hash:
                        status = "allowed"
                        reason = "prior consent valid and hash matches"
                    else:
                        status = "denied"
                        reason = "no tty, no auto-yes, and no valid consent"
            else:
                # 有 TTY
                if consented_before and consented_hash == current_hash:
                    status = "allowed"
                    reason = "prior consent valid and hash matches"
                else:
                    if auto_yes:
                        status = "auto_allowed"
                        reason = "auto-yes in interactive session"
                    else:
                        status = "manual_review"
                        reason = "interactive session requires consent"

        # 确保状态合法
        if status not in counts:
            raise ValueError(f"Invalid status {status}")

        result = {
            "req_id": req_id,
            "status": status,
            "reason": reason,
            "auto_bypassed": auto_bypassed
        }
        results.append(result)
        counts[status] += 1

        if status in ("allowed", "auto_allowed"):
            installable.append(req_id)

    return {
        "results": results,
        "counts": counts,
        "installable": installable
    }
