#!/usr/bin/env python3
"""
runtime isolation level verification gate.

This module implements a single-function entry point, `check_isolation`, that
combines a package's declared permission manifest with probe facts gathered at
runtime from the current platform to produce an isolation level report.

All semantic rules (valid permission keys, level mapping from facts, weak-link
aggregation, conflict handling, platform notes) are taken from the parent
references in the project plan and are NOT documented here as creative design.
"""

from copy import deepcopy

# ---------------------------------------------------------------------------
# Constants from evidence references (A and B)
# ---------------------------------------------------------------------------

# A reference: allowed permission manifest keys (from 01-package-permission-design.md)
ALLOWED_KEYS = {
    "read",
    "write",
    "exec",
    "net",
    "env",
    "fs",
    "process",
    "tmp",
    "cgroup",
    "mount",
    "user",
    "cap",
}

# B reference: probe fact keys and level mapping
# In B SKILL.md, facts are collected via canary_probe per platform category:
# environmental sanitization, file read, network egress, process fencing.
# Each fact yields a per-category "level" (string like "none", "partial", "full").
# The overall level is the weakest among categories (weakest-link aggregation).

# A valid platform is detected in facts; the platform-specific cap is described
# in B SKILL.md line 274: true sandbox only on macOS (or similar), so the
# platform note reflects that upper bound.

# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def check_isolation(manifest, facts):
    """
    Evaluate package manifest declaration against runtime probing facts.

    Parameters
    ----------
    manifest : dict
        Declared permission fields (keys from ALLOWED_KEYS allowed, others risk).
    facts : dict
        Runtime probe facts, expected to include per-category levels and a
        platform identifier.

    Returns
    -------
    dict
        Keys:
        - report_level: weakest level across probed categories.
        - warnings: list of strings for declared isolation that contradicts probes.
        - risk_fields: list of manifest keys not in ALLOWED_KEYS.
        - platform_note: str, platform upper-bound note if applicable, else empty.

    Does NOT mutate manifest or facts.
    """
    # Work on deep copies to guarantee no mutation, though we don't modify anyway.
    manifest_copy = deepcopy(manifest)
    facts_copy = deepcopy(facts)

    # --- Step 1: Risk fields in manifest (keys outside ALLOWED_KEYS) ---
    risk_fields = [k for k in manifest_copy.keys() if k not in ALLOWED_KEYS]

    # --- Step 2: Determine platform and probe categories ---
    # The facts dict is expected to contain a structure like:
    # {
    #   "platform": "linux" | "darwin" | "windows",
    #   "probes": {
    #       "env_sanitized": {"level": "full"},
    #       "file_read": {"level": "partial"},
    #       "net_egress": {"level": "none"},
    #       "process_fence": {"level": "partial"}
    #   }
    # }
    # But the exact shape is defined by B's canary_probe. For robustness, we
    # inspect facts["probes"] if present; otherwise we may treat facts directly
    # as the per-category levels.

    # Determine per-category levels from facts.
    # Prefer facts["probes"] mapping category -> {"level": ...}
    levels = {}
    platform = facts_copy.get("platform", "unknown")

    probes = facts_copy.get("probes")
    if probes and isinstance(probes, dict):
        for category, info in probes.items():
            if isinstance(info, dict) and "level" in info:
                levels[category] = info["level"]
            else:
                # tolerate direct level value
                levels[category] = info
    else:
        # Fallback: facts may itself be a flat mapping of category to level
        for key, value in facts_copy.items():
            if key != "platform" and isinstance(value, (str, int, float)):
                levels[key] = value

    # If no probe levels present, cannot determine report_level.
    # According to B, must be empirically measured; we treat absence as "unknown".
    if not levels:
        report_level = "unknown"
    else:
        # Weakest-link aggregation: find the weakest level string.
        # Ordering: "full" > "partial" > "none". Any unknown is treated weakest.
        order = {"full": 3, "partial": 2, "none": 1}
        weakest = None
        weakest_val = None
        for cat, lvl in levels.items():
            if isinstance(lvl, int):
                # if integer, assume numeric ordering (lower is weaker)
                val = lvl
            else:
                val = order.get(str(lvl).lower(), 0)  # unknown -> weakest
            if weakest_val is None or val < weakest_val:
                weakest_val = val
                weakest = lvl
        report_level = weakest

    # --- Step 3: Conflict detection: declaration vs. measured ---
    warnings = []
    # For each declared permission that implies isolation capability,
    # compare with the corresponding probe level.
    # We define a mapping from manifest keys to probe categories:
    #   read -> file_read, write -> file_write (or file_read?), net -> net_egress,
    #   exec -> process_fence, env -> env_sanitized.
    # Based on A, manifest fields include high-level categories like 'net' with
    # values possibly non-empty (like a list of domains).
    # If a manifest field is declared to require isolation (e.g., net:out non-empty)
    # but the probe shows not fully isolated, that's a warning.
    key_to_probe = {
        "read": "file_read",
        "write": "file_write",
        "exec": "process_fence",
        "net": "net_egress",
        "env": "env_sanitized",
        "fs": "file_system",
        "process": "process_fence",
        "tmp": "tmp_isolation",
        "cgroup": "cgroup_isolation",
        "mount": "mount_isolation",
        "user": "user_isolation",
        "cap": "capabilities",
    }

    for key, value in manifest_copy.items():
        if key not in ALLOWED_KEYS:
            # already in risk_fields, no need for conflict warning, but could add
            continue
        # Determine if declaration expects isolation. Heuristic: if value is non-empty
        # (list, string, dict) or True, it declares a need.
        declared_need = False
        if isinstance(value, (list, dict, set)):
            if len(value) > 0:
                declared_need = True
        elif isinstance(value, str):
            if value.strip() != "" and value.strip().lower() not in ("false", "none", "null", "0"):
                declared_need = True
        elif isinstance(value, bool):
            declared_need = value
        elif isinstance(value, (int, float)):
            declared_need = value != 0

        if not declared_need:
            continue

        # Find corresponding probe category
        probe_cat = key_to_probe.get(key)
        if probe_cat is None:
            # no known probe mapping; skip conflict
            continue
        # Get measured level for that category, if present
        measured_level = levels.get(probe_cat)
        if measured_level is None:
            # try alternative key if map differs
            # maybe probe key uses same name
            measured_level = levels.get(key)
        if measured_level is None:
            # If no probe for this category, cannot verify, treat as potential gap
            # According to B, must have empirical facts; missing probe is a warning.
            warnings.append(f"No runtime probe for claimed permission '{key}'")
            continue

        # Check isolation strength: if declared need but measured level is not "full"
        # or equivalent strong isolation, then conflict.
        # Use B's notion: level "full" means full isolation, "partial" is weaker.
        if str(measured_level).lower() != "full":
            warnings.append(
                f"Permission '{key}' declared but measured isolation is '{measured_level}' (not full)"
            )

    # Additional conflict: if a category is measured as "none" but manifest claims
    # that category not needed? Not required, but could be informative.

    # --- Step 4: Platform note (B line 274: true sandbox only on macOS) ---
    platform_note = ""
    if platform.lower() in ("darwin", "macos", "osx"):
        platform_note = "macOS provides strongest sandbox; other platforms may have weaker isolation."
    elif platform.lower() == "linux":
        platform_note = "Linux isolation depends on kernel features (namespaces, cgroups); verify."
    elif platform.lower() == "windows":
        platform_note = "Windows sandbox limits are platform-specific; confirm capabilities."
    else:
        platform_note = "Unknown platform; isolation guarantees unsupported."

    # If report_level is not the strongest possible, note may be augmented.

    # --- Step 5: Return report ---
    report = {
        "report_level": report_level,
        "warnings": warnings,
        "risk_fields": risk_fields,
        "platform_note": platform_note,
    }
    return report
