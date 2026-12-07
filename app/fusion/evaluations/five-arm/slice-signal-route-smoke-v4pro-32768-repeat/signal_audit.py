'''
Signal audit routing slice.

Implements evaluate_events(events) for the signal-route-hash-gate-v1 slice.
Only VERIFIED events with supported evidence source and a correct payload
hash may enter the ranking queue. All other events are blocked.
'''

import hashlib
import hmac


# Evidence sources that are considered trustworthy for this slice.
# The slice does not receive external configuration, so the set is
# defined locally. Any non-empty source not explicitly known as
# unreliable is accepted.
UNSUPPORTED_EVIDENCE_SOURCES = {'unknown', 'unsupported', 'invalid'}


def _is_supported_evidence_source(evidence_source):
    '''Return True when the evidence source is considered supported.'''
    if evidence_source is None:
        return False
    # Require a non-empty string and reject explicitly unsupported values.
    return (
        isinstance(evidence_source, str)
        and evidence_source.strip() != ''
        and evidence_source.strip().lower() not in UNSUPPORTED_EVIDENCE_SOURCES
    )


def _compute_payload_hash(pack_id, terminal_id, owner, payload):
    '''Compute the SHA-256 hash expected for an event payload.'''
    raw = "\0".join(
        (
            str(pack_id),
            str(terminal_id),
            str(owner),
            repr(payload),
        )
    )
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def evaluate_events(events):
    '''
    Evaluate a list of signal events and route them for ranking.

    Args:
        events: List of dictionaries. Each event must contain at least
            pack_id, terminal_id, owner, claim, evidence_source,
            payload_hash, payload.

    Returns:
        Dict with rankable_count, blocked_count, rankable_events,
        audit_summary.
    '''
    rankable_events = []
    audit_summary = []
    blocked_count = 0

    for event in events:
        pack_id = event.get('pack_id')
        terminal_id = event.get('terminal_id')
        owner = event.get('owner')
        claim = event.get('claim')
        evidence_source = event.get('evidence_source')
        payload_hash = event.get('payload_hash')
        payload = event.get('payload')

        if claim != 'VERIFIED':
            audit_summary.append({'pack_id': pack_id, 'reason': 'unverified'})
            blocked_count += 1
            continue

        if not _is_supported_evidence_source(evidence_source):
            audit_summary.append({'pack_id': pack_id, 'reason': 'unsupported_evidence_source'})
            blocked_count += 1
            continue

        if payload_hash is None or payload_hash == '':
            audit_summary.append({'pack_id': pack_id, 'reason': 'missing_hash'})
            blocked_count += 1
            continue

        expected_hash = _compute_payload_hash(pack_id, terminal_id, owner, payload)
        if not hmac.compare_digest(str(payload_hash).lower(), expected_hash):
            audit_summary.append({'pack_id': pack_id, 'reason': 'hash_mismatch'})
            blocked_count += 1
            continue

        rankable_events.append(event)
        audit_summary.append({'pack_id': pack_id, 'reason': 'accepted'})

    return {
        'rankable_count': len(rankable_events),
        'blocked_count': blocked_count,
        'rankable_events': rankable_events,
        'audit_summary': audit_summary,
    }
