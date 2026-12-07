# Delivery Report Template

This template is used to record the result of routing and auditing a signal event through the signal audit router. Every field must be completed; no field may be omitted or left as an adjective-only summary.

## 1. Event Identity

- **Signal ID**: `<unique signal event id>`
- **Pack ID**: `<pack_id>`
- **Terminal ID**: `<terminal_id>`
- **Owner**: `<owner identifier>`
- **Claimed Level**: `<SELF_TEST | SAME_OWNER | REPEAT | UNVERIFIED | VERIFIED | AUDITED>`
- **Evidence Source**: `<path, hash, or reference to the evidence record>`

## 2. Route Selection

The rule-selected audit route for this signal:

- **Selected Route**: `<route name>`
- **Required Checks**: `<list of every required check for this route>`

## 3. Evidence Gate Results

For each required check, report the raw result. No check may be summarized as “ok” without its evidence.

| Check | Required | Read | Evidence Present | Passed | Failure Reason |
|---|---|---|---|---|---|
| `<check name>` | yes/no | yes/no | yes/no | yes/no | `<empty or exact reason>` |

If any required check was not read, or evidence is missing, the signal must not advance to scoring.

## 4. Final Signal Level

- **Final Level After Audit**: `<one of the six levels>`
- **Entered Scoring**: `<yes | no>`
- **Block Reason**: `<empty or exact reason if blocked>`

UNVERIFIED or hash-missing claims must be blocked from entering scoring.

## 5. Ledger Append

- **Appended Audit Record**: `<ledger entry id or reference>`
- **Recomputed Score?**: `<no — always no>`
- **Judgment Step**: `<which step produced the judgment>`
- **Persistence Step**: `<which step persisted the audit record>`

Judgment and persistence are reported separately and never merged.

## 6. QA Checklist

Each item must be answered with the concrete value, not an adjective.

- Evidence present: `<yes/no — evidence id>`
- Hash present and matching: `<yes/no — expected hash / actual hash>`
- Level matches evidence: `<yes/no — claimed / audited>`
- Exclusion item found: `<none | exact exclusion>`
- Repair attempts used: `<0 | 1 | 2>`
- Outcome: `<passed | manual review>`

If a QA item fails, repair is allowed at most 2 times; after that the item is marked for manual review.

## 7. Scoring Output

Include the score item only if the signal entered scoring.

- **Score**: `<numeric value or empty>`
- **Rank Position**: `<position or empty>`
- **Per-Item Explanation**: `<exact reason for the score, referencing the evidence>`

## 8. Audit Summary

Give a summary that lists every unpassed item and every unverified signal. Do not provide only a composite score.

- **Unpassed Items**: `<list of exact items and reasons>`
- **Unverified Signals**: `<list of signal ids>`
- **Blocked Signals**: `<list of signal ids and block reasons>`
- **Signals Entered Scoring**: `<list of signal ids>`

## 9. Required Numbers and Unmodified Assertions

All numbers are given as raw values from the evidence record. Assertions are copied from the evidence without rewording.

- **Raw Claim Value**: `<exact value from evidence>`
- **Raw Hash**: `<exact hash from evidence>`
- **Raw Evidence Text**: `<exact text from evidence>`
- **Raw Score**: `<numeric score only>`
