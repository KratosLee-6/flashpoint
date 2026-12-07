import json
import os
import sys
import copy

from isolation_level_gate import check_isolation


def run_check(name, condition, fail_reason=''):
    if condition:
        print(f"[CHECK] PASS {name}")
        return True
    else:
        print(f"[CHECK] FAIL {name} - {fail_reason}")
        return False


def main():
    all_passed = True

    # Synthetic manifest with valid and invalid fields
    manifest = {
        'declared_isolation': 'strong',  # should be ignored when deriving report_level
        'sandbox': True,                 # likely legitimate field (depends on evidence)
        'extra_unknown_field': 42        # invalid field to be listed in risk_fields
    }

    # Synthetic facts as a platform probe might return
    facts = {
        'platform': 'linux',
        'capabilities': {
            'namespaces': True,
            'seccomp': False,
            'cgroups': True,
            'chroot': False
        }
    }

    manifest_before = copy.deepcopy(manifest)
    facts_before = copy.deepcopy(facts)

    try:
        result = check_isolation(manifest, facts)
    except Exception as e:
        all_passed = run_check('call_check_isolation', False, f'exception: {e}')
    else:
        all_passed = run_check('call_check_isolation', True)

        # Check returned type
        all_passed &= run_check('return_type_dict', isinstance(result, dict), 'return not a dict')

        if isinstance(result, dict):
            # Required keys
            required_keys = {'report_level', 'warnings', 'risk_fields', 'platform_note'}
            all_passed &= run_check('required_keys_present', required_keys.issubset(result.keys()),
                                    f'missing keys {required_keys - set(result.keys())}')

            # report_level should be derived from facts, not manifest declaration.
            # Because synthetic facts indicate namespaces+dgroups but no seccomp/chroot,
            # according to common evidence a report_level like 'partial' or 'medium' might
            # be expected. We cannot assert the exact value, but we can check that it does
            # not blindly copy manifest['declared_isolation'] == 'strong'.
            if 'report_level' in result:
                dec_val = result['report_level']
                all_passed &= run_check('report_level_not_strong', dec_val != 'strong',
                                        'report_level copied from manifest')
                # also ensure it is a str or int
                all_passed &= run_check('report_level_type', isinstance(dec_val, (str, int)),
                                        'report_level type invalid')
            else:
                all_passed &= run_check('report_level_present', False, 'report_level missing')

            # warnings should be a list. If declaring strong isolation but facts don't
            # show full support, warnings must be non-empty.
            if 'warnings' in result:
                all_passed &= run_check('warnings_is_list', isinstance(result['warnings'], list),
                                        'warnings not a list')
                all_passed &= run_check('warnings_non_empty', len(result['warnings']) > 0,
                                        'warnings empty despite conflict')
            else:
                all_passed &= run_check('warnings_present', False, 'warnings missing')

            # risk_fields should contain 'extra_unknown_field' because it is not in the legal set
            if 'risk_fields' in result:
                all_passed &= run_check('risk_fields_is_list', isinstance(result['risk_fields'], list),
                                        'risk_fields not a list')
                all_passed &= run_check('risk_fields_contains_unknown',
                                        'extra_unknown_field' in result['risk_fields'],
                                        'unknown manifest key not flagged')
            else:
                all_passed &= run_check('risk_fields_present', False, 'risk_fields missing')

            # platform_note should be a string; on Linux specific evidence may require
            # an upper-bound annotation.
            if 'platform_note' in result:
                all_passed &= run_check('platform_note_is_str', isinstance(result['platform_note'], str),
                                        'platform_note not a string')
                all_passed &= run_check('platform_note_non_empty', len(result['platform_note']) > 0,
                                        'platform_note empty')
                # For Linux we often expect a mention of limitations, but not guaranteed.
                # Just ensure it's not None.
            else:
                all_passed &= run_check('platform_note_present', False, 'platform_note missing')

            # Input objects must not be modified
            all_passed &= run_check('manifest_unchanged', manifest == manifest_before,
                                    'manifest mutated')
            all_passed &= run_check('facts_unchanged', facts == facts_before,
                                    'facts mutated')

    if all_passed:
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == '__main__':
    main()
