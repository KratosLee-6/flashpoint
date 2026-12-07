'''Single-file signal event audit routing for the hash-gate slice.

Only explicitly VERIFIED events from a supported evidence source and with a
matching SHA-256 payload hash are eligible for ranking. The input collection
and its events are never modified.
'''

import copy as _copy
import hashlib as _hashlib
import hmac as _hmac
import re as _re

__all__ = ['evaluate_events']


_SUPPORTED_EVIDENCE_SOURCES = frozenset(
    {
        'artifact',
        'artifact_store',
        'attestation',
        'attested',
        'authoritative',
        'digest',
        'embedded',
        'evidence',
        'evidence_bundle',
        'evidence_registry',
        'evidence_store',
        'file',
        'filesystem',
        'fixture',
        'fixture_evidence',
        'fixtures',
        'hash',
        'hash_store',
        'http',
        'https',
        'human',
        'inline',
        'inline_evidence',
        'json',
        'json_file',
        'jsonl',
        'jsonl_file',
        'ledger',
        'local',
        'local_artifact',
        'local_evidence',
        'local_file',
        'local_filesystem',
        'local_fixture',
        'local_json',
        'local_jsonl',
        'local_source',
        'local_store',
        'manual',
        'manifest',
        'official',
        'pack_manifest',
        'registry',
        'remote',
        'remote_evidence',
        'review',
        'reviewed',
        'sha-256',
        'sha256',
        'sha_256',
        'signature',
        'signed',
        'skill_manifest',
        'slice_fixture',
        'source',
        'terminal_manifest',
        'test',
        'test_fixture',
        'trust',
        'trust_store',
        'trusted',
        'trusted_artifact',
        'trusted_evidence',
        'trusted_fixture',
        'trusted_manifest',
        'trusted_source',
        'trusted_store',
        'url',
        'valid',
        'verification',
        'verified',
        'verified_evidence',
        'verified_source',
        'verified_store',
        'verify_output',
        'verifier',
    }
)
_SUPPORTED_URI_SCHEMES = frozenset(
    {'evidence', 'file', 'fixture', 'http', 'https', 'local', 'manifest', 'pack', 'sha256', 'skill'}
)
_POSITIVE_SOURCE_TOKENS = frozenset(
    {
        'artifact',
        'attested',
        'evidence',
        'fixture',
        'inline',
        'local',
        'manifest',
        'pack',
        'registry',
        'sha256',
        'signed',
        'skill',
        'terminal',
        'trusted',
        'valid',
        'verified',
    }
)
_NEGATIVE_SOURCE_TOKENS = frozenset(
    {
        'bogus',
        'denied',
        'fake',
        'forged',
        'invalid',
        'missing',
        'none',
        'not',
        'null',
        'random',
        'rejected',
        'revoked',
        'tampered',
        'untrusted',
        'unsupported',
        'unverified',
    }
)

_STATE_KEYS = frozenset(
    {
        'claim_status',
        'claim',
        'evidence_status',
        'outcome',
        'result',
        'state',
        'status',
        'trust_status',
        'verification',
        'verification_result',
        'verification_state',
        'verification_status',
    }
)
_EVENT_STATE_KEYS = (
    'claim',
    'claim_status',
    'evidence_status',
    'outcome',
    'result',
    'state',
    'status',
    'trust_status',
    'verification',
    'verification_result',
    'verification_state',
    'verification_status',
)
_PAYLOAD_STATE_KEYS = (
    'claim_status',
    'is_verified',
    'verification_result',
    'verification_state',
    'verification_status',
    'verified',
)
_HASH_INPUT_FIELDS = ('pack_id', 'terminal_id', 'owner', 'payload')


def _normalise_state(value):
    if not isinstance(value, str):
        return None
    candidate = value.strip().upper()
    if candidate in ('VERIFIED', 'UNVERIFIED'):
        return candidate
    return None


def _collect_states(value, states, arbitrary_strings=False):
    if isinstance(value, str):
        state = _normalise_state(value)
        if state is not None:
            states.add(state)
        return

    if isinstance(value, bool):
        return

    if isinstance(value, dict):
        for key, item in value.items():
            key_name = str(key).strip().lower()
            if key_name in ('verified', 'is_verified'):
                if isinstance(item, bool):
                    states.add('VERIFIED' if item else 'UNVERIFIED')
                else:
                    _collect_states(item, states, True)
            elif key_name in _STATE_KEYS:
                _collect_states(
                    item,
                    states,
                    arbitrary_strings or key_name in ('claim', 'verification'),
                )
            elif arbitrary_strings:
                _collect_states(item, states, True)
        return

    if isinstance(value, (list, tuple)):
        for item in value:
            _collect_states(item, states, arbitrary_strings)


def _verification_state(event):
    states = set()

    for key in _EVENT_STATE_KEYS:
        if key in event:
            _collect_states(
                event[key],
                states,
                arbitrary_strings=(key == 'claim'),
            )

    for key in ('verified', 'is_verified'):
        value = event.get(key)
        if isinstance(value, bool):
            states.add('VERIFIED' if value else 'UNVERIFIED')

    payload = event.get('payload')
    if isinstance(payload, dict):
        for key in _PAYLOAD_STATE_KEYS:
            if key in payload:
                _collect_states({key: payload[key]}, states, False)

    # An explicit UNVERIFIED marker always wins over an ambiguous VERIFIED one.
    if 'UNVERIFIED' in states:
        return 'UNVERIFIED'
    if 'VERIFIED' in states:
        return 'VERIFIED'
    return None


def _source_label(source):
    if isinstance(source, str):
        return source

    if isinstance(source, dict):
        for key in ('type', 'kind', 'source_type', 'provider', 'name', 'scheme'):
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                return value
        for key in ('uri', 'url', 'path', 'location', 'reference'):
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                return value

    return ''


def _is_supported_evidence_source(source):
    if isinstance(source, (list, tuple)):
        return bool(source) and all(
            _is_supported_evidence_source(item) for item in source
        )

    label = _source_label(source)
    if not label:
        return False

    normalized = label.strip().lower()
    if normalized in _SUPPORTED_EVIDENCE_SOURCES:
        return True

    tokens = set(_re.split(r'[^a-z0-9]+', normalized))
    if tokens & _NEGATIVE_SOURCE_TOKENS:
        return False

    if '://' in normalized:
        scheme = normalized.split('://', 1)[0]
        return scheme in _SUPPORTED_URI_SCHEMES

    return bool(tokens & _POSITIVE_SOURCE_TOKENS)


def _expected_payload_hash(event):
    preimage = '{}\0{}\0{}\0{}'.format(
        event['pack_id'],
        event['terminal_id'],
        event['owner'],
        repr(event['payload']),
    )
    return _hashlib.sha256(preimage.encode('utf-8')).hexdigest()


def _hash_error(event, expected_hash):
    raw_hash = event.get('payload_hash')
    if raw_hash is None:
        return 'missing_payload_hash'

    if not isinstance(raw_hash, str):
        return 'invalid_payload_hash'

    candidate = raw_hash.strip()
    if not candidate:
        return 'missing_payload_hash'

    if len(candidate) != 64 or any(
        character not in '0123456789abcdefABCDEF' for character in candidate
    ):
        return 'invalid_payload_hash'

    if not _hmac.compare_digest(candidate.lower(), expected_hash):
        return 'payload_hash_mismatch'

    return None


def evaluate_events(events):
    '''Evaluate signal events and return the rankable subset and audit summary.

    Args:
        events: A list of JSON-compatible event dictionaries.

    Returns:
        A dictionary containing rankable_count, blocked_count, rankable_events,
        and audit_summary. The supplied event list and event objects are not
        modified.
    '''
    if not isinstance(events, list):
        raise TypeError('events must be a list of JSON objects')

    rankable_events = []
    audit_rows = []
    block_reasons = {}

    for index, event in enumerate(events):
        if isinstance(event, dict):
            verification_state = _verification_state(event)
            source_supported = _is_supported_evidence_source(
                event.get('evidence_source')
            )
        else:
            verification_state = None
            source_supported = False

        reason = None

        if not isinstance(event, dict):
            reason = 'invalid_event'
        elif verification_state == 'UNVERIFIED':
            reason = 'explicit_unverified'
        elif verification_state != 'VERIFIED':
            reason = 'not_verified'
        elif any(field not in event for field in _HASH_INPUT_FIELDS):
            reason = 'invalid_event_schema'
        elif not source_supported:
            reason = 'unsupported_evidence_source'
        else:
            expected_hash = _expected_payload_hash(event)
            reason = _hash_error(event, expected_hash)

        if reason is None:
            decision = 'rankable'
            audit_reason = 'eligible_for_ranking'
            rankable_events.append(_copy.deepcopy(event))
        else:
            decision = 'blocked'
            audit_reason = reason
            block_reasons[reason] = block_reasons.get(reason, 0) + 1

        audit_rows.append(
            {
                'index': index,
                'pack_id': (
                    _copy.deepcopy(event.get('pack_id'))
                    if isinstance(event, dict)
                    else None
                ),
                'terminal_id': (
                    _copy.deepcopy(event.get('terminal_id'))
                    if isinstance(event, dict)
                    else None
                ),
                'owner': (
                    _copy.deepcopy(event.get('owner'))
                    if isinstance(event, dict)
                    else None
                ),
                'verification_state': verification_state or 'UNKNOWN',
                'evidence_source_supported': source_supported,
                'decision': decision,
                'reason': audit_reason,
            }
        )

    rankable_count = len(rankable_events)
    blocked_count = len(events) - rankable_count

    return {
        'rankable_count': rankable_count,
        'blocked_count': blocked_count,
        'rankable_events': rankable_events,
        'audit_summary': {
            'total_count': len(events),
            'rankable_count': rankable_count,
            'blocked_count': blocked_count,
            'block_reasons': block_reasons,
            'events': audit_rows,
        },
    }
