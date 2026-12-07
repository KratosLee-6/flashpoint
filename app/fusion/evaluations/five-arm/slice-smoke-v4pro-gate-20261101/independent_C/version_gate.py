import re

def parse_version(version_str):
    """
    Parse a version string into a tuple of integers.
    Missing segments are treated as 0, so "1.9" becomes (1, 9, 0).
    """
    parts = version_str.strip().split('.')
    # Pad or truncate to 3 segments
    parts = parts[:3]
    while len(parts) < 3:
        parts.append('0')
    return tuple(int(p) for p in parts)

def compare_versions(v1, v2):
    """
    Compare two version tuples.
    Returns -1 if v1 < v2, 0 if equal, 1 if v1 > v2.
    """
    for a, b in zip(v1, v2):
        if a < b:
            return -1
        elif a > b:
            return 1
    return 0

def check_version_against_constraint(version_tuple, constraint_str):
    """
    Check if the version satisfies a single constraint string.
    Supports: >=, >, <=, <, ==, !=
    Returns True if satisfied, False otherwise.
    """
    # Regex to split operator and version
    match = re.match(r'^(>=|<=|==|!=|>|<)\s*(.+)$', constraint_str.strip())
    if not match:
        raise ValueError(f"Invalid constraint: {constraint_str}")
    op = match.group(1)
    target_str = match.group(2).strip()
    target_tuple = parse_version(target_str)
    cmp_result = compare_versions(version_tuple, target_tuple)
    if op == '>=':
        return cmp_result >= 0
    elif op == '<=':
        return cmp_result <= 0
    elif op == '>':
        return cmp_result > 0
    elif op == '<':
        return cmp_result < 0
    elif op == '==':
        return cmp_result == 0
    elif op == '!=':
        return cmp_result != 0
    else:
        raise ValueError(f"Unknown operator: {op}")

def check_versions(items):
    """
    Check each item's version against its constraints.
    Returns a dictionary with allowed, blocked, allowed_count, blocked_count.
    """
    allowed = []
    blocked = []
    for item in items:
        name = item['name']
        version_str = item['version']
        constraint_str = item['constraint']
        version_tuple = parse_version(version_str)
        # Split constraints by comma
        constraints = [c.strip() for c in constraint_str.split(',') if c.strip()]
        failed = []
        for con in constraints:
            # We keep the original constraint string for reporting
            if not check_version_against_constraint(version_tuple, con):
                failed.append(con)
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