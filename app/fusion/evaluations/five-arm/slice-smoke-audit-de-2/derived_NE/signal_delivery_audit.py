import json

# 证据引文定义的合法定级标签
LEVELS = [
    "SELF_TEST",
    "SAME_OWNER",
    "REPEAT",
    "UNVERIFIED",
    "VERIFIED",
    "AUDITED",
]

# 根据证据引文，可影响排序权重的级别（即 publishable）
PUBLISHABLE_LEVELS = {"VERIFIED", "AUDITED"}

# 零成本一票否决规则
# 规则①：terminal_id == owner == 这次执行 -> SELF_TEST
# 规则②：同 owner 已有 VERIFIED -> SAME_OWNER
# 规则③：installed 里有这个包 -> REPEAT
# 这些规则优先于验证分级。


def audit_deliveries(events):
    """
    对一批文本润色交付事件逐条定级并给出发布门禁。

    事件字段：
        delivery_id (str)
        writer (str)
        terminal_id (str)
        owner (str)
        installed (list[str])
        verify_passed (bool)
        hash_matched (bool)
        spot_checked (bool)

    返回：
        dict with keys:
            results: list of dicts, each {
                "delivery_id": str,
                "level": 合法定级标签,
                "rule_hit": 非空说明,
                "publishable": bool
            }
            counts: dict, 键为全部合法定级标签，值为数量
            publishable: list of delivery_id 按输入顺序
    """
    if not events:
        return {"results": [], "counts": {}, "publishable": []}

    # 初始化 counts，所有级别为 0
    counts = {level: 0 for level in LEVELS}

    results = []
    publishable = []

    # 用于规则②：记录已出现 VERIFIED 的 owner
    verified_owners = set()

    for ev in events:
        delivery_id = ev.get("delivery_id", "")
        owner = ev.get("owner", "")
        installed = ev.get("installed", [])
        verify_passed = ev.get("verify_passed", False)
        hash_matched = ev.get("hash_matched", False)
        spot_checked = ev.get("spot_checked", False)
        terminal_id = ev.get("terminal_id", "")

        level = None
        rule_hit = ""

        # 应用零成本一票否决规则（优先级顺序：规则① > 规则② > 规则③）
        if terminal_id == owner:
            level = "SELF_TEST"
            rule_hit = "规则①：本终端自己跑自己 (terminal_id == owner)"
        elif owner in verified_owners:
            level = "SAME_OWNER"
            rule_hit = "规则②：同 owner 多台机器（已有 VERIFIED）"
        elif installed:
            # 规则③：installed 里有这个包（这里假设包名即 delivery_id？但更稳妥的是判断 installed 列表非空）
            # 证据引文说 "installed[] 里有这个包"，我们假设若 installed 列表非空即触发
            level = "REPEAT"
            rule_hit = "规则③：这台机器已经装过 (installed 非空)"
        else:
            # 未被一票否决，进入验证分级
            # 基础验证条件：hash_matched 必须为真，且 verify_passed 为真
            if not hash_matched:
                # 哈希不匹配 = 未经过真验证，无论 verify_passed 是否为真
                level = "UNVERIFIED"
                rule_hit = "哈希不匹配，未经过真验证"
            elif not verify_passed:
                level = "UNVERIFIED"
                rule_hit = "verify_passed 为假，未通过验证"
            else:
                # 基础验证通过：hash_matched=True, verify_passed=True
                # 判断是否抽查通过
                if spot_checked:
                    level = "AUDITED"
                    rule_hit = "基础验证通过且抽查通过"
                else:
                    level = "VERIFIED"
                    rule_hit = "基础验证通过但未抽查"
                # 记录该 owner 已有 VERIFIED（或 AUDITED，但规则②只针对 VERIFIED？）
                # 注意：规则②是“同 owner 已有 VERIFIED”，AUDITED 不算吗？
                # 证据引文明确写“同 owner 已有 VERIFIED”，所以只有 VERIFIED 才触发。
                # 因此，在判定为 VERIFIED 时才加入 verified_owners。
                if level == "VERIFIED":
                    verified_owners.add(owner)

        # 确保 level 是合法标签
        if level not in LEVELS:
            # 不应该发生，但防御性编程：默认为 UNVERIFIED
            level = "UNVERIFIED"
            rule_hit = rule_hit or "未知情况，默认 UNVERIFIED"

        counts[level] += 1
        is_publishable = level in PUBLISHABLE_LEVELS
        if is_publishable:
            publishable.append(delivery_id)

        results.append({
            "delivery_id": delivery_id,
            "level": level,
            "rule_hit": rule_hit,
            "publishable": is_publishable,
        })

    return {
        "results": results,
        "counts": counts,
        "publishable": publishable,
    }
