import re
from typing import Any, Dict, List, Tuple


def _parse_version(version: str) -> List[int]:
    """Parse a dot-separated version string into a list of integers.

    Missing segments are treated as 0, so '1.9' becomes [1, 9, 0].
    """
    parts = version.split('.')
    if len(parts) > 3:
        raise ValueError(f"Version has more than 3 segments: {version!r}")
    # Pad with zeros up to 3 segments for consistent comparison
    parts += ['0'] * (3 - len(parts))
    try:
        return [int(p) for p in parts]
    except ValueError as exc:
        raise ValueError(f"Invalid version component in {version!r}") from exc


def _compare_versions(v1: List[int], v2: List[int]) -> int:
    """Return -1 if v1 < v2, 0 if equal, 1 if v1 > v2."""
    for a, b in zip(v1, v2):
        if a < b:
            return -1
        if a > b:
            return 1
    return 0


def _evaluate_constraint(version: List[int], constraint: str) -> bool:
    """Evaluate a single constraint expression against a parsed version."""
    # Split operator and version part
    match = re.match(r'^(>=|<=|==|!=|>|<)([0-9]+(?:\.[0-9]+){0,2})$', constraint.strip())
    if not match:
        raise ValueError(f"Invalid constraint: {constraint!r}")
    operator, version_str = match.groups()
    target = _parse_version(version_str)
    cmp_result = _compare_versions(version, target)

    if operator == '>=':
        return cmp_result >= 0
    if operator == '<=':
        return cmp_result <= 0
    if operator == '==':
        return cmp_result == 0
    if operator == '!=':
        return cmp_result != 0
    if operator == '>':
        return cmp_result > 0
    if operator == '<':
        return cmp_result < 0
    # Unreachable with the regex, but defensive
    raise ValueError(f"Unknown operator: {operator}")


def check_versions(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Check a list of items against version constraints.

    Each item is a dict with keys:
        name: str
        version: str (dot-separated, 1-3 segments)
        constraint: str (comma-separated list of comparators)

    Returns a dict with keys 'allowed', 'blocked', 'allowed_count',
    'blocked_count'.
    """
    if not items:
        return {
            'allowed': [],
            'blocked': [],
            'allowed_count': 0,
            'blocked_count': 0,
        }

    allowed: List[str] = []
    blocked: List[Dict[str, Any]] = []

    for item in items:
        name = item['name']
        version_str = item['version']
        constraint_str = item['constraint']

        parsed_version = _parse_version(version_str)

        # Split constraints by comma; strip spaces
        constraints = [c.strip() for c in constraint_str.split(',') if c.strip()]

        failed = []
        for c in constraints:
            try:
                ok = _evaluate_constraint(parsed_version, c)
            except ValueError:
                # If the constraint itself is invalid, treat as failed?
                # The contract doesn't specify invalid constraints, so we raise?
                # Better to include it in failed as it's not satisfied? To be safe,
                # we treat any error as constraint not satisfied and add to failed.
                ok = False
            if not ok:
                failed.append(c)

        if failed:
            blocked.append({'name': name, 'failed': failed})
        else:
            allowed.append(name)

    return {
        'allowed': allowed,
        'blocked': blocked,
        'allowed_count': len(allowed),
        'blocked_count': len(blocked),
    }
