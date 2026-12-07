import json

def _parse_version(version_str):
    """Parse version string into tuple of ints, pad with zeros to length 3."""
    parts = version_str.split('.')
    # Ensure at most 3 parts
    parts = parts[:3]
    # Convert to ints, handling invalid as 0
    nums = []
    for p in parts:
        try:
            nums.append(int(p))
        except ValueError:
            nums.append(0)
    # Pad with zeros to length 3
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)

def _compare_versions(v1, v2):
    """Compare two version tuples. Returns -1, 0, 1."""
    if v1 < v2:
        return -1
    elif v1 > v2:
        return 1
    else:
        return 0

def _check_comparator(op, cmp_ver, item_ver):
    """Check a single comparator. cmp_ver is tuple, item_ver is tuple."""
    c = _compare_versions(item_ver, cmp_ver)
    if op == '>=':
        return c >= 0
    elif op == '>':
        return c > 0
    elif op == '<=':
        return c <= 0
    elif op == '<':
        return c < 0
    elif op == '==':
        return c == 0
    elif op == '!=':
        return c != 0
    else:
        return False

def _parse_constraint(constraint_str):
    """Parse constraint string into list of (op, version_tuple, original_text)."""
    constraints = []
    # Split by comma
    parts = constraint_str.split(',')
    for part in parts:
        part = part.strip()
        if not part:
            continue
        # Find operator (>=, <=, ==, !=, >, <)
        op = None
        version_str = None
        # Check two-char ops first
        if part.startswith('>='):
            op = '>='
            version_str = part[2:].strip()
        elif part.startswith('<='):
            op = '<='
            version_str = part[2:].strip()
        elif part.startswith('=='):
            op = '=='
            version_str = part[2:].strip()
        elif part.startswith('!='):
            op = '!='
            version_str = part[2:].strip()
        elif part.startswith('>'):
            op = '>'
            version_str = part[1:].strip()
        elif part.startswith('<'):
            op = '<'
            version_str = part[1:].strip()
        else:
            # Invalid constraint, skip or treat as always false? We'll add as invalid
            # but per spec, only allowed comparators, so maybe skip? We'll treat as false.
            op = 'invalid'
            version_str = part
        if op != 'invalid':
            cmp_ver = _parse_version(version_str)
        else:
            cmp_ver = (0,0,0)  # dummy
        constraints.append((op, cmp_ver, part))
    return constraints

def check_versions(items):
    """
    Check versions against constraints.
    items: list of dicts with keys: name, version, constraint.
    Returns dict with allowed, blocked, allowed_count, blocked_count.
    """
    if not items:
        return {"allowed": [], "blocked": [], "allowed_count": 0, "blocked_count": 0}

    allowed = []
    blocked = []

    for item in items:
        name = item.get("name", "")
        version_str = item.get("version", "")
        constraint_str = item.get("constraint", "")
        item_ver = _parse_version(version_str)
        constraints = _parse_constraint(constraint_str)

        failed = []
        # For each constraint, check if satisfied
        for op, cmp_ver, orig in constraints:
            if op == 'invalid':
                # Invalid constraint, always fail
                failed.append(orig)
                continue
            if not _check_comparator(op, cmp_ver, item_ver):
                failed.append(orig)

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
