import json
import re


def parse_version(version_str):
    """Parse a dotted version string into a list of integers, padding with zeros to length 3."""
    parts = version_str.split('.')
    # Ensure exactly 3 parts by padding
    while len(parts) < 3:
        parts.append('0')
    # Truncate to 3 parts if more are given
    parts = parts[:3]
    try:
        return [int(p) for p in parts]
    except ValueError:
        # If non-integer, return zeros (shouldn't happen per spec)
        return [0, 0, 0]


def compare_versions(v1, v2):
    """Compare two parsed version lists. Return -1, 0, or 1."""
    for a, b in zip(v1, v2):
        if a < b:
            return -1
        if a > b:
            return 1
    return 0


def parse_constraint(constraint_str):
    """Parse a constraint string into a list of (operator, version_str) tuples."""
    # Remove spaces
    s = constraint_str.replace(' ', '')
    # Split by comma
    parts = s.split(',')
    constraints = []
    for part in parts:
        if not part:
            continue
        # Find operator (longest first)
        operators = ['>=', '<=', '!=', '==', '>', '<']
        found = None
        for op in operators:
            if part.startswith(op):
                found = op
                break
        if found is None:
            # Invalid operator, treat as no match (or skip)
            continue
        version_str = part[len(found):]
        constraints.append((found, version_str))
    return constraints


def check_version_against_constraint(version_str, constraint_str):
    """Check if a version satisfies a single constraint. Return True if satisfied, False otherwise."""
    # Remove spaces from constraint just in case
    constraint_str = constraint_str.replace(' ', '')
    v = parse_version(version_str)
    # parse constraint: find operator
    operators = ['>=', '<=', '!=', '==', '>', '<']
    op = None
    for candidate in operators:
        if constraint_str.startswith(candidate):
            op = candidate
            break
    if op is None:
        return False
    req_version_str = constraint_str[len(op):]
    req_v = parse_version(req_version_str)
    cmp_result = compare_versions(v, req_v)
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
    return False


def check_versions(items):
    """
    Given a list of items, each with name, version, constraint,
    return a dict with allowed, blocked, counts.
    """
    allowed = []
    blocked = []
    for item in items:
        name = item['name']
        version = item['version']
        constraint_str = item['constraint']
        # Split constraint by comma, preserving original strings for reporting
        # We need to preserve the original comparators as they appear in the constraint string
        # But we need to split on commas ignoring spaces? The spec says comma-separated comparators,
        # e.g., ">=1.0,<2.0". We'll split on comma after removing spaces around commas.
        # We'll use a regex to split on commas possibly surrounded by spaces
        # But to keep original texts, we'll split on comma and strip, then keep the stripped version.
        # However, for blocked reasons, they want the original comparator text as in constraint (maybe without spaces?)
        # The contract says "按 constraint 中的出现顺序" and "未满足的比较器原文".
        # We'll assume comparators are separated by commas and retain the exact substring as in constraint, including spaces if any.
        # But to be safe, we'll remove spaces around commas and get list of comparators as strings without leading/trailing spaces within each comparator.
        # Actually, the input example is ">=1.0,<2.0" with no spaces.
        # We'll split on comma and strip each part.
        raw_parts = constraint_str.split(',')
        # Remove spaces within each comparator, but keep the original for failure reporting.
        # However, the blocked reason should be the original comparator string as in constraint,
        # but we need to match exactly. In the test, they expect "[>=2.0]" and "[>1.0]"
        # after removing spaces? Actually, in the test data, constraints have no spaces.
        # But to be safe, we strip each part.
        comparators = [p.strip() for p in raw_parts if p.strip()]
        # Check each comparator
        failed = []
        for comp in comparators:
            if not check_version_against_constraint(version, comp):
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
