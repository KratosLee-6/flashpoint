# Grade Mapping Specification

This file defines the auditable signal grade mapping used by the signal audit router (`signal_audit.py`) and the audit summary schema (`audit_summary_schema.json`).

All signal events are routed through exactly one grade. A grade is **not** a label applied by an operator; it is an outcome computed only after every required evidence check for that grade has been read and verified. If any required check is unread or fails, the signal is downgraded to `UNVERIFIED` and excluded from ranking.

## Grade Definitions

| Grade | Required checks | Evidence required | Failure destination |
|-------|-----------------|-------------------|---------------------|
| `SELF_TEST` | self-issued test judgment must be readable | self-test report + issuer terminal identity | `UNVERIFIED` |
| `SAME_OWNER` | existing owner record must be readable | prior owner ledger entry + matching owner id | `UNVERIFIED` |
| `REPEAT` | installed-state record must be readable | installation record for the same pack/terminal | `UNVERIFIED` |
| `UNVERIFIED` | no checks; zero weight permanently | none | terminal (cannot rank) |
| `VERIFIED` | verify output + hash must both be readable and match | verify command output, claimed hash, computed hash | `UNVERIFIED` |
| `AUDITED` | all of the above, plus audit ledger append readable | full evidence chain + prior audit records | `UNVERIFIED` |

## Routing Rules

1. Input signal claim is never trusted. A claimed `VERIFIED` or `AUDITED` grade enters the route only after evidence extraction.
2. Evidence extraction must produce:
   - `pack_id`
   - `terminal_id`
   - `owner`
   - `claimed_grade`
   - `evidence_sources` (list)
3. Missing `pack_id`, `terminal_id`, or `owner` immediately routes to `UNVERIFIED`.
4. Routing precedence:
   - If claimed `SELF_TEST` → check self-test report + issuer identity.
   - If claimed `SAME_OWNER` → check prior owner record.
   - If claimed `REPEAT` → check installed-state record.
   - If claimed `VERIFIED` → check verify output and hash match.
   - If claimed `AUDITED` → check all of the above plus audit ledger append.
5. Any unread check or missing evidence source makes the step ineffective; the signal stays at `UNVERIFIED`.
6. `UNVERIFIED` is terminal for this event and contributes no weight in ranking.

## Hash Policy

- Every `VERIFIED` or `AUDITED` signal must carry a claimed hash and a computed hash.
- Missing claimed hash → `UNVERIFIED`.
- Missing computed hash source → `UNVERIFIED`.
- Claimed hash != computed hash → `UNVERIFIED` and a failure entry appended to the audit summary as `hash_mismatch`.

## Judgment / Persistence Split

- Judgment: the current signal's grade is computed using only evidence from the current read cycle. It is never stored as a mutable tag.
- Persistence: each grade transition appends an immutable record to the audit ledger. Re-scoring after restart does not overwrite prior records.
- A signal once marked `UNVERIFIED` cannot later become `VERIFIED` by re-labeling; it requires a new complete evidence read.

## Threshold Checklist (QA)

Each signal must pass all of these before it may enter ranking:

1. Evidence: every required source was actually read.
2. Hash: claimed hash present and matches computed hash.
3. Grade: final grade is not `UNVERIFIED`.
4. Exclusions: signal is not in the exclude set (duplicate terminal in short window, blacklisted pack id).

If any check fails:
- First failure → return the signal for repair, up to 2 times.
- After 2 repair attempts still failing → append `manual_review_required` to the audit summary.

## Output Requirements

The router output must include:
- Sorted ranking (only signals whose final grade is not `UNVERIFIED`).
- Per-signal grade and evidence status.
- Audit summary generated per `audit_summary_schema.json`.
- List of failed items and unverified signals, with failure reason, not just a composite score.