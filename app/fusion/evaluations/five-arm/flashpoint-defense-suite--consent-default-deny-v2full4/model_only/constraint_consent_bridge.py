"""Constraint-aware consent bridge (derived slice: constraint-consent-bridge).

Two stages:

1. Constraint precheck -- ``manifest.permissions`` is inspected before anything
   else happens.  Malformed path shapes (bare dot, parent traversal, bare
   separator sequences, empty segments, misplaced ``**`` wildcards, ...) are
   reported as explicit, itemised errors instead of being silently normalised
   away.
2. Negative-assertion gate -- the static scan result decides the install
   outcome.  Negative claims verified by the scan and negative claims that stay
   unverified are rendered as two *distinct verbatim annotations*, and a
   ``critical`` finding produces a hard deny that can never be overridden.

The concrete constraint table, the decision structure used for ``critical``
findings and the verbatim annotation strings are pinned by the parent-package
evidence citations; this module keeps them visible in one place (``_RULES``,
``LABEL_VERIFIED``, ``LABEL_UNVERIFIED``) so that the mapping stays auditable.

Contract
--------
``bridge_consent(manifest, scan) -> dict``

manifest
    dict with keys ``permissions`` (declared path fields) and ``claims_neg``
    (negative claims announced by the package).
scan
    dict with keys ``critical`` and ``verified_neg`` (optionally
    ``unverified_neg``, ``negatives``, ``findings``), or None when no static
    scan was produced.

Returned keys
    errors                list[str] -- constraint violations, empty when clean
    lines                 list[str] -- negative-assertion display lines
    status                'allow' or 'deny'
    decision              alias of status
    overridable           False for any hard deny (critical / constraint error)
    override_allowed      alias of overridable
    critical              list[str] -- critical findings that were seen
    reason                short human readable justification
    verified_negatives    list[str] -- claims confirmed by the scan
    unverified_negatives  list[str] -- claims that stayed unverified

Neither argument is mutated: every container is rebuilt from scratch.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

__all__ = [
    'bridge_consent',
    'LABEL_VERIFIED',
    'LABEL_UNVERIFIED',
    'STATUS_ALLOW',
    'STATUS_DENY',
]

STATUS_ALLOW = 'allow'
STATUS_DENY = 'deny'

# Verbatim annotation for a negative claim that the static scan verified.
LABEL_VERIFIED = '[neg:verified]'
# Verbatim annotation for a negative claim that is still unverified.
LABEL_UNVERIFIED = '[neg:unverified]'

_BACKSLASH = chr(92)
_SEPARATORS = frozenset({'/', _BACKSLASH})
_DOUBLED_SEPARATORS = ('/' * 2, _BACKSLASH * 2)
_PATH_FIELD_KEYS = ('path', 'glob', 'pattern', 'target')
_CRITICAL_SEVERITIES = frozenset({'critical', 'crit', 'blocker', 'severe'})

# Constraint table applied to every declared permission path field.
_RULES = {
    'EMPTY_PATH': 'path field must not be empty',
    'BARE_DOT': "bare '.' is not a valid path field",
    'BARE_SEPARATOR': 'path field must not consist only of path separators',
    'DOT_DOT': "path field must not contain a '..' parent-traversal segment",
    'LEADING_SEPARATOR': 'path field must be relative: no leading separator',
    'TRAILING_SEPARATOR': 'path field must not end with a separator',
    'EMPTY_SEGMENT': 'path field must not contain empty segments (doubled separator)',
    'DOUBLE_STAR_BOUNDARY': "the '**' wildcard must occupy a whole path segment",
}


def _as_items(value):
    """Return a fresh list of items for a scalar, sequence or mapping value."""
    if value is None:
        return []
    if isinstance(value, (str, bytes)):
        return [value]
    if isinstance(value, Mapping):
        return [value]
    if isinstance(value, (list, tuple, set, frozenset)):
        return list(value)
    return [value]


def _text_of(item):
    """Best-effort plain text for a claim / finding entry."""
    if item is None:
        return ''
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, bytes):
        return item.decode('utf-8', 'replace').strip()
    if isinstance(item, Mapping):
        for key in ('text', 'claim', 'statement', 'assertion', 'negative',
                    'name', 'path'):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ''
    return str(item).strip()


def _dedupe(items):
    """Drop duplicates while keeping the original order."""
    seen = set()
    unique = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        unique.append(item)
    return unique


def _split_segments(path):
    """Split a path field on both separators, dropping empty segments."""
    segments = []
    current = []
    for char in path:
        if char in _SEPARATORS:
            if current:
                segments.append(''.join(current))
                current = []
        else:
            current.append(char)
    if current:
        segments.append(''.join(current))
    return segments


def _check_path(path):
    """Return the list of rule ids violated by a single path field."""
    if path == '':
        return ['EMPTY_PATH']
    if path == '.':
        return ['BARE_DOT']
    if all(char in _SEPARATORS for char in path):
        return ['BARE_SEPARATOR']

    problems = []
    if path[0] in _SEPARATORS:
        problems.append('LEADING_SEPARATOR')
    if path[-1] in _SEPARATORS:
        problems.append('TRAILING_SEPARATOR')
    for doubled in _DOUBLED_SEPARATORS:
        if doubled in path:
            problems.append('EMPTY_SEGMENT')
            break

    segments = _split_segments(path)
    if any(segment == '..' for segment in segments):
        problems.append('DOT_DOT')
    if any('**' in segment and segment != '**' for segment in segments):
        problems.append('DOUBLE_STAR_BOUNDARY')
    if not segments:
        problems.append('EMPTY_PATH')
    return problems


def _format_error(index, path, rule):
    """Render one constraint violation as an explicit error string."""
    return 'permissions[{0}] {1!r}: {2} ({3})'.format(
        index, path, _RULES.get(rule, rule), rule)


def _path_values(value, label, errors):
    """Normalise a path field value into a list of strings (or report it)."""
    if isinstance(value, str):
        return [value]
    if value is None:
        errors.append('{0}: expected a string path field, got null'.format(label))
        return []
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            if isinstance(item, str):
                out.append(item)
            else:
                errors.append(
                    '{0}: expected a string path field, got {1}'.format(
                        label, type(item).__name__))
        return out
    errors.append('{0}: expected a string path field, got {1}'.format(
        label, type(value).__name__))
    return []


def _entry_paths(entry, index, errors):
    """Extract the candidate path strings carried by one permission entry."""
    if isinstance(entry, str):
        return [entry]
    if isinstance(entry, Mapping):
        for key in _PATH_FIELD_KEYS:
            if key in entry:
                return _path_values(
                    entry.get(key),
                    'permissions[{0}].{1}'.format(index, key),
                    errors,
                )
        errors.append(
            'permissions[{0}]: mapping entry has no path field (expected one of: {1})'.format(
                index, ', '.join(_PATH_FIELD_KEYS)))
        return []
    errors.append('permissions[{0}]: expected a string path field, got {1}'.format(
        index, type(entry).__name__))
    return []


def _check_permissions(manifest):
    """Validate every declared permission path field; return error strings."""
    errors = []
    permissions = manifest.get('permissions')
    if permissions is None:
        return errors
    if isinstance(permissions, Mapping):
        errors.append(
            "manifest['permissions']: expected a list of path fields, got a mapping")
        return errors
    if isinstance(permissions, (str, bytes)):
        errors.append(
            "manifest['permissions']: expected a list of path fields, got a single string")
        return errors
    if not isinstance(permissions, (list, tuple)):
        errors.append(
            "manifest['permissions']: expected a list of path fields, got {0}".format(
                type(permissions).__name__))
        return errors

    for index, entry in enumerate(permissions):
        for path in _entry_paths(entry, index, errors):
            for rule in _check_path(path):
                errors.append(_format_error(index, path, rule))
    return errors


def _critical_findings(scan):
    """Collect the critical findings reported by the static scan."""
    findings = []
    if not isinstance(scan, Mapping):
        return findings
    for item in _as_items(scan.get('critical')):
        text = _text_of(item)
        findings.append(text or 'unspecified critical finding')
    for item in _as_items(scan.get('findings')):
        if not isinstance(item, Mapping):
            continue
        severity = item.get('severity')
        if severity is None:
            severity = item.get('level')
        if isinstance(severity, str) and severity.strip().lower() in _CRITICAL_SEVERITIES:
            text = _text_of(item)
            findings.append(text or 'unspecified critical finding')
    return _dedupe(findings)


def _collect_negatives(manifest, scan):
    """Split the negative claims into (verified, unverified) text buckets."""
    verified = []
    unverified = []

    def add(target, item):
        text = _text_of(item)
        if not text:
            return
        if isinstance(item, Mapping) and item.get('verified') is True:
            verified.append(text)
            return
        if isinstance(item, Mapping) and item.get('verified') is False:
            unverified.append(text)
            return
        target.append(text)

    if isinstance(scan, Mapping):
        for item in _as_items(scan.get('verified_neg')):
            add(verified, item)
        for item in _as_items(scan.get('unverified_neg')):
            add(unverified, item)
        for item in _as_items(scan.get('negatives')):
            add(unverified, item)
    if isinstance(manifest, Mapping):
        for item in _as_items(manifest.get('claims_neg')):
            add(unverified, item)

    verified = _dedupe(verified)
    confirmed = set(verified)
    unverified = [text for text in _dedupe(unverified) if text not in confirmed]
    return verified, unverified


def _render_lines(verified, unverified):
    """Render the two annotation styles as display lines."""
    lines = []
    for text in verified:
        lines.append('{0} {1}'.format(LABEL_VERIFIED, text))
    for text in unverified:
        lines.append('{0} {1}'.format(LABEL_UNVERIFIED, text))
    return lines


def bridge_consent(manifest, scan):
    """Run the constraint precheck and the negative-assertion gate."""
    if manifest is None:
        manifest = {}
    if not isinstance(manifest, Mapping):
        raise TypeError('manifest must be a mapping, got {0}'.format(
            type(manifest).__name__))

    errors = _check_permissions(manifest)
    verified, unverified = _collect_negatives(manifest, scan)
    critical = _critical_findings(scan)
    lines = _render_lines(verified, unverified)

    if critical:
        status = STATUS_DENY
        overridable = False
        reason = 'critical finding in the static scan blocks installation consent'
    elif errors:
        status = STATUS_DENY
        overridable = False
        reason = 'permission constraint violations block installation consent'
    else:
        status = STATUS_ALLOW
        overridable = True
        reason = 'no blocking findings in the static scan'

    return {
        'errors': list(errors),
        'lines': lines,
        'status': status,
        'decision': status,
        'overridable': overridable,
        'override_allowed': overridable,
        'critical': list(critical),
        'reason': reason,
        'verified_negatives': list(verified),
        'unverified_negatives': list(unverified),
    }


def _demo():
    manifest = {
        'permissions': ['src/**', 'docs/*.md', '..', '.', '/', 'a/**b'],
        'claims_neg': ['never phones home', 'writes nothing outside its cache'],
    }
    scan = {
        'critical': [],
        'verified_neg': ['never phones home'],
    }
    print(json.dumps(bridge_consent(manifest, scan), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    _demo()
