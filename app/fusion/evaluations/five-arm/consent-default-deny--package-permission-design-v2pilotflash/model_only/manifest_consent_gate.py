'''Install consent gate with human-readable permission lines and a default-deny decision.

Entry point:
    render_install_consent(manifest, scan=None) -> dict

The function does not mutate its inputs. It returns:
    {
        'lines': [...],
        'decision': 'allow' or 'deny',
        'risk_fields': [...]
    }
'''

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Set, Tuple


LEGAL_PERMISSION_FIELDS = frozenset({
    'filesystem',
    'network',
    'internet',
    'sockets',
    'dns',
    'http',
    'https',
    'subprocess',
    'process',
    'shell',
    'exec',
    'environment',
    'env',
    'secrets',
    'credentials',
    'tokens',
    'keys',
    'clipboard',
    'notifications',
    'camera',
    'microphone',
    'location',
    'contacts',
    'calendar',
    'gpu',
    'read',
    'write',
    'read_files',
    'write_files',
    'network_access',
    'database',
    'db',
    'cache',
    'logs',
    'telemetry',
    'analytics',
    'user_data',
    'home',
    'tmp',
    'system',
    'root',
    'admin',
    'install',
    'uninstall',
    'update',
    'config',
})

LEGAL_MANIFEST_FIELDS = frozenset({
    'name',
    'version',
    'permissions',
    'claims_neg',
    'claims',
    'negative_claims',
    'description',
    'summary',
    'title',
    'author',
    'authors',
    'license',
    'homepage',
    'repository',
    'bugs',
    'keywords',
    'tags',
    'categories',
    'main',
    'module',
    'types',
    'exports',
    'scripts',
    'dependencies',
    'devDependencies',
    'peerDependencies',
    'optionalDependencies',
    'engines',
    'os',
    'cpu',
    'private',
    'publishConfig',
    'files',
    'bin',
    'config',
    'metadata',
    'manifest_version',
    'manifestVersion',
    'id',
    'consent',
    'user_consent',
    'content_hash',
    'hash',
    'signature',
    'signatures',
    'integrity',
    'checksum',
})


__all__ = ['render_install_consent']


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if value is False:
        return True
    if isinstance(value, str):
        return value.strip() == ''
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) == 0
    return False


def _permission_detail(value: Any) -> str:
    if isinstance(value, dict):
        keys = sorted(str(key) for key, item in value.items() if not _is_empty(item))
        if keys:
            return 'scope: ' + ', '.join(keys)
    elif isinstance(value, (list, tuple, set)):
        values = sorted(str(item) for item in value if not _is_empty(item))
        if values:
            suffix = '...' if len(values) > 5 else ''
            return ', '.join(values[:5]) + suffix
    elif isinstance(value, str):
        return value.strip()[:120]
    return ''


def _permission_line(field: str, value: Any) -> str:
    detail = _permission_detail(value)
    if detail:
        return f'The package requests permission {field} ({detail}).'
    return f'The package requests permission {field}.'


def _claim_items(manifest: Dict[str, Any]) -> List[Tuple[str, Any]]:
    claims = manifest.get('claims_neg')
    if claims is None:
        claims = manifest.get('negative_claims')
    if claims is None:
        claims = manifest.get('claims')

    result: List[Tuple[str, Any]] = []
    if isinstance(claims, dict):
        for key, value in claims.items():
            if _is_empty(value):
                continue
            result.append((str(key), value))
    elif isinstance(claims, str):
        if claims.strip():
            result.append((claims.strip(), None))
    elif isinstance(claims, (list, tuple, set)):
        for item in claims:
            if isinstance(item, dict):
                name = item.get('claim') or item.get('name') or item.get('id')
                if name is None or _is_empty(name):
                    continue
                result.append((str(name), item.get('detail') or item.get('description')))
            elif isinstance(item, str):
                if item.strip():
                    result.append((item.strip(), None))
            elif not _is_empty(item):
                result.append((str(item), None))
    return result


def _claim_names(value: Any) -> Set[str]:
    names: Set[str] = set()
    if value is None:
        return names
    if isinstance(value, str):
        if value.strip():
            names.add(value.strip())
    elif isinstance(value, dict):
        for key, item in value.items():
            if _is_empty(item):
                continue
            names.add(str(key))
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            if isinstance(item, dict):
                name = item.get('claim') or item.get('name') or item.get('id')
                if name is not None:
                    names.add(str(name))
            elif item is not None:
                names.add(str(item))
    else:
        names.add(str(value))
    return names


def _normalise_status(value: Any) -> Optional[str]:
    if value is True:
        return 'verified'
    if value is False:
        return 'refuted'
    if value is None:
        return None

    text = str(value).strip().lower()
    if text in {
        'true',
        'yes',
        'ok',
        'pass',
        'passed',
        'verified',
        'confirmed',
        'clean',
        'safe',
        'success',
        'succeeded',
        'allow',
        'allowed',
    }:
        return 'verified'
    if text in {
        'false',
        'no',
        'fail',
        'failed',
        'violation',
        'violated',
        'refuted',
        'contradicted',
        'dirty',
        'unsafe',
        'error',
        'deny',
        'denied',
    }:
        return 'refuted'
    if text in {
        'unknown',
        'unverified',
        'pending',
        'none',
        'n/a',
        'na',
        'not_run',
        'skipped',
    }:
        return 'unverified'
    return None


def _status_from_mapping(value: Any, claim: str) -> Optional[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            key_text = str(key)
            if key_text == claim or claim in key_text:
                if isinstance(item, dict):
                    for status_key in ('status', 'result', 'verified', 'ok', 'passed'):
                        if status_key in item:
                            status = _normalise_status(item[status_key])
                            if status is not None:
                                return status
                status = _normalise_status(item)
                if status is not None:
                    return status
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            if isinstance(item, dict):
                name = item.get('claim') or item.get('name') or item.get('id') or item.get('rule')
                if name is not None and (str(name) == claim or claim in str(name)):
                    for status_key in ('status', 'result', 'verified', 'ok', 'passed'):
                        if status_key in item:
                            status = _normalise_status(item[status_key])
                            if status is not None:
                                return status
            elif isinstance(item, str):
                if item == claim or claim in item:
                    return 'verified'
    return None


def _claim_status(scan: Any, claim: str) -> Optional[str]:
    if not isinstance(scan, dict):
        return None

    for key in ('verified_claims', 'verified', 'claims_verified', 'passed_claims'):
        if claim in _claim_names(scan.get(key)):
            return 'verified'

    for key in ('refuted_claims', 'violations', 'failed_claims', 'contradicted_claims'):
        if claim in _claim_names(scan.get(key)):
            return 'refuted'

    for key in ('unverified_claims', 'unverified', 'claims_unverified', 'pending_claims'):
        if claim in _claim_names(scan.get(key)):
            return 'unverified'

    for key in (
        'negative_claims',
        'claims_neg',
        'claims',
        'claim_status',
        'claim_results',
        'checks',
        'results',
    ):
        status = _status_from_mapping(scan.get(key), claim)
        if status is not None:
            return status
    return None


def _claim_label(status: Optional[str]) -> str:
    if status == 'verified':
        return 'verified by static scan'
    if status == 'refuted':
        return 'contradicted by static scan'
    return 'not verified by static scan'


def _claim_line(claim: str, status: Optional[str]) -> str:
    return f'Negative claim {claim} ({_claim_label(status)}).'


def _iter_permission_items(manifest: Dict[str, Any]) -> Iterable[Tuple[str, Any]]:
    permissions = manifest.get('permissions')
    if permissions is not None:
        if isinstance(permissions, dict):
            for key, value in permissions.items():
                if not _is_empty(value):
                    yield str(key), value
        elif isinstance(permissions, (list, tuple, set)):
            for item in permissions:
                if isinstance(item, dict):
                    name = item.get('name') or item.get('permission') or item.get('field')
                    if name is not None and not _is_empty(name):
                        yield str(name), item
                elif isinstance(item, str):
                    if item.strip():
                        yield item.strip(), True
                elif not _is_empty(item):
                    yield str(item), True
        elif isinstance(permissions, str):
            if permissions.strip():
                yield permissions.strip(), True
        elif not _is_empty(permissions):
            yield str(permissions), True
    else:
        for key, value in manifest.items():
            if key in LEGAL_PERMISSION_FIELDS and not _is_empty(value):
                yield str(key), value


def _unknown_permission_fields(manifest: Dict[str, Any]) -> List[str]:
    unknown: List[str] = []
    permissions = manifest.get('permissions')

    if isinstance(permissions, dict):
        for key in permissions:
            key_text = str(key)
            if key_text not in LEGAL_PERMISSION_FIELDS:
                unknown.append(key_text)
    elif isinstance(permissions, (list, tuple, set)):
        for item in permissions:
            name: Optional[str] = None
            if isinstance(item, dict):
                raw = item.get('name') or item.get('permission') or item.get('field')
                if raw is not None:
                    name = str(raw)
            elif item is not None:
                name = str(item)
            if name is not None and name not in LEGAL_PERMISSION_FIELDS:
                unknown.append(name)
    elif isinstance(permissions, str):
        if permissions not in LEGAL_PERMISSION_FIELDS:
            unknown.append(permissions)

    for key in manifest:
        key_text = str(key)
        if key_text in LEGAL_MANIFEST_FIELDS:
            continue
        if key_text in LEGAL_PERMISSION_FIELDS:
            continue
        unknown.append(key_text)

    return sorted(set(unknown))


def _has_user_consent(manifest: Dict[str, Any], scan: Any) -> bool:
    for container in (manifest, scan):
        if not isinstance(container, dict):
            continue
        for key in (
            'user_consent',
            'consent',
            'consented',
            'user_approved',
            'approved',
            'agreement',
            'accepted',
        ):
            value = container.get(key)
            if value is True:
                return True
            if isinstance(value, dict):
                for subkey in ('granted', 'consent', 'approved', 'allow', 'accepted'):
                    if value.get(subkey) is True:
                        return True
    return False


def _scan_denies(scan: Any) -> bool:
    if not isinstance(scan, dict):
        return False

    for key in ('decision', 'gate', 'result'):
        value = scan.get(key)
        if isinstance(value, str) and value.strip().lower() in {
            'deny',
            'denied',
            'fail',
            'failed',
            'block',
            'blocked',
            'reject',
            'rejected',
        }:
            return True

    for key in ('ok', 'safe', 'clean', 'passed'):
        if key in scan:
            value = scan[key]
            if value is False:
                return True
            if isinstance(value, str) and value.strip().lower() in {
                'false',
                'no',
                'fail',
                'failed',
                'unsafe',
                'dirty',
            }:
                return True

    for key in ('errors', 'violations', 'findings'):
        value = scan.get(key)
        if value:
            if isinstance(value, (list, tuple, set, dict)) and len(value) > 0:
                return True
    return False


def render_install_consent(
    manifest: Dict[str, Any],
    scan: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    '''Render install-consent lines and apply the default-deny gate.'''
    if not isinstance(manifest, dict):
        raise TypeError('manifest must be a dict')

    lines: List[str] = []

    for field, value in _iter_permission_items(manifest):
        lines.append(_permission_line(field, value))

    for claim, _detail in _claim_items(manifest):
        status = _claim_status(scan, claim)
        lines.append(_claim_line(claim, status))

    risk_fields = _unknown_permission_fields(manifest)
    consent = _has_user_consent(manifest, scan)

    if risk_fields:
        decision = 'deny'
    elif not consent:
        decision = 'deny'
    elif _scan_denies(scan):
        decision = 'deny'
    else:
        decision = 'allow'

    return {
        'lines': lines,
        'decision': decision,
        'risk_fields': risk_fields,
    }
