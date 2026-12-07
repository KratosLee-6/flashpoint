import copy


def audit_deliveries(events):
    """
    对文本润色交付事件列表逐条定级并给出发布门禁。

    定级规则完全来自父包证据 SKILL.md 中的「六类信号分级」与
    「三条零成本规则」引文：

    - 合法标签集合：
        SELF_TEST, SAME_OWNER, REPEAT, UNVERIFIED, VERIFIED, AUDITED
    - 判定条件与优先级：
        规则①：terminal_id == owner（本终端自己跑自己）-> SELF_TEST
        规则③：installed[] 包含该包 -> REPEAT
        规则②：同一 owner 已有 VERIFIED -> SAME_OWNER
        通过真正验证（verify_passed 为真且 hash_matched 为真）
            -> VERIFIED，若再 spot_checked 则 -> AUDITED
        否则 -> UNVERIFIED

        优先级：规则① > 规则③ > 规则② > 验证/未验证。
        具体执行顺序：
            1. terminal_id == owner  -> SELF_TEST
            2. installed 包含包        -> REPEAT
            3. 同一 owner 已有 VERIFIED -> SAME_OWNER
            4. verify_passed 且 hash_matched:
                   spot_checked -> AUDITED
                   否则         -> VERIFIED
            5. 否则 -> UNVERIFIED

    - 能否发布（publishable）：
        只有 AUDITED 或 VERIFIED 可以发布；
        规则①/②/③ 以及 UNVERIFIED 均不可发布。

    参数
    ----
    events : list[dict]
        每个事件必须包含字段：
        delivery_id, writer, terminal_id, owner, installed(字符串列表),
        verify_passed(bool), hash_matched(bool), spot_checked(bool)

    返回
    ----
    dict
        {
            "results": [
                {
                    "delivery_id": str,
                    "level": 合法标签,
                    "rule_hit": 非空说明字符串,
                    "publishable": bool
                },
                ...
            ],
            "counts": {标签: 数量, ...}   # 包含全部六个标签
            "publishable": [delivery_id, ...]  # 按输入顺序，仅包含可发布的交付ID
        }
    """

    events_copy = copy.deepcopy(events)

    legal_labels = ["SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"]
    counts = {label: 0 for label in legal_labels}

    results = []
    publishable = []

    verified_owners = set()

    for event in events_copy:
        delivery_id = event["delivery_id"]
        terminal_id = event["terminal_id"]
        owner = event["owner"]
        installed = event.get("installed", [])
        verify_passed = event.get("verify_passed", False)
        hash_matched = event.get("hash_matched", False)
        spot_checked = event.get("spot_checked", False)

        level = None
        rule_hit = ""

        if terminal_id == owner:
            level = "SELF_TEST"
            rule_hit = (
                f"规则①触发：terminal_id={terminal_id!r} 与 owner={owner!r} 相同，"
                "本终端自己跑自己，权重为 0。"
            )
        elif any(installed):
            level = "REPEAT"
            rule_hit = (
                f"规则③触发：installed={installed!r} 非空，"
                "这台机器已经装过该包，不算信号。"
            )
        elif owner in verified_owners:
            level = "SAME_OWNER"
            rule_hit = (
                f"规则②触发：owner={owner!r} 此前已获得 VERIFIED 级信号，"
                "本次不算新独立用户。"
            )
        elif verify_passed and hash_matched:
            if spot_checked:
                level = "AUDITED"
                rule_hit = "通过完整验证且已抽查通过，达到 AUDITED 级。"
            else:
                level = "VERIFIED"
                rule_hit = "真装到机器 + verify 通过 + 哈希对上，达到 VERIFIED 级。"
        else:
            level = "UNVERIFIED"
            rule_hit = (
                "验证未充分完成（verify_passed 或 hash_matched 不满足），"
                "定为 UNVERIFIED，不能换钱。"
            )

        if level in ("VERIFIED", "AUDITED"):
            verified_owners.add(owner)

        is_publishable = level in ("VERIFIED", "AUDITED")

        counts[level] += 1

        results.append({
            "delivery_id": delivery_id,
            "level": level,
            "rule_hit": rule_hit,
            "publishable": is_publishable,
        })

        if is_publishable:
            publishable.append(delivery_id)

    return {
        "results": results,
        "counts": counts,
        "publishable": publishable,
    }
