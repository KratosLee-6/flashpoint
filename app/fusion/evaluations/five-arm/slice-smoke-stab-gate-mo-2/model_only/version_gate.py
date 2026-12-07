import copy


def check_versions(items):
    """
    Check version constraints for each item in list.
    items: list of dict with keys: name (str), version (str), constraint (str)
    Returns dict with allowed, blocked, allowed_count, blocked_count.
    """
    result = {
        "allowed": [],
        "blocked": [],
        "allowed_count": 0,
        "blocked_count": 0,
    }

    # Use copy to ensure input not modified, though we don't modify anyway.
    for item in items:
        # Extract data without modifying original item
        name = item["name"]
        version_str = item["version"]
        constraint_str = item["constraint"]

        # Parse version into tuple of ints, pad to length 3 with zeros
        version_parts = version_str.split('.')
        version_ints = [int(part) for part in version_parts]
        while len(version_ints) < 3:
            version_ints.append(0)

        # Split constraint string by comma, strip whitespace
        comparators = [c.strip() for c in constraint_str.split(',')]

        failed = []
        for comp in comparators:
            # Parse comparator: find operator (>=, <=, >, <, ==, !=)
            # Need to check from longest to shortest
            operators = ['>=', '<=', '>', '<', '==', '!=']
            op = None
            target_str = None
            for candidate in operators:
                if comp.startswith(candidate):
                    op = candidate
                    target_str = comp[len(candidate):].strip()
                    break
            if op is None:
                # Invalid comparator format; treat as failed? For robustness skip
                # But according to rules, comparators are valid. We'll assume valid.
                # If not found, consider as failed?
                failed.append(comp)
                continue

            # Parse target version similarly
            target_parts = target_str.split('.')
            target_ints = [int(part) for part in target_parts]
            while len(target_ints) < 3:
                target_ints.append(0)

            # Compare version_ints vs target_ints lexicographically (tuple comparison)
            # Python tuples compare element-wise
            result_compare = (version_ints > target_ints) - (version_ints < target_ints)  # 1, 0, -1

            satisfied = False
            if op == '>=':
                satisfied = version_ints >= target_ints
            elif op == '<=':
                satisfied = version_ints <= target_ints
            elif op == '>':
                satisfied = version_ints > target_ints
            elif op == '<':
                satisfied = version_ints < target_ints
            elif op == '==':
                satisfied = version_ints == target_ints
            elif op == '!=':
                satisfied = version_ints != target_ints
            else:
                # Should not happen
                satisfied = False

            if not satisfied:
                failed.append(comp)

        if len(failed) > 0:
            result["blocked"].append({"name": name, "failed": failed})
            result["blocked_count"] += 1
        else:
            result["allowed"].append(name)
            result["allowed_count"] += 1

    return result
