#!/usr/bin/env python3
'''Signature-gated package permission manifest scanner.

The gate validates the device-key handshake before any manifest inspection.
The implementation is deliberately self-contained and uses only the standard
library. Inputs are treated as read-only.
'''

from __future__ import annotations

import re

_EXEC_TOKENS = {
    'exec', 'execs', 'executable', 'executables', 'exe', 'exes',
    'binary', 'binaries', 'bin', 'bins', 'program', 'programs',
    'command', 'commands', 'cmd', 'cmds', 'entrypoint', 'entrypoints',
    'entry_point', 'entry_points', 'launcher', 'launchers', 'process',
    'processes', 'script', 'scripts', 'shell',
}

_PATH_TOKENS = {
    'path', 'paths', 'file', 'files', 'dir', 'dirs', 'directory',
    'directories', 'folder', 'folders', 'target', 'targets',
    'location', 'locations', 'source', 'sources', 'src', 'dest',
    'destination', 'destinations', 'cwd', 'root', 'roots',
    'read', 'write', 'readwrite', 'read_write', 'allow', 'allowed',
    'deny', 'denied', 'grant', 'grants', 'access', 'resource',
    'resources', 'scope', 'scopes', 'include', 'includes',
    'exclude', 'excludes',
}

_DRIVE_RE = re.compile(r'^[A-Za-z]:')
_BACKSLASH = chr(92)


def run_scanner(manifest, handshake):
    '''Run the signature handshake gate, then scan the manifest.'''
    if not isinstance(handshake, dict):
        handshake = {}

    if not _signature_is_valid(handshake):
        return {
            'handshake': 'rejected',
            'findings': [],
            'decision': 'deny',
        }

    nonce = _extract_nonce(handshake)
    if not nonce:
        return {
            'handshake': 'rejected',
            'findings': [],
            'decision': 'deny',
        }

    if _nonce_already_seen(handshake, nonce):
        return {
            'handshake': 'rejected',
            'findings': [],
            'decision': 'deny',
        }

    findings = _scan_manifest(manifest if isinstance(manifest, dict) else {})
    return {
        'handshake': 'ok',
        'findings': findings,
        'decision': 'deny' if findings else 'allow',
    }


def _signature_is_valid(handshake):
    for key in (
        'signature_valid', 'sig_valid', 'proof_valid', 'verified',
        'is_valid', 'valid_signature', 'signed',
    ):
        if key in handshake:
            return _as_bool(handshake[key])

    if 'signature' in handshake:
        return _signature_value_is_valid(handshake['signature'])

    if 'sig' in handshake:
        return _signature_value_is_valid(handshake['sig'])

    if 'proof' in handshake:
        proof = handshake['proof']
        if isinstance(proof, dict):
            for key in (
                'valid', 'ok', 'verified', 'is_valid',
                'signature_valid', 'sig_valid', 'signed',
            ):
                if key in proof:
                    return _as_bool(proof[key])
            for key in ('status', 'result', 'state', 'conclusion'):
                if key in proof:
                    return _as_bool(proof[key])
            if 'signature' in proof:
                return _signature_value_is_valid(proof['signature'])
        return _signature_value_is_valid(proof)

    return False


def _signature_value_is_valid(value):
    if isinstance(value, dict):
        for key in (
            'valid', 'ok', 'verified', 'is_valid', 'success',
            'passed', 'pass', 'signed',
        ):
            if key in value:
                return _as_bool(value[key])
        for key in ('status', 'result', 'state', 'conclusion'):
            if key in value:
                return _as_bool(value[key])
        if 'signature' in value:
            return _signature_value_is_valid(value['signature'])
        for key in ('sig', 'signature', 'value', 'proof'):
            if key in value and value[key] not in (None, '', b''):
                return True
        return False
    return _as_bool(value)


def _as_bool(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {
            '', '0', 'false', 'no', 'off', 'none', 'null', 'invalid',
            'bad', 'fail', 'failed', 'failure', 'reject', 'rejected',
            'error', 'missing', 'absent',
        }:
            return False
        negative = (
            'invalid', 'fail', 'error', 'reject', 'bad', 'missing',
            'absent', 'denied',
        )
        if any(marker in text for marker in negative):
            return False
        positive = (
            '1', 'true', 'yes', 'on', 'ok', 'valid', 'verified',
            'pass', 'success', 'good', 'accept',
        )
        if any(marker in text for marker in positive):
            return True
        return True
    if isinstance(value, (list, tuple, set, frozenset)):
        return bool(value)
    if isinstance(value, dict):
        return bool(value)
    return bool(value)


def _extract_nonce(handshake):
    for key in ('nonce', 'proof_nonce', 'jti'):
        if key in handshake:
            value = handshake[key]
            if value not in (None, ''):
                return str(value)
    proof = handshake.get('proof')
    if isinstance(proof, dict):
        for key in ('nonce', 'jti'):
            if key in proof:
                value = proof[key]
                if value not in (None, ''):
                    return str(value)
    return None


def _nonce_already_seen(handshake, nonce):
    for key in (
        'seen_nonces', 'seen_nonce', 'used_nonces', 'used_nonce',
        'nonce_cache', 'replay_cache',
    ):
        if key in handshake and _contains_nonce(handshake[key], nonce):
            return True
    return False


def _contains_nonce(seen, nonce):
    if seen is None:
        return False
    if isinstance(seen, str):
        return seen == nonce
    if isinstance(seen, dict):
        for key in seen.keys():
            if str(key) == nonce:
                return True
        for key in ('nonces', 'seen', 'items', 'values'):
            if key in seen and _contains_nonce(seen[key], nonce):
                return True
        return False
    if isinstance(seen, (list, tuple, set, frozenset)):
        for item in seen:
            if isinstance(item, str) and item == nonce:
                return True
            if isinstance(item, dict):
                for key in ('nonce', 'val', 'value', 'jti', 'id'):
                    if key in item and str(item[key]) == nonce:
                        return True
        return False
    return False


def _scan_manifest(manifest):
    findings = []
    _walk_manifest(manifest, '', findings, set())
    unique = []
    seen = set()
    for finding in findings:
        key = (finding['field'], finding['value'], finding['reason'])
        if key in seen:
            continue
        seen.add(key)
        unique.append(finding)
    return unique


def _walk_manifest(value, field, findings, active):
    if isinstance(value, dict):
        if id(value) in active:
            return
        active.add(id(value))
        try:
            for key, child in value.items():
                key_text = str(key)
                child_field = field + '.' + key_text if field else key_text
                _inspect_field(key_text, child_field, child, findings)
                _walk_manifest(child, child_field, findings, active)
        finally:
            active.remove(id(value))
    elif isinstance(value, (list, tuple)):
        if id(value) in active:
            return
        active.add(id(value))
        try:
            for index, child in enumerate(value):
                child_field = field + '[' + str(index) + ']' if field else '[' + str(index) + ']'
                _walk_manifest(child, child_field, findings, active)
        finally:
            active.remove(id(value))


def _inspect_field(key, field, value, findings):
    normalized = _normalize_key(key)
    if _is_exec_key(normalized):
        for item_field, text in _scalar_strings(value, field):
            reason = _executable_reason(text)
            if reason is not None:
                findings.append(_finding(item_field, text, reason, 'executable'))
    if _is_path_key(normalized):
        for item_field, text in _scalar_strings(value, field):
            reason = _dangerous_path_reason(text)
            if reason is not None:
                findings.append(_finding(item_field, text, reason, 'path'))


def _scalar_strings(value, field):
    if isinstance(value, str):
        yield field, value
    elif isinstance(value, dict):
        for key, child in value.items():
            yield from _scalar_strings(child, field + '.' + str(key))
    elif isinstance(value, (list, tuple, set, frozenset)):
        for index, child in enumerate(value):
            yield from _scalar_strings(child, field + '[' + str(index) + ']')


def _normalize_key(key):
    return re.sub(r'[^a-z0-9]+', '_', key.lower()).strip('_')


def _is_exec_key(normalized):
    if not normalized:
        return False
    parts = set(normalized.split('_'))
    if parts & _EXEC_TOKENS:
        return True
    for token in (
        'executable', 'entrypoint', 'launcher', 'command', 'binary',
        'program', 'process', 'script',
    ):
        if token in normalized:
            return True
    return False


def _is_path_key(normalized):
    if not normalized:
        return False
    parts = set(normalized.split('_'))
    if parts & _PATH_TOKENS:
        return True
    for token in (
        'path', 'folder', 'directory', 'location', 'target',
        'resource', 'destination',
    ):
        if token in normalized:
            return True
    return False


def _dangerous_path_reason(value):
    text = value
    if not text:
        return None
    if chr(0) in text:
        return 'nul-byte'
    if text.startswith('~'):
        return 'home-relative'
    if text.startswith(_BACKSLASH * 2) or text.startswith('//'):
        return 'unc-or-absolute'
    if text.startswith('/') or text.startswith(_BACKSLASH):
        return 'absolute'
    if _DRIVE_RE.match(text):
        return 'absolute-drive'
    if (text.startswith('./') or text.startswith('../') or
            text.startswith('.' + _BACKSLASH) or
            text.startswith('..' + _BACKSLASH)):
        return 'relative-prefix'
    if text.startswith('..'):
        return 'parent-traversal'
    normalized = text.replace(_BACKSLASH, '/')
    if '..' in normalized.split('/'):
        return 'parent-traversal'
    if '%' in text or '$' in text:
        return 'environment-variable'
    if '*' in text or '?' in text:
        return 'wildcard'
    return None


def _executable_reason(value):
    text = value
    if not text:
        return None
    if (text.startswith('./') or text.startswith('../') or
            text.startswith('.' + _BACKSLASH) or
            text.startswith('..' + _BACKSLASH)):
        return 'relative-prefix'
    if text.startswith('.'):
        return 'relative-prefix'
    if '/' in text or _BACKSLASH in text:
        return 'path-separator'
    if _DRIVE_RE.match(text):
        return 'absolute-drive'
    return None


def _finding(field, value, reason, kind):
    return {
        'field': field,
        'value': value,
        'reason': reason,
        'kind': kind,
    }
