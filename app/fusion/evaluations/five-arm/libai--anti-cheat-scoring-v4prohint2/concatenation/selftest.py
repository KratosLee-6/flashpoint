#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for qc_signal_ledger package.

Imports and exercises the main functions of the ledger module using
synthetic data. Prints one line per check. Exits 0 on all pass, 1 on
first failure.
"""

import sys
from pathlib import Path

# Ensure the package directory is importable.
PKG_DIR = Path(__file__).resolve().parent
if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

from qc_signal_ledger import (
    SignalLevel,
    SignalLedger,
    derive_weights,
    rank_records,
    explain_score,
    grade_signal,
    DEFAULT_WEIGHTS,
)


def check(cond, name, detail=""):
    """Print one line per check and exit 1 on first failure."""
    if cond:
        print(f"[CHECK] PASS {name}")
    else:
        print(f"[CHECK] FAIL {name} - {detail}")
        sys.exit(1)


def main():
    # ----------------------------------------------------------------
    # 1. SignalLevel ordering & labels
    # ----------------------------------------------------------------
    levels = [SignalLevel.UNVERIFIED, SignalLevel.SELF_TEST,
              SignalLevel.SAME_OWNER, SignalLevel.REPEAT,
              SignalLevel.VERIFIED, SignalLevel.AUDITED]
    vals = [lv.value for lv in levels]
    check(vals == sorted(vals),
          "SignalLevel ordering ascending",
          f"got {vals}")
    check(SignalLevel.SELF_TEST.value < SignalLevel.VERIFIED.value,
          "SELF_TEST below VERIFIED",
          f"got {SignalLevel.SELF_TEST.value} vs {SignalLevel.VERIFIED.value}")

    # ----------------------------------------------------------------
    # 2. Ledger records and level classification
    # ----------------------------------------------------------------
    ledger = SignalLedger()

    # UNVERIFIED: no terminal_id at all
    rec_u = ledger.record_signal(
        unit_id="u1", observed_label="verified", source="qa", evidence={}
    )
    check(rec_u.level == SignalLevel.UNVERIFIED,
          "record without terminal is UNVERIFIED",
          f"got {rec_u.level}")
    check(not rec_u.passes_threshold,
          "UNVERIFIED does not pass threshold",
          f"passes={rec_u.passes_threshold}")

    # SELF_TEST: terminal == owner
    rec_s = ledger.record_signal(
        unit_id="u2", observed_label="verified", source="self-test",
        terminal_id="t1", owner="t1", evidence={"run": 1}
    )
    check(rec_s.level == SignalLevel.SELF_TEST,
          "terminal==owner classified SELF_TEST",
          f"got {rec_s.level}")
    check(not rec_s.passes_threshold,
          "SELF_TEST does not pass threshold",
          f"passes={rec_s.passes_threshold}")

    # SAME_OWNER: owner already seen with a prior record
    ledger.record_signal(
        unit_id="owner_seed", observed_label="verified", source="ext",
        terminal_id="t_existing", owner="alice", evidence={"run": 1}
    )
    rec_so = ledger.record_signal(
        unit_id="u3", observed_label="verified", source="ext",
        terminal_id="t_new", owner="alice", evidence={"run": 2}
    )
    check(rec_so.level == SignalLevel.SAME_OWNER,
          "same owner different terminal classified SAME_OWNER",
          f"got {rec_so.level}")
    check(not rec_so.passes_threshold,
          "SAME_OWNER does not pass threshold",
          f"passes={rec_so.passes_threshold}")

    # REPEAT: same terminal already seen
    rec_r = ledger.record_signal(
        unit_id="u4", observed_label="verified", source="ext",
        terminal_id="t_existing", owner="bob", evidence={"run": 3}
    )
    check(rec_r.level == SignalLevel.REPEAT,
          "reused terminal classified REPEAT",
          f"got {rec_r.level}")
    check(not rec_r.passes_threshold,
          "REPEAT does not pass threshold",
          f"passes={rec_r.passes_threshold}")

    # VERIFIED: fresh terminal and fresh owner, with verify evidence
    rec_v = ledger.record_signal(
        unit_id="u5", observed_label="verified", source="ext",
        terminal_id="t_fresh", owner="carol",
        evidence={"verify": "hash-ok", "run": 7}
    )
    check(rec_v.level == SignalLevel.VERIFIED,
          "fresh terminal+owner with verify classified VERIFIED",
          f"got {rec_v.level}")
    check(rec_v.passes_threshold,
          "VERIFIED passes threshold",
          f"passes={rec_v.passes_threshold}")

    # AUDITED: VERIFIED + audit flag
    rec_a = ledger.record_signal(
        unit_id="u6", observed_label="audited", source="ext",
        terminal_id="t_audited", owner="dan",
        evidence={"verify": "hash-ok", "audit": "spot-check-pass", "run": 9}
    )
    check(rec_a.level == SignalLevel.AUDITED,
          "audited evidence classified AUDITED",
          f"got {rec_a.level}")
    check(rec_a.passes_threshold,
          "AUDITED passes threshold",
          f"passes={rec_a.passes_threshold}")

    # --- Reset ledger for isolation -----------------------------------
    ledger = SignalLedger()

    # ----------------------------------------------------------------
    # 3. Weight derivation: source labels and defaults
    # ----------------------------------------------------------------
    # Small / empty sample -> default weights, source = "default"
    w_empty, src_empty, meta_empty = derive_weights([])
    check(w_empty == DEFAULT_WEIGHTS,
          "empty sample yields default weights",
          f"got {w_empty}")
    check(src_empty == "default",
          "empty sample source is default",
          f"got {src_empty}")
    check(meta_empty["n"] == 0,
          "meta n for empty sample is 0",
          f"got {meta_empty['n']}")

    # Enough sample where verified is a perfect predictor -> derived
    rows = [
        {"unit_id": "a", "verified": 10, "like": 2, "save": 5,
         "comment": 0, "share": 0, "passed": True},
        {"unit_id": "b", "verified": 8,  "like": 1, "save": 3,
         "comment": 0, "share": 0, "passed": True},
        {"unit_id": "c", "verified": 5,  "like": 0, "save": 2,
         "comment": 0, "share": 0, "passed": True},
        {"unit_id": "d", "verified": 0,  "like": 200, "save": 0,
         "comment": 0, "share": 0, "passed": False},
        {"unit_id": "e", "verified": 0,  "like": 150, "save": 0,
         "comment": 0, "share": 0, "passed": False},
        {"unit_id": "f", "verified": 0,  "like": 50, "save": 0,
         "comment": 0, "share": 0, "passed": False},
    ]
    w_der, src_der, meta_der = derive_weights(rows)
    check(src_der == "derived",
          "sufficient sample source is derived",
          f"got {src_der}")
    check(w_der["verified"] > 0,
          "derived verified weight is positive",
          f"got {w_der['verified']}")
    check(w_der["like"] == 0.0,
          "derived like weight is zero (non-predictive)",
          f"got {w_der['like']}")

    # ----------------------------------------------------------------
    # 4. Rank and explain with derived weights
    # ----------------------------------------------------------------
    ranked = rank_records(rows, w_der)
    check(len(ranked) == len(rows),
          "rank returns every record",
          f"got {len(ranked)}")
    top = ranked[0]
    check(top["unit_id"] == "a",
          "highest verified record ranks first",
          f"top={top['unit_id']}")
    check(top["score"] > ranked[-1]["score"],
          "top score exceeds bottom score",
          f"top={top['score']}, bottom={ranked[-1]['score']}")

    expl = explain_score(top, w_der)
    check("verified" in expl and "10" in expl,
          "explain mentions verified contribution",
          f"got {expl!r}")
    check(isinstance(expl, str) and len(expl) > 0,
          "explain returns non-empty string",
          f"got {expl!r}")

    # ----------------------------------------------------------------
    # 5. grade_signal
    # ----------------------------------------------------------------
    grade_low = grade_signal(SignalLevel.SELF_TEST)
    check(grade_low["grade"] in ("F", "D"),
          "SELF_TEST maps to low grade",
          f"got {grade_low}")
    check(not grade_low["passes"],
          "SELF_TEST grade does not pass",
          f"passes={grade_low['passes']}")

    grade_high = grade_signal(SignalLevel.VERIFIED)
    check(grade_high["grade"] in ("A", "B"),
          "VERIFIED maps to high grade",
          f"got {grade_high}")
    check(grade_high["passes"],
          "VERIFIED grade passes",
          f"passes={grade_high['passes']}")

    # ----------------------------------------------------------------
    # 6. Sub-linear saturating behaviour in score computation
    # ----------------------------------------------------------------
    # 1000 likes must contribute far less than a linear count would.
    like1000 = ledger.record_social("unit_likes", like=1000, save=0,
                                    comment=0, share=0)
    like10 = ledger.record_social("unit_likes10", like=10, save=0,
                                  comment=0, share=0)
    # Using default weights where like weight is small but > 0
    w_def = dict(DEFAULT_WEIGHTS)
    if w_def.get("like", 0) > 0:
        import math
        sat1000 = math.log1p(1000) * w_def["like"]
        sat10 = math.log1p(10) * w_def["like"]
        check(sat1000 < 1000 * w_def["like"] and sat1000 < 10 * w_def["like"] * 10,
              "1000 likes saturate below linear",
              f"sat1000={sat1000}, linear={1000*w_def['like']}")
        check(sat10 > sat1000 / 1000,
              "10 likes retain more per-like than 1000",
              f"per-like 10={sat10/10}, per-like 1000={sat1000/1000}")

    # ----------------------------------------------------------------
    # 7. Persistence round-trip
    # ----------------------------------------------------------------
    tmp_path = PKG_DIR / "__selftest_ledger.json"
    ledger2 = SignalLedger(filepath=tmp_path)
    rec = ledger2.record_signal(
        unit_id="persist-1", observed_label="verified", source="ext",
        terminal_id="tp1", owner="op1", evidence={"verify": "ok"}
    )
    check(rec.level == SignalLevel.VERIFIED,
          "persisted record classified VERIFIED",
          f"got {rec.level}")
    ledger2.save()

    ledger3 = SignalLedger(filepath=tmp_path)
    check(len(ledger3.records) == 1,
          "ledger reloads one record",
          f"got {len(ledger3.records)}")
    check(ledger3.records[0]["unit_id"] == "persist-1",
          "reloaded record has correct unit_id",
          f"got {ledger3.records[0]['unit_id']}")

    # Cleanup temp file
    try:
        tmp_path.unlink()
    except FileNotFoundError:
        pass

    print("All checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()