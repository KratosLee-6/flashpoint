import re
from typing import List, Dict, Any

def parse_version(version_str: str) -> List[int]:
    parts = version_str.split('.')
    # Ensure at least one part
    if not parts:
        return [0]
    # Fill missing parts with 0 up to 3 segments
    while len(parts) < 3:
        parts.append('0')
    # Only take first three parts if more than three
    parts = parts[:3]
    # Convert to ints, if any part invalid, treat as 0
    result = []
    for p in parts:
        if p.isdigit():
            result.append(int(p))
        else:
            result.append(0)
    return result

def compare_versions(v1: List[int], v2: List[int]) -> int:
    """Return -1 if v1 < v2, 0 if equal, 1 if v1 > v2"""
    for a, b in zip(v1, v2):
        if a < b:
            return -1
        if a > b:
            return 1
    return 0

def evaluate_constraint(version_str: str, constraint: str) -> bool:
    """Evaluate a single constraint like >=1.0,<2.0 etc."""
    # Constraint string example: ">=1.0" or ">1.0,<2.0" but here we evaluate a single comparator
    # We receive a single comparator string, e.g., ">=1.0"
    # Find operator: >=, <=, !=, ==, >, <
    op_match = re.match(r'^(>=|<=|!=|==|>|<)(.*)$', constraint)
    if not op_match:
        # Invalid comparator, treat as false
        return False
    op = op_match.group(1)
    ver_str = op_match.group(2).strip()
    # Parse version
    ver_parts = parse_version(ver_str)
    cur_parts = parse_version(version_str)
    cmp_result = compare_versions(cur_parts, ver_parts)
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
        return False

def check_versions(items):
    """
    Check each item's version against its constraint.
    items: list of dicts with 'name', 'version', 'constraint' (comma-separated comparators).
    Returns dict with allowed, blocked, allowed_count, blocked_count.
    """
    allowed = []
    blocked = []
    for item in items:
        name = item.get('name', '')
        version = item.get('version', '0')
        constraint_str = item.get('constraint', '')
        # Split constraints by comma, strip whitespace
        constraints = [c.strip() for c in constraint_str.split(',') if c.strip()]
        failed = []
        for cons in constraints:
            if not evaluate_constraint(version, cons):
                failed.append(cons)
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