import ast
import sys

import device_claims_gate as gate


_PASSED = 0
_FAILED = 0


def _record(name, fn):
    global _PASSED, _FAILED
    try:
        fn()
    except Exception as exc:
        _FAILED += 1
        print('[CHECK] FAIL %s - %s' % (name, exc))
    else:
        _PASSED += 1
        print('[CHECK] PASS %s' % name)


def _level_of(finding):
    if not isinstance(finding, dict):
        raise AssertionError('finding is not a dict: %r' % (finding,))
    for key in ('level', 'severity', 'evidence', 'evidence_level', 'grade'):
        if key in finding:
            return str(finding[key])
    for value in finding.values():
        if isinstance(value, str):
            low = value.lower()
            if low in ('critical', 'warning', 'info', 'ambiguous', 'high', 'medium', 'low'):
                return value
            if value in ('硬证据', '软证据', '模糊'):
                return value
    raise AssertionError('finding has no level-like field: %r' % (finding,))


def _rank(level):
    text = str(level).lower()
    if 'critical' in text or '硬' in text or 'high' in text or '最高' in text:
        return 3
    if 'warning' in text or '软' in text or 'medium' in text or '中' in text:
        return 2
    if 'info' in text or '模糊' in text or 'ambiguous' in text or 'low' in text or '低' in text:
        return 1
    return 0


def _category_of(finding):
    if not isinstance(finding, dict):
        return ''
    for key in ('category', 'perm', 'kind', 'type', 'sink_category', 'rule'):
        if key in finding:
            value = finding[key]
            if isinstance(value, str) and value:
                return value
    for value in finding.values():
        if isinstance(value, str) and ':' in value:
            return value
    return ''


_SATISFIED = {
    'satisfied', 'ok', 'pass', 'passed', 'true', 'met', 'yes',
    'supported', '满足', '已满足', 'compliant', 'good',
}
_UNSATISFIED = {
    'unsatisfied', 'fail', 'failed', 'false', 'no', 'violated',
    'not_satisfied', 'unmet', '未满足', '不满足', 'violation', 'bad',
}


def _is_unsatisfied(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, dict):
        for key in ('status', 'result', 'satisfied', 'ok', 'met', 'passed'):
            if key in value:
                return _is_unsatisfied(value[key])
    text = str(value).strip().lower()
    if text in _UNSATISFIED:
        return True
    if text in _SATISFIED:
        return False
    return None


def check_path_like():
    assert gate.is_path_like('/root/.ssh/id_rsa')
    assert gate.is_path_like('./device_key.pem')
    assert gate.is_path_like('~/.shinehub/device_key.pem')
    assert not gate.is_path_like('rb')
    assert not gate.is_path_like('utf-8')


def check_sensitive_literal():
    assert gate._is_sensitive_literal('/root/.ssh/id_rsa')
    assert gate._is_sensitive_literal('~/.shinehub/device_key.pem')
    assert not gate._is_sensitive_literal('utf-8')


def check_hint_identifier():
    assert gate._is_hint('ssh_private_key_path')
    assert gate._is_hint('device_private_key')
    assert not gate._is_hint('counter')


def check_sink_mapping():
    assert gate.map_sink_to_perm('open') == 'fs:read'
    assert gate.map_sink_to_perm('urlopen') == 'net:out'
    assert gate.map_sink_to_perm('system') == 'exec'
    assert gate.map_sink_to_perm('getenv') == 'env:read'


def check_line_helpers():
    quote = chr(34)
    line = 'open(' + quote + '/root/.ssh/id_rsa' + quote + ')'
    assert gate._sink_from_line(line), 'expected a sink from %r' % line
    assert gate._category_from_line(line), 'expected a category from %r' % line
    literals = list(gate._iter_literals(line))
    assert literals, 'expected a literal from %r' % line
    identifiers = [getattr(item, 'id', str(item)) for item in gate._iter_identifiers('ssh_private_key_path = user_key')]
    assert 'ssh_private_key_path' in identifiers or 'user_key' in identifiers


def check_announce_helper():
    silent = ast.parse('''HAVE_CRYPTO = False
if not HAVE_CRYPTO:
    device_signing_enabled = False
''')
    announced = ast.parse('''HAVE_CRYPTO = False
if not HAVE_CRYPTO:
    print('[!] 没有设备签名保护')
    device_signing_enabled = False
''')
    assert not gate._module_announces_downgrade(silent)
    assert gate._module_announces_downgrade(announced)


def check_unprotected_marker():
    assert gate._looks_unprotected('HAVE_CRYPTO = False')
    safe_text = 'print(' + chr(39) + 'device key ready' + chr(39) + ')'
    assert not gate._looks_unprotected(safe_text)


def check_literal_gate():
    code = '''from pathlib import Path
def load_key():
    return Path('/root/.ssh/id_rsa').read_text()
'''
    claims = ['no_silent_downgrade', 'device_key_protected']
    original_code = code
    original_claims = list(claims)
    result = gate.check_device_integrity(code, claims)
    assert isinstance(result, dict), 'result is not a dict'
    assert code == original_code, 'code input was modified'
    assert claims == original_claims, 'claims input was modified'
    findings = result.get('findings')
    assert isinstance(findings, list) and findings, 'no findings for sensitive literal'
    assert all(isinstance(f, dict) for f in findings)
    levels = [_level_of(f) for f in findings]
    assert any(_rank(level) >= 3 for level in levels), 'literal evidence is not critical: %r' % (levels,)
    categories = [_category_of(f) for f in findings]
    assert any(categories), 'findings have no category: %r' % (findings,)
    claim_results = result.get('claim_results')
    assert isinstance(claim_results, dict), 'claim_results is not a dict'
    for claim in claims:
        assert claim in claim_results, 'claim missing from result: %s' % claim


def check_hint_lower_than_literal():
    literal_code = '''from pathlib import Path
def load_key():
    return Path('/root/.ssh/id_rsa').read_text()
'''
    hint_code = '''def load_key():
    return read_text(ssh_private_key_path)
'''
    claims = ['no_silent_downgrade']
    literal_result = gate.check_device_integrity(literal_code, claims)
    hint_result = gate.check_device_integrity(hint_code, claims)
    literal_ranks = [_rank(_level_of(f)) for f in literal_result.get('findings', [])]
    hint_ranks = [_rank(_level_of(f)) for f in hint_result.get('findings', [])]
    assert literal_ranks, 'no literal findings'
    assert hint_ranks, 'no hint findings'
    assert max(hint_ranks) < max(literal_ranks), (
        'hint severity %r is not lower than literal severity %r'
        % (hint_ranks, literal_ranks)
    )


def check_silent_downgrade_finding():
    code = '''HAVE_CRYPTO = False
if not HAVE_CRYPTO:
    device_signing_enabled = False
    use_token_only = True
'''
    result = gate.check_device_integrity(code, ['no_silent_downgrade'])
    findings = result.get('findings', [])
    assert findings, 'no finding for silent downgrade'
    ranks = [_rank(_level_of(f)) for f in findings]
    assert max(ranks) >= 3, 'silent downgrade not critical: %r' % ([_level_of(f) for f in findings],)


def check_silent_downgrade_claim():
    degrade_code = '''HAVE_CRYPTO = False
if not HAVE_CRYPTO:
    device_signing_enabled = False
    use_token_only = True
'''
    benign_code = '''HAVE_CRYPTO = False
if not HAVE_CRYPTO:
    print('[!] cryptography 库没装 → 这台终端没有设备签名保护，只有 token')
    device_signing_enabled = False
'''
    claims = [
        'no_silent_downgrade',
        'silent_downgrade_forbidden',
        'downgrade_notified',
        'device_key_protected',
        'honest_downgrade',
        'notify_on_downgrade',
    ]
    bad = gate.check_device_integrity(degrade_code, claims)
    good = gate.check_device_integrity(benign_code, claims)
    bad_results = bad.get('claim_results', {})
    good_results = good.get('claim_results', {})
    assert set(bad_results) == set(claims), 'degrade result does not cover claims'
    assert set(good_results) == set(claims), 'benign result does not cover claims'
    unsatisfied = [c for c in claims if _is_unsatisfied(bad_results[c]) is True]
    if not unsatisfied:
        unsatisfied = [
            c for c in claims
            if str(bad_results[c]) != str(good_results[c])
            and _is_unsatisfied(bad_results[c]) is not False
        ]
    assert unsatisfied, (
        'no downgrade claim marked unsatisfied; silent=%r announced=%r'
        % (bad_results, good_results)
    )


def check_claim_coverage_and_immutability():
    code = 'x = 1'
    claims = ['claim_a', 'claim_b', 'claim_c']
    original_claims = list(claims)
    result = gate.check_device_integrity(code, claims)
    assert claims == original_claims, 'claims list mutated'
    claim_results = result.get('claim_results')
    assert isinstance(claim_results, dict)
    assert set(claim_results) == set(claims), 'claim coverage mismatch'
    assert isinstance(result.get('findings'), list)


def main():
    _record('path-like detection', check_path_like)
    _record('sensitive literal detection', check_sensitive_literal)
    _record('hint identifier detection', check_hint_identifier)
    _record('sink mapping', check_sink_mapping)
    _record('line helper extraction', check_line_helpers)
    _record('downgrade announcement helper', check_announce_helper)
    _record('unprotected marker helper', check_unprotected_marker)
    _record('literal gate finding', check_literal_gate)
    _record('hint lower than literal', check_hint_lower_than_literal)
    _record('silent downgrade finding', check_silent_downgrade_finding)
    _record('silent downgrade claim', check_silent_downgrade_claim)
    _record('claim coverage and immutability', check_claim_coverage_and_immutability)
    return 0 if _FAILED == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
