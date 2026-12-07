import re

def _parse_version(version_str):
    parts = [int(p) for p in version_str.split('.')]
    while len(parts) < 3:
        parts.append(0)
    return parts[:3]

def _compare_versions(v1_parts, v2_parts):
    for a, b in zip(v1_parts, v2_parts):
        if a < b:
            return -1
        if a > b:
            return 1
    return 0

def _check_comparator(op, version_parts, constraint_version_str):
    constraint_parts = _parse_version(constraint_version_str)
    cmp_result = _compare_versions(version_parts, constraint_parts)
    if op == '>=':
        return cmp_result >= 0
    if op == '>':
        return cmp_result > 0
    if op == '<=':
        return cmp_result <= 0
    if op == '<':
        return cmp_result < 0
    if op == '==':
        return cmp_result == 0
    if op == '!=':
        return cmp_result != 0
    raise ValueError(f"Unsupported operator: {op}")

def _parse_constraint(constraint_str):
    # Split by commas, strip whitespace, and ignore empty parts
    parts = [part.strip() for part in constraint_str.split(',')]
    comparators = []
    for part in parts:
        if not part:
            continue
        # Match operator and version
        match = re.match(r'^(>=|<=|==|!=|>|<)\s*([0-9]+(?:\.[0-9]+){0,2})$', part)
        if not match:
            raise ValueError(f"Invalid constraint part: {part}")
        op = match.group(1)
        ver = match.group(2)
        comparators.append((op, ver, part))  # keep original string for reporting
    return comparators

def check_versions(items):
    allowed = []
    blocked = []
    for item in items:
        name = item['name']
        version_str = item['version']
        constraint_str = item['constraint']
        version_parts = _parse_version(version_str)
        comparators = _parse_constraint(constraint_str)
        failed = []
        for op, ver, original in comparators:
            # If a comparator fails, add it to failed
            if not _check_comparator(op, version_parts, ver):
                failed.append(original)
        if not failed:
            allowed.append(name)
        else:
            blocked.append({'name': name, 'failed': failed})
    return {
        'allowed': allowed,
        'blocked': blocked,
        'allowed_count': len(allowed),
        'blocked_count': len(blocked)
    }
