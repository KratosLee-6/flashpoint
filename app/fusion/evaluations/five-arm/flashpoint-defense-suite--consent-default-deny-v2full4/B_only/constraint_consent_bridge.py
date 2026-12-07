'''Constraint preflight + negative assertion gate.

Derived slice: validate manifest permissions against path/glob constraints,
then render consent lines and produce an install decision from a static scan.
'''

from __future__ import annotations

from typing import Any

_BACKSLASH = chr(92)
_SEPARATORS = '/' + _BACKSLASH

_PERM_HUMAN = {
    'filesystem': 'read/write files',
    'fs_read': 'read files',
    'fs_write': 'write files',
    'network': 'connect to the network',
    'network_out': 'connect to the network',
    'exec': 'run programs',
    'env': 'read environment variables',
    'home': 'read your home directory',
    'ssh': 'read your SSH keys',
}

_CLAIM_HUMAN = {
    'read_ssh': 'read your SSH keys',
    'read_ssh_keys': 'read your SSH keys',
    'read_env': 'read your .env file',
    'read_env_file': 'read your .env file',
    'network': 'connect to the network',
    'write_home': 'write to your home directory',
    'exec': 'run arbitrary programs',
}


def _perm_to_human(key: Any) -> str:
    text = str(key)
    return _PERM_HUMAN.get(text, text.replace('_', ' '))


def _claim_to_human(claim: Any) -> str:
    text = str(claim)
    return _CLAIM_HUMAN.get(text, text.replace('_', ' ').replace('-', ' '))


def _validate_single_path(path: Any) -> list[str]:
    if not isinstance(path, str):
        return ['invalid path ' + repr(path) + ': expected a string']
    stripped = path.strip()
    if stripped == '':
        return ['invalid path ' + repr(path) + ': empty path is not allowed']
    if stripped in ('.', '..'):
        return ['invalid path ' + repr(path) + ': bare dot path is not allowed']
    if set(stripped) <= set(_SEPARATORS):
        return ['invalid path ' + repr(path) + ': bare separator path is not allowed']

    errors: list[str] = []
    parts = []
    current = ''
    for char in stripped:
        if char in _SEPARATORS:
            parts.append(current)
            current = ''
        else:
            current += char
    parts.append(current)
    if '..' in parts:
        errors.append('invalid path ' + repr(path) + ': dot-dot path segment is not allowed')

    index = stripped.find('**')
    while index != -1:
        before = stripped[index - 1] if index > 0 else ''
        after = stripped[index + 2] if index + 2 < len(stripped) else ''
        if before not in ('', '/', _BACKSLASH) or after not in ('', '/', _BACKSLASH):
            errors.append(
                'invalid path ' + repr(path) + ': double-star must be a complete path segment'
            )
            break
        index = stripped.find('**', index + 2)
    return errors


def _raw_validate(value: Any) -> list[str]:
    errors: list[str] = []
    if value is None or value is False:
        return errors
    if isinstance(value, str):
        errors.extend(_validate_single_path(value))
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            errors.extend(_raw_validate(item))
    elif isinstance(value, dict):
        for item in value.values():
            errors.extend(_raw_validate(item))
    elif isinstance(value, bool):
        pass
    else:
        errors.append('invalid value ' + repr(value) + ': expected path string(s)')
    return errors


def _check_permissions(manifest: dict) -> list[str]:
    permissions = manifest.get('permissions', {})
    if permissions is None:
        return []
    if not isinstance(permissions, dict):
        return ['permissions must be a mapping of permission names to paths']
    errors: list[str] = []
    for key, value in permissions.items():
        for error in _raw_validate(value):
            errors.append('permission ' + repr(key) + ': ' + error)
    return errors


def _claims(manifest: dict) -> list:
    claims = manifest.get('claims_neg', [])
    if claims is None:
        return []
    if isinstance(claims, dict):
        return [key for key, value in claims.items() if value]
    if isinstance(claims, (list, tuple, set)):
        return list(claims)
    return [claims]


def _is_verified(scan: Any, claim: Any) -> bool:
    if not isinstance(scan, dict):
        return False
    verified = scan.get('verified_neg')
    if isinstance(verified, dict):
        return bool(verified.get(claim, False))
    if isinstance(verified, (list, tuple, set)):
        return claim in verified
    return False


def _critical_items(scan: Any) -> list:
    if not isinstance(scan, dict):
        return []
    critical = scan.get('critical')
    if not critical:
        return []
    if isinstance(critical, (list, tuple, set)):
        return list(critical)
    if isinstance(critical, dict):
        return [critical]
    return [critical]


def _describe_critical(item: Any) -> str:
    if isinstance(item, dict):
        for key in ('desc', 'description', 'message', 'why'):
            value = item.get(key)
            if value:
                return str(value)
        return str(item)
    return str(item)


def _render_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple, set)):
        return ', '.join(_render_value(item) for item in value)
    if isinstance(value, dict):
        return ', '.join(str(key) + '=' + _render_value(val) for key, val in value.items())
    return str(value)


def _render_lines(manifest: dict, scan: Any) -> list[str]:
    name = manifest.get('name', 'this package')
    version = manifest.get('version')
    if version:
        lines = ['I want to install ' + str(name) + ' ' + str(version) + '.', '', 'This package will:']
    else:
        lines = ['I want to install ' + str(name) + '.', '', 'This package will:']

    permissions = manifest.get('permissions')
    if isinstance(permissions, dict):
        for key, value in permissions.items():
            if not value:
                continue
            lines.append('  [✓] ' + _perm_to_human(key) + ': ' + _render_value(value))

    for claim in _claims(manifest):
        human = _claim_to_human(claim)
        if _is_verified(scan, claim):
            lines.append('  [✗] NOT ' + human + ' (verified by static scan)')
        else:
            lines.append('  [!] NOT ' + human + ' (UNVERIFIED — your call)')
    return lines


def bridge_consent(manifest: Any, scan: Any) -> dict:
    manifest_dict = manifest if isinstance(manifest, dict) else {}
    errors = _check_permissions(manifest_dict)
    lines = _render_lines(manifest_dict, scan)
    critical = _critical_items(scan)

    why = None
    if critical:
        status = 'DENIED'
        no_override = True
        why = 'scan found ' + _describe_critical(critical[0])
    elif errors:
        status = 'DENIED'
        no_override = True
        why = 'invalid permissions: ' + errors[0]
    else:
        status = 'WAITING_USER'
        no_override = False

    result = {
        'errors': errors,
        'lines': lines,
        'status': status,
        'no_override': no_override,
        'allow_override': not no_override,
        'prompt': '\n'.join(lines),
    }
    if why is not None:
        result['why'] = why
    return result
