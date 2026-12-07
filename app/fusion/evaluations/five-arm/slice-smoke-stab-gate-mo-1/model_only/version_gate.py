def _parse_version(version_str):
    parts = [int(p) for p in version_str.split('.')]
    while len(parts) < 3:
        parts.append(0)
    return parts

def _compare_versions(v1, v2):
    """Return negative if v1 < v2, zero if equal, positive if v1 > v2."""
    for a, b in zip(v1, v2):
        if a < b:
            return -1
        if a > b:
            return 1
    return 0

def _satisfies(version_parts, comparator):
    # comparator examples: ">=1.0", "<2.0", "==1.5", "!=1.0"
    op = comparator[:2]
    if op in ('>=', '<=', '!=', '=='):
        version_str = comparator[2:].strip()
    else:  # > or <
        op = comparator[:1]
        version_str = comparator[1:].strip()
    required_parts = _parse_version(version_str)
    comparison = _compare_versions(version_parts, required_parts)
    if op == '>=':
        return comparison >= 0
    if op == '>':
        return comparison > 0
    if op == '<=':
        return comparison <= 0
    if op == '<':
        return comparison < 0
    if op == '==':
        return comparison == 0
    if op == '!=':
        return comparison != 0
    return False

def check_versions(items):
    allowed = []
    blocked = []
    for item in items:
        name = item['name']
        version_str = item['version']
        constraint_str = item['constraint']
        version_parts = _parse_version(version_str)
        comparators = [c.strip() for c in constraint_str.split(',') if c.strip()]
        failed = []
        for comp in comparators:
            if not _satisfies(version_parts, comp):
                failed.append(comp)
        if failed:
            blocked.append({'name': name, 'failed': failed})
        else:
            allowed.append(name)
    return {
        'allowed': allowed,
        'blocked': blocked,
        'allowed_count': len(allowed),
        'blocked_count': len(blocked)
    }
