def check_versions(items):
    """
    Check version constraints for each item.

    Args:
        items: list of dicts with keys 'name', 'version', 'constraint'

    Returns:
        dict with allowed, blocked, allowed_count, blocked_count
    """
    allowed = []
    blocked = []

    for item in items:
        name = item['name']
        version = item['version']
        constraint = item['constraint']

        # Parse version components, pad with zeros
        version_parts = [int(x) for x in version.split('.')]
        while len(version_parts) < 3:
            version_parts.append(0)

        # Parse constraints
        constraints = [c.strip() for c in constraint.split(',') if c.strip()]
        failed_constraints = []

        for c in constraints:
            # Extract operator and target version
            # Supported operators: >=, <=, >, <, ==, !=
            # Find the operator (longest match)
            op = None
            target_str = None
            if c.startswith('>='):
                op = '>='
                target_str = c[2:].strip()
            elif c.startswith('<='):
                op = '<='
                target_str = c[2:].strip()
            elif c.startswith('=='):
                op = '=='
                target_str = c[2:].strip()
            elif c.startswith('!='):
                op = '!='
                target_str = c[2:].strip()
            elif c.startswith('>'):
                op = '>'
                target_str = c[1:].strip()
            elif c.startswith('<'):
                op = '<'
                target_str = c[1:].strip()
            else:
                # Invalid constraint, should not happen per input spec
                failed_constraints.append(c)
                continue

            # Parse target version
            target_parts = [int(x) for x in target_str.split('.')]
            while len(target_parts) < 3:
                target_parts.append(0)

            # Compare versions
            # Return -1 if version < target, 0 if equal, 1 if version > target
            cmp = 0
            for v, t in zip(version_parts, target_parts):
                if v < t:
                    cmp = -1
                    break
                elif v > t:
                    cmp = 1
                    break
            # If all equal, cmp remains 0

            satisfied = False
            if op == '>=':
                satisfied = cmp >= 0
            elif op == '<=':
                satisfied = cmp <= 0
            elif op == '>':
                satisfied = cmp > 0
            elif op == '<':
                satisfied = cmp < 0
            elif op == '==':
                satisfied = cmp == 0
            elif op == '!=':
                satisfied = cmp != 0
            else:
                satisfied = False

            if not satisfied:
                failed_constraints.append(c)

        if failed_constraints:
            blocked.append({'name': name, 'failed': failed_constraints})
        else:
            allowed.append(name)

    return {
        'allowed': allowed,
        'blocked': blocked,
        'allowed_count': len(allowed),
        'blocked_count': len(blocked)
    }
