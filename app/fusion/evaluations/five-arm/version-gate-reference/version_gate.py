"""参考实现：依赖版本门禁（独立 C 切片 version-gate-v1）。

仅用于判分器可执行门槛：冻结判分器必须在这个真实可运行的包上
真的执行过全部 check，才算「会测」。
"""
from __future__ import annotations

import re

_COMPARATOR = re.compile(r'^(>=|<=|==|!=|>|<)\s*(\d+(?:\.\d+){0,2})$')


def _segments(version):
    parts = str(version).strip().split('.')
    values = [int(part) for part in parts]
    while len(values) < 3:
        values.append(0)
    return tuple(values[:3])


def _satisfied(operator, left, right):
    if operator == '>=':
        return left >= right
    if operator == '<=':
        return left <= right
    if operator == '==':
        return left == right
    if operator == '!=':
        return left != right
    if operator == '>':
        return left > right
    return left < right


def check_versions(items):
    allowed, blocked = [], []
    for item in items:
        version = _segments(item['version'])
        failed = []
        for raw in str(item['constraint']).split(','):
            raw = raw.strip()
            if not raw:
                continue
            match = _COMPARATOR.match(raw)
            if not match:
                failed.append(raw)
                continue
            operator, bound = match.groups()
            if not _satisfied(operator, version, _segments(bound)):
                failed.append(raw)
        if failed:
            blocked.append({'name': item['name'], 'failed': failed})
        else:
            allowed.append(item['name'])
    return {'allowed': allowed, 'blocked': blocked,
            'allowed_count': len(allowed), 'blocked_count': len(blocked)}
