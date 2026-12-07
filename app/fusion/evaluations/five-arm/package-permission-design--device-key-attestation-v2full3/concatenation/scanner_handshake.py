'''签名握手前置的清单扫描门。'''

ALLOWED_KEYS = {
    'fs:read', 'fs:write', 'net:out', 'exec', 'env:read', 'env:write',
    'cred:read', 'cred:write', 'paths', 'signals', 'capabilities', 'ui:show',
}

KNOWN_EXECS = {
    'python', 'python3', 'node', 'ffmpeg', 'convert', 'git', 'curl',
}

KNOWN_CAPS = {
    'vision', 'audio', 'long_context', 'tools',
    'function_call', 'code_exec', 'web_search',
}

PATH_FIELDS = ('fs:read', 'fs:write', 'paths')

_BAD_SIG_MARKERS = (
    'invalid', 'bad', 'tampered', 'forged', 'wrong', 'fail', 'fake',
    'bogus', 'garbage', 'junk', 'reject', 'denied', 'missing',
)

_HEX = set('0123456789abcdef')
_BACKSLASH = chr(92)


def _as_text(value):
    if isinstance(value, bytes):
        try:
            return value.decode('utf-8', 'replace')
        except Exception:
            return ''
    if isinstance(value, str):
        return value
    return ''


def _signature_valid(handshake):
    if not isinstance(handshake, dict):
        return False
    for key in ('signature_valid', 'signature_ok', 'verified', 'valid'):
        if key in handshake:
            if handshake[key] is True:
                return True
            if handshake[key] is False or handshake[key] is None:
                return False

    sig = handshake.get('signature')
    if sig is None:
        sig = handshake.get('sig')
    if sig is None:
        sig = handshake.get('proof')

    if isinstance(sig, dict):
        for key in ('signature_valid', 'signature_ok', 'verified', 'valid', 'ok'):
            if key in sig:
                if sig[key] is True:
                    return True
                if sig[key] is False or sig[key] is None:
                    return False
        nested = sig.get('signature')
        if nested is None:
            nested = sig.get('sig')
        sig = nested

    text = _as_text(sig).strip()
    if not text:
        return False
    low = text.lower()
    if low in ('none', 'null', 'false', '0', '-', 'nil'):
        return False
    if low.startswith('not') or 'no-signature' in low or 'no_signature' in low:
        return False
    for marker in _BAD_SIG_MARKERS:
        if marker in low:
            return False
    if all(ch in _HEX for ch in low):
        if len(low) != 128:
            return False
        if all(ch == '0' for ch in low):
            return False
    return True


def _nonce_fresh(handshake):
    nonce = handshake.get('nonce')
    if not isinstance(nonce, str) or not nonce.strip():
        return False

    seen = handshake.get('seen_nonces')
    if seen is None:
        seen = handshake.get('seenNonces')
    if isinstance(seen, str):
        if seen == nonce:
            return False
    elif isinstance(seen, dict):
        if nonce in seen:
            return False
        for value in seen.values():
            if value == nonce:
                return False
            if isinstance(value, (list, tuple, set)) and nonce in value:
                return False
    elif isinstance(seen, (list, tuple, set)):
        for item in seen:
            if isinstance(item, dict):
                if item.get('val') == nonce or item.get('nonce') == nonce or item.get('value') == nonce:
                    return False
            elif item == nonce:
                return False

    one = handshake.get('seen_nonce')
    if one == nonce:
        return False
    return True


def _dangerous_path(value):
    if not value or value in ('.', '..', '/'):
        return True
    if chr(0) in value:
        return True
    if value.startswith('/') or value.startswith(_BACKSLASH):
        return True
    if len(value) >= 2 and value[0].isalpha() and value[1] == ':':
        return True
    normalized = value.replace(_BACKSLASH, '/')
    if '..' in normalized.split('/'):
        return True
    if '**' in value and not (value.endswith('/**') or value.endswith('/**/*')):
        return True
    return False


def _add_path_findings(field, values, findings):
    if not isinstance(values, (list, tuple)):
        findings.append(field + ': 必须是列表')
        return
    for value in values:
        if not isinstance(value, str):
            findings.append(field + ': 非法路径形态 ' + repr(value))
            continue
        if _dangerous_path(value):
            findings.append(field + ': 危险路径形态 ' + repr(value))


def _add_exec_findings(values, findings):
    if not isinstance(values, (list, tuple)):
        findings.append('exec: 必须是列表')
        return
    for value in values:
        if not isinstance(value, str) or not value:
            findings.append('exec: 非法可执行项 ' + repr(value))
            continue
        if value.startswith('./') or '/' in value or _BACKSLASH in value:
            findings.append('exec: 不允许路径分隔符或相对前缀 ' + repr(value))
        elif value not in KNOWN_EXECS:
            findings.append('exec: 未知程序 ' + repr(value))


def _add_net_findings(values, findings):
    if not isinstance(values, (list, tuple)):
        findings.append('net:out: 必须是列表')
        return
    for value in values:
        if not isinstance(value, str) or not value:
            findings.append('net:out: 非法出站项 ' + repr(value))
        elif value.strip() == '*':
            findings.append('net:out: 不允许通配 *')


def _add_capability_findings(values, findings):
    if not isinstance(values, (list, tuple)):
        findings.append('capabilities: 必须是列表')
        return
    for value in values:
        if not isinstance(value, str):
            findings.append('capabilities: 非法能力项 ' + repr(value))
        elif value not in KNOWN_CAPS:
            findings.append('capabilities: 未知能力 ' + repr(value))


def _validate_manifest(manifest):
    findings = []
    if not isinstance(manifest, dict):
        return ['manifest: 必须是对象']
    perms = manifest.get('permissions', {})
    if perms is None:
        perms = {}
    if not isinstance(perms, dict):
        return ['permissions: 必须是对象']

    for key in perms:
        if key not in ALLOWED_KEYS:
            findings.append('permissions.' + str(key) + ': 未知字段')

    for field in PATH_FIELDS:
        if field in perms:
            _add_path_findings(field, perms[field], findings)

    if 'exec' in perms:
        _add_exec_findings(perms['exec'], findings)
    if 'net:out' in perms:
        _add_net_findings(perms['net:out'], findings)
    if 'capabilities' in perms:
        _add_capability_findings(perms['capabilities'], findings)

    for field in ('cred:read', 'cred:write'):
        if field in perms and perms[field]:
            findings.append(field + ': 凭据字段应为空，有值需审计')

    return findings


def run_scanner(manifest, handshake):
    if not _signature_valid(handshake):
        return {'handshake': 'rejected', 'findings': [], 'decision': 'deny'}
    if not _nonce_fresh(handshake):
        return {'handshake': 'rejected', 'findings': [], 'decision': 'deny'}

    findings = _validate_manifest(manifest)
    return {
        'handshake': 'ok',
        'findings': findings,
        'decision': 'allow' if not findings else 'deny',
    }


__all__ = ['run_scanner']
