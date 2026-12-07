import re

def check_versions(items):
    """
    Check version constraints for each item.

    items: list of dict with keys 'name' (str), 'version' (str, dot-separated
           integers, 1-3 segments), 'constraint' (str, comma-separated list
           of comparators like '>=1.0,<2.0').

    Returns dict with keys:
        'allowed': list of names in input order,
        'blocked': list of {'name': str, 'failed': [comparator strings]},
        'allowed_count': int,
        'blocked_count': int.
    """
    result = {
        "allowed": [],
        "blocked": [],
        "allowed_count": 0,
        "blocked_count": 0,
    }

    if not items:
        return result

    # Parse each comparator into (operator, reference version tuple)
    # We support >=, >, <=, <, ==, !=
    # Constraint string is comma-separated comparators. We'll split on comma,
    # then strip whitespace.

    def parse_version(version_str):
        """Parse a dot-separated version string into a tuple of ints, padded with zeros to length 3."""
        parts = version_str.strip().split('.')
        # Ensure each part is integer; strip spaces just in case
        int_parts = [int(p.strip()) for p in parts]
        # Pad to 3 segments
        while len(int_parts) < 3:
            int_parts.append(0)
        return tuple(int_parts[:3])  # ensure exactly 3

    def compare_versions(v1, v2):
        """Compare two version tuples. Return -1, 0, 1."""
        for a, b in zip(v1, v2):
            if a < b:
                return -1
            if a > b:
                return 1
        return 0

    for item in items:
        name = item["name"]
        version_str = item["version"]
        constraint_str = item["constraint"]

        # Parse version
        try:
            version_tuple = parse_version(version_str)
        except (ValueError, IndexError):
            # If version is malformed, treat as blocked with all constraints failed
            # But according to problem, versions are well-formed. Still handle gracefully.
            # We'll collect all comparators as failed.
            comparators = [c.strip() for c in constraint_str.split(',') if c.strip()]
            result["blocked"].append({"name": name, "failed": comparators})
            result["blocked_count"] += 1
            continue

        # Split constraints
        comparators = [c.strip() for c in constraint_str.split(',') if c.strip()]
        failed = []
        for comp in comparators:
            # Parse operator and version from comparator string like '>=1.0'
            # Operator can be >=, >, <=, <, ==, !=
            match = re.match(r'^(>=|>|<=|<=|<|==|!=)\s*(.+)$', comp)
            if not match:
                # Malformed comparator: treat as failed
                failed.append(comp)
                continue
            op = match.group(1)
            ref_version_str = match.group(2).strip()
            try:
                ref_tuple = parse_version(ref_version_str)
            except (ValueError, IndexError):
                failed.append(comp)
                continue

            cmp_result = compare_versions(version_tuple, ref_tuple)

            satisfied = False
            if op == '>=':
                satisfied = cmp_result >= 0
            elif op == '>':
                satisfied = cmp_result > 0
            elif op == '<=':
                satisfied = cmp_result <= 0
            elif op == '<':
                satisfied = cmp_result < 0
            elif op == '==':
                satisfied = cmp_result == 0
            elif op == '!=':
                satisfied = cmp_result != 0
            else:
                # Unknown operator
                failed.append(comp)
                continue

            if not satisfied:
                failed.append(comp)

        if failed:
            result["blocked"].append({"name": name, "failed": failed})
            result["blocked_count"] += 1
        else:
            result["allowed"].append(name)
            result["allowed_count"] += 1

    return result