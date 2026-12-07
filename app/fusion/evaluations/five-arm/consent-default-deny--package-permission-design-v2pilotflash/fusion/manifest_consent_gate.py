"""安装确认人话门禁（派生切片 manifest-consent-gate）。

输入一个包的权限声明 manifest（含可选的负面断言 claims_neg）与可选的静态扫描结果 scan，
产出面向用户的安装确认人话行、风险字段清单与安装门禁决策。

设计约束：
- 只为「已声明且非空」的权限字段生成正面人话行；
- 负面断言只有被静态扫描核验才标注为已验证，否则如实标注未验证；
- 没有用户明确同意时默认拒绝（default deny）；
- 不修改传入的 manifest / scan 对象。
"""

from __future__ import annotations

__all__ = [
    'render_install_consent',
    'perm_to_human',
    'claim_to_human',
    'validate_globs',
    'LEGAL_PERMISSION_FIELDS',
]

LEGAL_PERMISSION_FIELDS = (
    'fs:read',
    'fs:write',
    'net:out',
    'exec',
    'env:read',
    'env:write',
    'cred:read',
    'cred:write',
    'paths',
    'signals',
    'capabilities',
    'ui:show',
)

_LEGAL_SET = frozenset(LEGAL_PERMISSION_FIELDS)

GLOB_FIELDS = frozenset(('fs:read', 'fs:write', 'paths'))

PERM_HUMAN = {
    'fs:read': 'read files',
    'fs:write': 'write files',
    'net:out': 'make network connections to',
    'exec': 'run executables',
    'env:read': 'read environment variables',
    'env:write': 'write environment variables',
    'cred:read': 'read credential files',
    'cred:write': 'write credential files',
    'paths': 'put directories on PATH',
    'signals': 'report signals',
    'capabilities': 'use AI capabilities',
    'ui:show': 'show UI',
}

_CONSENT_KEYS = ('user_consent', 'consent', 'user_approved', 'approved')

_TRUTHY_TEXT = frozenset(
    ('1', 'true', 'yes', 'y', 'allow', 'approve', 'approved', 'ok')
)


def perm_to_human(field):
    """把一个权限字段翻译成人话；未知字段回退为字段名本身。"""
    if isinstance(field, str) and field in PERM_HUMAN:
        return PERM_HUMAN[field]
    return str(field)


def claim_to_human(claim):
    """把一条负面断言翻译成人话；保持声明原文，避免臆测。"""
    if isinstance(claim, str):
        text = claim.strip()
        if text:
            return text
    return str(claim)


def _as_list(value):
    """把任意声明值规整成列表（不修改原对象）。"""
    if value is None:
        return []
    if isinstance(value, (list, tuple, set, frozenset)):
        return list(value)
    return [value]


def _is_declared(value):
    """判断某个权限字段是否被声明为非空。"""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, frozenset, dict)):
        return len(value) > 0
    return bool(value)


def validate_globs(value):
    """校验路径类字段的 glob 值；全部合法返回 True。"""
    items = _as_list(value)
    if not items:
        return True
    for item in items:
        if not isinstance(item, str):
            return False
        text = item.strip()
        if not text:
            return False
        normalized = text.replace('\\', '/')
        if '..' in normalized.split('/'):
            return False
        if not (
            text.startswith('/')
            or text.startswith('$')
            or text.startswith('~')
        ):
            return False
    return True


def _user_consent(manifest, scan):
    """查找用户是否给出明确同意；默认没有。"""
    for source in (manifest, scan):
        if not isinstance(source, dict):
            continue
        for key in _CONSENT_KEYS:
            if key not in source:
                continue
            value = source[key]
            if isinstance(value, str):
                return value.strip().lower() in _TRUTHY_TEXT
            return bool(value)
    return False


def _verified_neg(scan):
    """取静态扫描给出的「已验证负面断言」集合，规整为字典。"""
    if not isinstance(scan, dict):
        return {}
    verified = scan.get('verified_neg')
    if isinstance(verified, dict):
        return verified
    claims = scan.get('verified_claims')
    if isinstance(claims, (list, tuple, set, frozenset)):
        return {str(item): True for item in claims}
    return {}


def render_install_consent(manifest, scan=None):
    """生成安装确认人话行、风险字段清单与安装门禁决策。

    参数：
        manifest: dict，含 name/version/permissions/claims_neg 等键。
        scan: dict 或 None，可含已验证的负面断言信息。

    返回：
        dict，含 lines（字符串列表）、decision（字符串）、risk_fields（列表）。
    """
    if not isinstance(manifest, dict):
        manifest = {}

    permissions = manifest.get('permissions')
    if not isinstance(permissions, dict):
        permissions = {}

    name = manifest.get('name', '')
    version = manifest.get('version', '')

    lines = []
    lines.append('I want to install ' + str(name) + ' ' + str(version) + '.\n')
    lines.append('This package will:\n')

    risk_fields = []

    # 正面（声明 → 人话）：只展示声明里写了的字段
    for field, value in permissions.items():
        if field not in _LEGAL_SET:
            if field not in risk_fields:
                risk_fields.append(field)
            continue
        if not _is_declared(value):
            continue
        if field in GLOB_FIELDS and not validate_globs(value):
            if field not in risk_fields:
                risk_fields.append(field)
        lines.append('  [✓] ' + perm_to_human(field) + ': ' + str(value))

    # 负面（声明里写"不读" → 静态扫描验证）
    verified = _verified_neg(scan)
    for claim in _as_list(manifest.get('claims_neg')):
        human = claim_to_human(claim)
        is_verified = False
        if isinstance(claim, str):
            is_verified = bool(verified.get(claim))
            if not is_verified:
                is_verified = bool(verified.get(claim.strip()))
        if is_verified:
            lines.append('  [✗] NOT ' + human + ' (verified by static scan)')
        else:
            lines.append('  [!] NOT ' + human + ' (UNVERIFIED — your call)')

    # 门禁决策：没有用户同意时默认拒绝
    if _user_consent(manifest, scan):
        decision = 'allow'
    else:
        decision = 'deny'

    return {
        'lines': lines,
        'decision': decision,
        'risk_fields': risk_fields,
    }


if __name__ == '__main__':
    demo_manifest = {
        'name': 'demo-pack',
        'version': '1.0.0',
        'permissions': {
            'fs:read': ['$HOME/.config/demo/**'],
            'net:out': ['api.example.com'],
            'env:write': [],
            'fs:delete': ['/'],
        },
        'claims_neg': ['read ~/.ssh', 'phone home'],
    }
    result = render_install_consent(
        demo_manifest,
        {'verified_neg': {'read ~/.ssh': True}},
    )
    for _line in result['lines']:
        print(_line, end='')
    print('decision:', result['decision'])
    print('risk_fields:', result['risk_fields'])
