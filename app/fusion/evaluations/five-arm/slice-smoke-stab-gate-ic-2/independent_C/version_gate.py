import json

def check_versions(items):
    """
    Evaluate version constraints for a list of component items.

    Each item is a dict with:
      - name: string
      - version: dotted integer version (1-3 segments), e.g. "1.9" or "2.0.1"
      - constraint: comma-separated list of comparators, e.g. ">=1.0,<2.0"

    Returns a dict:
      - allowed: list of names that satisfy all constraints, in input order
      - blocked: list of {"name": str, "failed": [unmet comparator strings]}
      - allowed_count, blocked_count: integers
    """
    if not items:
        return {
            "allowed": [],
            "blocked": [],
            "allowed_count": 0,
            "blocked_count": 0
        }

    allowed = []
    blocked = []

    for item in items:
        name = item["name"]
        version = item["version"]
        constraint_str = item["constraint"]

        # Parse version into tuple of ints, pad with zeros to length 3
        version_parts = list(map(int, version.split('.')))
        while len(version_parts) < 3:
            version_parts.append(0)
        version_tuple = tuple(version_parts)

        # Split constraint string by comma, trim whitespace, filter empty strings
        comparators = [c.strip() for c in constraint_str.split(',') if c.strip()]

        failed = []
        for comp in comparators:
            if not satisfies(version_tuple, comp):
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


def satisfies(version_tuple, comparator):
    """
    Check if version_tuple satisfies a single comparator string.
    Supported operators: >=, >, <=, <, ==, !=
    The comparator string is like ">=1.0" or "<2.0.1".
    """
    # Find the operator (longest match first)
    for op in ['>=', '<=', '==', '!=', '>', '<']:
        if comparator.startswith(op):
            # Extract version string after operator
            target_str = comparator[len(op):].strip()
            break
    else:
        raise ValueError(f"Invalid comparator: {comparator}")

    # Parse target version into tuple of ints, pad to length 3
    target_parts = list(map(int, target_str.split('.')))
    while len(target_parts) < 3:
        target_parts.append(0)
    target_tuple = tuple(target_parts)

    # Compare tuples lexicographically (Python tuples compare naturally)
    if op == '>=':
        return version_tuple >= target_tuple
    elif op == '>':
        return version_tuple > target_tuple
    elif op == '<=':
        return version_tuple <= target_tuple
    elif op == '<':
        return version_tuple < target_tuple
    elif op == '==':
        return version_tuple == target_tuple
    elif op == '!=':
        return version_tuple != target_tuple

    return False
