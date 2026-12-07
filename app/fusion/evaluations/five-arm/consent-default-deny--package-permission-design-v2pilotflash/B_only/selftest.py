# ===PATH: selftest.py===
'''Self-test for manifest_consent_gate.py - stdlib only, exercises real code paths.'''

import copy
import json
import sys

try:
    from manifest_consent_gate import render_install_consent, _is_empty
except Exception as exc:
    print('[CHECK] FAIL import-entrypoint - %s: %s' % (type(exc).__name__, exc))
    sys.exit(1)

PERMS_FULL = {
    'fs:read': ['$HOME/.config/sample/**'],
    'net:out': ['api.sample.com'],
    'exec': ['python'],
    'fs:write': [],
    'cred:read': [],
}

DECLARED_VALUES = ['$HOME/.config/sample/**', 'api.sample.com', 'python']

DENY_TOKENS = ('deny', 'denied', 'reject', 'refuse', 'block', 'forbid', '拒', '禁', '不允许')


def _manifest(perms, claims=None):
    man = {
        'pack_id': 'sample-pack',
        'name': 'Sample Package',
        'version': '1.0.0',
        'permissions': copy.deepcopy(perms),
    }
    if claims is not None:
        man['claims_neg'] = copy.deepcopy(claims)
    return man


def _lines(res):
    return list(res.get('lines') or [])


def _text(res):
    return '\n'.join(_lines(res))


def check_result_shape():
    res = render_install_consent(_manifest(PERMS_FULL), None)
    assert isinstance(res, dict), 'returned %r instead of dict' % (type(res).__name__,)
    for key in ('lines', 'decision', 'risk_fields'):
        assert key in res, 'missing key %r in result' % (key,)
    assert isinstance(res['lines'], list), 'lines is not a list'
    assert res['lines'], 'lines is empty although permission fields are declared'
    for line in res['lines']:
        assert isinstance(line, str), 'line %r is not a string' % (line,)
        assert line.strip(), 'line is blank'
    assert isinstance(res['decision'], str), 'decision is not a string'
    assert res['decision'].strip(), 'decision is blank'
    assert isinstance(res['risk_fields'], list), 'risk_fields is not a list'


def check_positive_lines():
    res = render_install_consent(_manifest(PERMS_FULL), None)
    text = _text(res)
    missing = [value for value in DECLARED_VALUES if value not in text]
    assert not missing, 'no human line mentions declared value(s): %r' % (missing,)
    assert len(_lines(res)) >= 3, 'expected at least 3 lines, got %d' % (len(_lines(res)),)


def check_empty_field_silent():
    full = render_install_consent(_manifest({'fs:read': ['$HOME/.config/sample/**']}), None)
    empty = render_install_consent(_manifest({'fs:read': []}), None)
    assert len(_lines(full)) > len(_lines(empty)), 'empty field still produced a line (%d vs %d)' % (len(_lines(empty)), len(_lines(full)))


def check_unknown_field_risk():
    perms = {'fs:read': ['$HOME/.config/sample/**'], 'fs:delete': ['$HOME/**'], 'shell': ['bash']}
    res = render_install_consent(_manifest(perms), None)
    risk = [str(item) for item in res['risk_fields']]
    assert any('fs:delete' in item for item in risk), 'unknown key fs:delete missing from risk_fields: %r' % (risk,)
    assert any('shell' in item for item in risk), 'unknown key shell missing from risk_fields: %r' % (risk,)
    assert not any('fs:read' in item for item in risk), 'legit key fs:read wrongly flagged: %r' % (risk,)


def check_claims_rendered():
    plain = _text(render_install_consent(_manifest(PERMS_FULL), None))
    with_claims = _text(render_install_consent(_manifest(PERMS_FULL, ['no_network']), None))
    assert with_claims != plain, 'claims_neg added no line'
    assert len(with_claims) > len(plain), 'claims_neg text shorter than without claims'


def check_claim_verified_annotation():
    man = _manifest(PERMS_FULL, ['no_network'])
    unverified = _text(render_install_consent(copy.deepcopy(man), None))
    verified = _text(render_install_consent(copy.deepcopy(man), {'verified': ['no_network'], 'violated': []}))
    assert verified != unverified, 'verified claim annotated exactly like unverified claim'


def check_claim_violated_annotation():
    man = _manifest(PERMS_FULL, ['no_network'])
    verified = _text(render_install_consent(copy.deepcopy(man), {'verified': ['no_network'], 'violated': []}))
    violated = _text(render_install_consent(copy.deepcopy(man), {'verified': [], 'violated': ['no_network']}))
    assert violated != verified, 'violated claim annotated exactly like verified claim'


def check_default_deny():
    res = render_install_consent(_manifest(PERMS_FULL, ['no_network']), None)
    decision = str(res['decision']).strip().lower()
    assert decision, 'decision is blank'
    assert any(token in decision for token in DENY_TOKENS), 'decision %r is not a deny when there is no scan and no user consent' % (res['decision'],)


def check_inputs_immutable():
    man = _manifest({'fs:read': ['$HOME/.config/sample/**'], 'fs:delete': ['$HOME/**']}, ['no_network'])
    man['consent'] = False
    scan = {'verified': ['no_network'], 'violated': [], 'extra': {'k': [1, 2]}}
    before_man = json.dumps(man, sort_keys=True, ensure_ascii=False, default=str)
    before_scan = json.dumps(scan, sort_keys=True, ensure_ascii=False, default=str)
    render_install_consent(man, scan)
    after_man = json.dumps(man, sort_keys=True, ensure_ascii=False, default=str)
    after_scan = json.dumps(scan, sort_keys=True, ensure_ascii=False, default=str)
    assert before_man == after_man, 'manifest was mutated by render_install_consent'
    assert before_scan == after_scan, 'scan was mutated by render_install_consent'


def check_is_empty_helper():
    assert _is_empty([]), 'empty list treated as non-empty'
    assert _is_empty(None), 'None treated as non-empty'
    assert not _is_empty(['python']), 'non-empty list treated as empty'
    assert not _is_empty('python'), 'non-empty string treated as empty'


CHECKS = [
    ('result-shape', check_result_shape),
    ('positive-lines', check_positive_lines),
    ('empty-field-silent', check_empty_field_silent),
    ('unknown-field-risk', check_unknown_field_risk),
    ('claims-rendered', check_claims_rendered),
    ('claim-verified-annotation', check_claim_verified_annotation),
    ('claim-violated-annotation', check_claim_violated_annotation),
    ('default-deny', check_default_deny),
    ('inputs-immutable', check_inputs_immutable),
    ('is-empty-helper', check_is_empty_helper),
]


def main():
    failures = 0
    for name, func in CHECKS:
        try:
            func()
        except AssertionError as exc:
            failures += 1
            print('[CHECK] FAIL %s - %s' % (name, str(exc) or 'assertion failed'))
        except Exception as exc:
            failures += 1
            print('[CHECK] FAIL %s - %s: %s' % (name, type(exc).__name__, exc))
        else:
            print('[CHECK] PASS %s' % name)
    if failures:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
