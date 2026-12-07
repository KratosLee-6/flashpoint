import copy


def _parse_version(version_str):
    """将点分版本字符串解析为整数元组，缺段补0，最长3段"""
    parts = version_str.strip().split('.')
    # 过滤空字符串（例如 '1..2' 之类）
    parts = [p for p in parts if p != '']
    if not parts:
        return (0, 0, 0)
    # 转换为整数，非法则抛错
    ints = [int(p) for p in parts]
    # 截取最多3段
    ints = ints[:3]
    # 补齐到3段
    while len(ints) < 3:
        ints.append(0)
    return tuple(ints)


def _compare_versions(ver1, ver2):
    """比较两个已解析的版本元组，返回 -1,0,1"""
    # 若长度不同，短者补0进行比较
    max_len = max(len(ver1), len(ver2))
    v1 = list(ver1) + [0] * (max_len - len(ver1))
    v2 = list(ver2) + [0] * (max_len - len(ver2))
    for a, b in zip(v1, v2):
        if a < b:
            return -1
        elif a > b:
            return 1
    return 0


def _is_constraint_satisfied(version_parsed, comparator_str):
    """判断单个比较器是否满足"""
    comp = comparator_str.strip()
    operators = ['>=', '<=', '!=', '==', '>', '<']
    op = None
    ver_str = None
    for oper in operators:
        if comp.startswith(oper):
            op = oper
            ver_str = comp[len(oper):].strip()
            break
    if op is None:
        raise ValueError(f"Invalid comparator: {comparator_str}")
    target_parsed = _parse_version(ver_str)
    cmp_result = _compare_versions(version_parsed, target_parsed)
    if op == '>=':
        return cmp_result >= 0
    elif op == '>':
        return cmp_result > 0
    elif op == '<=':
        return cmp_result <= 0
    elif op == '<':
        return cmp_result < 0
    elif op == '==':
        return cmp_result == 0
    elif op == '!=':
        return cmp_result != 0
    else:
        raise ValueError(f"Unsupported operator: {op}")


def check_versions(items):
    """
    检查版本约束，返回结果字典。
    输入：items 是 JSON 对象列表，每项含 name, version, constraint。
    输出：dict，包含 allowed, blocked, allowed_count, blocked_count。
    """
    items_copy = copy.deepcopy(items)
    allowed = []
    blocked = []
    for item in items_copy:
        name = item['name']
        version_str = item['version']
        constraint_str = item['constraint']
        version_parsed = _parse_version(version_str)
        comparators = [c.strip() for c in constraint_str.split(',') if c.strip()]
        failed = []
        for comp in comparators:
            if not _is_constraint_satisfied(version_parsed, comp):
                failed.append(comp)
        if failed:
            blocked.append({"name": name, "failed": failed})
        else:
            allowed.append(name)
    return {
        "allowed": allowed,
        "blocked": blocked,
        "allowed_count": len(allowed),
        "blocked_count": len(blocked)
    }
