def report_isolation(level_order, reports):
    # 从证据引文提取的纪律：
    # 1. 每步等级：probed=True 时 measured_level 必须存在且非空，否则取回退等级 "unknown"；
    #    probed=False 时取回退等级 "unknown"。
    # 2. 每份报告的总体等级：取所有步骤等级强度的最小值对应的等级词；
    #    若存在任何步骤等级未知，则总体为 "unknown"。
    # 3. 平台差异：
    #    - linux：允许的最高等级为 "high"；若计算出的总体等级高于 "high"（即强度大于 high），
    #      则降级为 "high"，且必须设置 downgraded=True，并给出明示措辞。
    #    - windows：允许的最高等级为 "medium"；若计算出的总体等级强度大于 "medium"，
    #      则降级为 "medium"，且必须设置 downgraded=True，并给出明示措辞。
    #    若总体等级本身为 "unknown" 或已经符合上限，则 downgraded=False，honest_note 为 ""。
    # 4. 降级明示措辞必须包含关键短语 "downgraded due to platform policy"。

    # 构建强度比较字典（仅作比较，不输出）
    # 假设 level_order 是 {'low':0, 'medium':1, 'high':2, ...} 之类
    # 强度值越小等级越低，越大越高。

    # 回退等级未知时强度视为 -1（最低）
    UNKNOWN_STRENGTH = -1
    results = []
    counts = {}

    for report in reports:
        rep_id = report['rep_id']
        platform = report['platform'].lower()
        steps = report['steps']

        # 计算每步等级及其强度
        step_strengths = []
        for step in steps:
            if step.get('probed', False):
                measured = step.get('measured_level')
                if measured in level_order:
                    strength = level_order[measured]
                else:
                    strength = UNKNOWN_STRENGTH
            else:
                strength = UNKNOWN_STRENGTH
            step_strengths.append(strength)

        # 总体等级：取最小强度
        if not step_strengths:
            overall = 'unknown'
        else:
            min_strength = min(step_strengths)
            if min_strength == UNKNOWN_STRENGTH:
                overall = 'unknown'
            else:
                # 找到强度等于 min_strength 的等级词
                overall = next(word for word, val in level_order.items() if val == min_strength)

        downgraded = False
        honest_note = ''

        # 平台上限检查
        # 根据注释：linux 上限为 high，windows 上限为 medium
        platform_cap = {'linux': 'high', 'windows': 'medium'}.get(platform)
        if platform_cap is not None and overall != 'unknown':
            cap_strength = level_order.get(platform_cap)
            overall_strength = level_order.get(overall)
            if cap_strength is not None and overall_strength is not None and overall_strength > cap_strength:
                # 降级
                overall = platform_cap
                downgraded = True
                honest_note = 'downgraded due to platform policy'

        results.append({
            'rep_id': rep_id,
            'overall': overall,
            'downgraded': downgraded,
            'honest_note': honest_note
        })

        counts[overall] = counts.get(overall, 0) + 1

    return {
        'results': results,
        'counts': counts
    }
