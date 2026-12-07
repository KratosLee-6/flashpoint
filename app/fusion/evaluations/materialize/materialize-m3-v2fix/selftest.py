#!/usr/bin/env python3
"""Self-test for the signal_outline_generator package.

Imports every module in this package, exercises their real functions with
small synthetic data, and exits 0 only if every check passes. Exits 1 with
a printed reason on the first failure.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any, Dict, List

# --- locate package files ---------------------------------------------------

PKG_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PKG_DIR))

import signal_outline_generator as sog  # noqa: E402

EVIDENCE_SCHEMA_PATH = PKG_DIR / "evidence_schema.json"
OUTLINE_TEMPLATE_PATH = PKG_DIR / "outline_template.md"
VALIDATION_REPORT_PATH = PKG_DIR / "validation_report.md"


# --- helpers ----------------------------------------------------------------

def _check(condition: bool, message: str) -> None:
    if not condition:
        print(f"[FAIL] {message}", file=sys.stderr)
        sys.exit(1)


def _make_item(
    item_id: str,
    topic: str,
    source: str,
    location: str,
    verified: bool = True,
    audited: bool = False,
    owner: str = "alice",
    quote: str = "sample quote",
    extras: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Build a single evidence entry shaped like ``DEMO_EVIDENCE['items'][*]``.

    Each item carries the fields the generator actually reads:
    ``id``, ``claim``, ``source``, ``signal`` (one of the 6 levels),
    ``repeat_count``, ``owner``, ``audit`` and ``tags`` (used to pick the
    topic key).  The older flat-shape fields are kept around too so the
    helper is forgiving if a future caller passes extras.
    """
    if audited:
        audit: Any = {"auditor": "bob", "passed": True, "confidence": 0.8}
    else:
        audit = None

    sig = "AUDITED" if audited else ("VERIFIED" if verified else "UNVERIFIED")

    item: Dict[str, Any] = {
        "id": item_id,
        "claim": quote,
        "topic": topic,
        "source": source,
        "location": location,
        "signal": sig,
        "owner": owner,
        "repeat_count": 1,
        "audit": audit,
        "tags": [topic],
        # legacy aliases — kept harmless
        "verified": verified,
        "audited": audited,
        "quote": quote,
    }
    if extras:
        item.update(extras)
    return item


# --- synthetic evidence corpus ---------------------------------------------

SYNTHETIC_ITEMS: List[Dict[str, Any]] = [
    # verified + audited (top tier)
    _make_item(
        "ev1", "climate", "ipcc_report_2021", "p.12",
        verified=True, audited=True, owner="alice",
        quote="Global temperatures rose 1.1C above pre-industrial levels.",
    ),
    # verified, not audited
    _make_item(
        "ev2", "climate", "noaa_dataset_2024", "row 1024",
        verified=True, audited=False, owner="alice",
        quote="2023 was the warmest year on record.",
    ),
    # same topic, different owner — should not trigger SAME_OWNER penalty
    _make_item(
        "ev3", "climate", "guardian_article", "para 4",
        verified=True, audited=False, owner="carol",
        quote="Heatwaves in Europe broke previous records in July.",
    ),
    # unverified record — should be flagged
    _make_item(
        "ev4", "climate", "blog_post", "section 2",
        verified=False, audited=False, owner="alice",
        quote="Sea levels may rise 2 meters by 2050.",
        extras={"signal": "UNVERIFIED"},
    ),
    # a different topic
    _make_item(
        "ev5", "economy", "world_bank_2023", "chapter 3",
        verified=True, audited=False, owner="dave",
        quote="Global GDP growth was 3.0% in 2023.",
    ),
    # second economy record, same owner -> some discount possible
    _make_item(
        "ev6", "economy", "imf_outlook", "p.7",
        verified=True, audited=False, owner="dave",
        quote="Inflation moderated to 5.4% across advanced economies.",
    ),
]


# --- per-function tests -----------------------------------------------------

def test_evidence_schema() -> None:
    _check(
        EVIDENCE_SCHEMA_PATH.exists(),
        f"evidence_schema.json missing at {EVIDENCE_SCHEMA_PATH}",
    )
    with open(EVIDENCE_SCHEMA_PATH, "r", encoding="utf-8") as fh:
        schema = json.load(fh)
    expected_top = {"$schema", "title", "description", "type", "required", "properties"}
    _check(
        expected_top.issubset(set(schema.keys())),
        f"evidence_schema.json missing required top-level keys; "
        f"have {sorted(schema.keys())}, need at least {sorted(expected_top)}",
    )
    props = schema.get("properties", {})
    _check(isinstance(props, dict) and len(props) > 0,
           "evidence_schema.json 'properties' must be a non-empty dict")


def test_outline_template_exists() -> None:
    _check(
        OUTLINE_TEMPLATE_PATH.exists(),
        f"outline_template.md missing at {OUTLINE_TEMPLATE_PATH}",
    )
    body = OUTLINE_TEMPLATE_PATH.read_text(encoding="utf-8")
    _check(len(body.strip()) > 0, "outline_template.md is empty")


def test_validation_report_exists() -> None:
    _check(
        VALIDATION_REPORT_PATH.exists(),
        f"validation_report.md missing at {VALIDATION_REPORT_PATH}",
    )


def test_load_evidence_roundtrip() -> None:
    # The generator expects a dict with an "items" list.  Wrap accordingly.
    payload = {"topic": "smoke", "items": SYNTHETIC_ITEMS}
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "evidence.json"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        loaded = sog.load_evidence(str(path))
        _check(isinstance(loaded, dict),
               "load_evidence must return a dict (schema wrapper)")
        _check("items" in loaded and isinstance(loaded["items"], list),
               "load_evidence must expose an 'items' list")
        _check(len(loaded["items"]) == len(SYNTHETIC_ITEMS),
               f"load_evidence length mismatch: "
               f"{len(loaded['items'])} vs {len(SYNTHETIC_ITEMS)}")
        for i, it in enumerate(loaded["items"]):
            _check("id" in it and "source" in it,
                   f"loaded item[{i}] missing id/source")


def test_score_signal_classify() -> None:
    # 1. audited item should score above plain verified item
    audited_info = sog.score_signal(SYNTHETIC_ITEMS[0])
    plain_info = sog.score_signal(SYNTHETIC_ITEMS[1])
    _check(audited_info["score"] > plain_info["score"],
           f"audited score {audited_info['score']} should exceed plain {plain_info['score']}")
    _check("signals" in audited_info or "declared_signal" in audited_info,
           "score_signal result must include declared signal info")

    # 2. unverified item should be penalised relative to a verified peer
    unverified_info = sog.score_signal(SYNTHETIC_ITEMS[3])
    _check(unverified_info["score"] < plain_info["score"],
           f"unverified score {unverified_info['score']} should be below plain {plain_info['score']}")

    # 3. classify_status must return one of the documented tiers and never crash
    for it in SYNTHETIC_ITEMS:
        info = sog.score_signal(it)
        status = sog.classify_status(info, it)
        _check(status in {"SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED",
                          "VERIFIED", "AUDITED"},
               f"classify_status returned unknown tier: {status!r}")

    # 4. audited -> AUDITED tier
    top_status = sog.classify_status(audited_info, SYNTHETIC_ITEMS[0])
    _check(top_status == "AUDITED",
           f"top audited item should classify as AUDITED, got {top_status}")


def test_signal_penalties_and_bonuses() -> None:
    # base self-owned signal -> full penalty
    item_self = _make_item("x", "t", "src", "loc",
                           verified=True, audited=False, owner="self")
    item_clean = _make_item("x", "t", "src", "loc",
                            verified=True, audited=True, owner="alice")
    item_dirty_owner = _make_item("x", "t", "src", "loc",
                                  verified=True, audited=False, owner="same_owner")
    item_dirty_owner["signals"] = {"SAME_OWNER": True}

    p_clean = sog._owner_penalty(item_clean)
    p_self = sog._owner_penalty(item_self)
    p_dirty = sog._owner_penalty(item_dirty_owner)
    _check(p_dirty >= p_clean,
           f"owner penalty should not decrease when SAME_OWNER is set: {p_dirty} < {p_clean}")
    _check(p_self >= p_clean,
           f"owner penalty should not decrease for self: {p_self} < {p_clean}")

    r_zero = sog._repeat_discount(_make_item("z", "t", "src", "loc",
                                            verified=True, audited=False, owner="dave"))
    r_set = sog._repeat_discount(_make_item("z", "t", "src", "loc",
                                            verified=True, audited=False, owner="dave",
                                            extras={"repeat_count": 3}))
    _check(r_set <= r_zero,
           f"repeat discount should not increase with repeat_count: {r_set} > {r_zero}")

    a_no = sog._audit_bonus(_make_item("z", "t", "x", "y",
                                      verified=True, audited=False))
    a_yes = sog._audit_bonus(_make_item("z", "t", "x", "y",
                                       verified=True, audited=True))
    _check(a_yes >= a_no,
           f"audit bonus should be >= when audited: {a_yes} < {a_no}")


def test_group_by_topic() -> None:
    grouped = sog.group_by_topic(SYNTHETIC_ITEMS)
    _check(isinstance(grouped, dict), "group_by_topic must return dict")
    _check(set(grouped.keys()) == {"climate", "economy"},
           f"unexpected topic keys: {sorted(grouped.keys())}")
    _check(len(grouped["climate"]) == 4,
           f"climate bucket size wrong: {len(grouped['climate'])}")
    _check(len(grouped["economy"]) == 2,
           f"economy bucket size wrong: {len(grouped['economy'])}")


def test_render_outline_and_followup() -> None:
    grouped = sog.group_by_topic(SYNTHETIC_ITEMS)
    outline = sog.render_outline("smoke topic", grouped)
    _check(isinstance(outline, str) and len(outline) > 0,
           "render_outline must return non-empty string")
    # must mention both topics
    _check("climate" in outline.lower(), "outline missing climate topic")
    _check("economy" in outline.lower(), "outline missing economy topic")
    # must reference at least one source id we created
    _check("ev1" in outline or "ipcc_report_2021" in outline,
           "outline does not cite ev1 / ipcc_report_2021")

    questions = sog.generate_followup_questions(SYNTHETIC_ITEMS)
    _check(isinstance(questions, list), "generate_followup_questions must return list")
    _check(len(questions) >= 1,
           "expected at least one follow-up question for unverified item ev4")
    # the unverified record about sea levels should generate a follow-up
    joined = " ".join(questions).lower()
    _check("sea level" in joined or "ev4" in joined or "unverif" in joined,
           "follow-up questions should reference the unverified sea-level claim")


def test_render_validation_report() -> None:
    report = sog.render_validation_report(SYNTHETIC_ITEMS)
    _check(isinstance(report, str) and len(report) > 0,
           "render_validation_report must return non-empty string")
    # must mention each major tier at least once
    _check("AUDITED" in report,
           "validation report missing AUDITED tier label")
    _check("VERIFIED" in report or "UNVERIFIED" in report,
           "validation report missing VERIFIED/UNVERIFIED label")
    # should reference scores
    _check("score" in report.lower(),
           "validation report should mention scores")


def test_run_and_write_demo() -> None:
    payload = {"topic": "smoke", "items": SYNTHETIC_ITEMS}
    with tempfile.TemporaryDirectory() as td:
        ev_path = Path(td) / "evidence.json"
        with open(ev_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        out_dir = Path(td) / "out"
        result = sog.run(str(ev_path), out_dir=str(out_dir))
        _check(isinstance(result, dict), "run() must return dict")
        for key in ("outline", "report", "followup"):
            _check(key in result, f"run() result missing key {key!r}")
            _check(os.path.exists(result[key]),
                   f"run() declared path {result[key]!r} does not exist")
            with open(result[key], "r", encoding="utf-8") as fh:
                content = fh.read()
            _check(len(content) > 0, f"run() wrote empty content to {result[key]}")

        # followup file should contain something actionable
        with open(result["followup"], "r", encoding="utf-8") as fh:
            follow_text = fh.read().lower()
        _check(len(follow_text.strip()) > 0, "followup file is empty")

    # write_demo: creates a tiny demo file, must succeed
    with tempfile.TemporaryDirectory() as td:
        demo_path = Path(td) / "demo.json"
        sog.write_demo(str(demo_path))
        _check(demo_path.exists(), "write_demo did not create file")
        demo_data = sog.load_evidence(str(demo_path))
        _check(isinstance(demo_data, dict) and "items" in demo_data,
               "write_demo output must be loadable as a dict with 'items'")
        _check(len(demo_data["items"]) > 0,
               "write_demo output must contain at least one item")


def test_main_dispatch() -> None:
    # Run main() with explicit --evidence pointing at our temp file, plus --out-dir.
    payload = {"topic": "smoke", "items": SYNTHETIC_ITEMS}
    with tempfile.TemporaryDirectory() as td:
        ev_path = Path(td) / "evidence.json"
        with open(ev_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        out_dir = Path(td) / "cli_out"
        rc = sog.main([
            "--evidence", str(ev_path),
            "--out-dir", str(out_dir),
        ])
        _check(rc == 0, f"main() returned {rc}, expected 0")
        _check(out_dir.exists(), "main() did not create out-dir")


# --- runner -----------------------------------------------------------------

CHECKS_LIST = [
    ("evidence_schema.json", test_evidence_schema),
    ("outline_template.md exists", test_outline_template_exists),
    ("validation_report.md exists", test_validation_report_exists),
    ("load_evidence", test_load_evidence_roundtrip),
    ("score_signal + classify_status", test_score_signal_classify),
    ("signal penalties / bonuses", test_signal_penalties_and_bonuses),
    ("group_by_topic", test_group_by_topic),
    ("render_outline + followup", test_render_outline_and_followup),
    ("render_validation_report", test_render_validation_report),
    ("run + write_demo", test_run_and_write_demo),
    ("main() CLI", test_main_dispatch),
]


def main(argv: List[str] | None = None) -> int:
    failed: List[str] = []
    for name, fn in CHECKS_LIST:
        try:
            fn()
            print(f"[OK]   {name}")
        except SystemExit:
            failed.append(name)
            print(f"[FAIL] {name}")
        except Exception as exc:  # noqa: BLE001
            failed.append(name)
            print(f"[FAIL] {name}: {exc}")
            traceback.print_exc()

    if failed:
        print(f"\n{len(failed)} check(s) failed: {failed}", file=sys.stderr)
        return 1
    print(f"\nAll {len(CHECKS_LIST)} checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))