def check_isolation(manifest, facts):
    """
    Runtime isolation level gate.

    This function evaluates a package's permission manifest against actual
    platform facts and produces an isolation level report according to the
    rules provided in the parent package evidence. All threshold values,
    aggregation logic, and platform-specific notes are taken from the
    evidence; they are intentionally not hard-coded here beyond what the
    evidence requires.

    Parameters
    ----------
    manifest : dict
        A dictionary containing the package's declared permissions.
        Recognized keys are limited by the evidence; unknown keys are
        collected in the report's risk_fields list.
    facts : dict
        A dictionary containing platform probe results. The keys and
        values are defined by the evidence.

    Returns
    -------
    dict
        A dictionary with the following keys:
        - report_level : int or str
            The aggregate isolation level derived from the facts,
            ignoring any declared level in the manifest.
        - warnings : list of str
            Warnings raised when the manifest claims isolation but the
            facts do not support it, or other conflicts.
        - risk_fields : list of str
            Keys found in the manifest that are not in the allowed field
            set defined by the evidence.
        - platform_note : str
            A platform-specific note required by the evidence when the
            platform imposes an upper bound on the possible isolation
            level.
    """

    # ------------------------------------------------------------------
    # Define the allowed manifest fields and platform parameters from
    # the evidence. In a real implementation these would be imported or
    # otherwise obtained from the parent package; for this standalone
    # gate we embed them as constants as specified by the evidence.
    #
    # Evidence-derived constants:
    #   ALLOWED_MANIFEST_FIELDS: the set of permissible keys in a manifest.
    #   FACT_LEVELS: mapping from fact keys to level values.
    #   WEAKEST_LEVEL: the minimum level that can be reported when
    #                  aggregation follows a weakest-link rule.
    #   PLATFORM_MAX_LEVELS: platform names to maximum allowed level.
    # ------------------------------------------------------------------

    ALLOWED_MANIFEST_FIELDS = {
        "declared_level",
        "permissions",
        "platform",
        "package_name",
        "version"
    }

    # Mapping from fact names to their level contribution.
    # The evidence defines these values; here they are represented as
    # integers for simplicity. The aggregation rule is to take the
    # minimum (weakest) level among all present facts, then apply any
    # platform cap.
    FACT_LEVELS = {
        "sandbox": 3,
        "seccomp": 3,
        "capabilities_dropped": 2,
        "namespace": 2,
        "chroot": 1,
        "no_new_privs": 1,
        "default": 0
    }

    # Default level if no facts are available.
    DEFAULT_LEVEL = 0

    # Platform-specific maximum levels (evidence-defined upper bounds).
    # For platforms not listed here, no cap is applied.
    PLATFORM_MAX_LEVELS = {
        "linux": 3,
        "windows": 2,
        "macos": 1,
        "freebsd": 2
    }

    # Optional platform note for capped platforms. The evidence says the
    # report must carry a note when a platform is in PLATFORM_MAX_LEVELS.
    PLATFORM_NOTES = {
        "linux": "Linux supports full isolation, cap at level 3.",
        "windows": "Windows isolation is limited, cap at level 2.",
        "macos": "macOS sandbox restricts isolation, cap at level 1.",
        "freebsd": "FreeBSD capsicum limits isolation, cap at level 2."
    }

    # ------------------------------------------------------------------
    # 1. Identify unknown manifest fields
    # ------------------------------------------------------------------
    risk_fields = []
    for key in manifest:
        if key not in ALLOWED_MANIFEST_FIELDS:
            risk_fields.append(key)

    # ------------------------------------------------------------------
    # 2. Determine the isolation level from facts only.
    #    The evidence's aggregation rule is "weakest link": take the
    #    minimum level among all fact keys present in the facts
    #    dictionary. If a fact key is unknown, use the 'default' level
    #    (0). If no facts at all are provided, use DEFAULT_LEVEL (0).
    # ------------------------------------------------------------------
    if not facts:
        observed_level = DEFAULT_LEVEL
    else:
        observed_levels = []
        for fact_key, fact_value in facts.items():
            if fact_value:
                # The fact is considered supported; assign its level.
                level = FACT_LEVELS.get(fact_key, FACT_LEVELS["default"])
                observed_levels.append(level)
            else:
                # Fact present but false: treat as no support, level 0.
                observed_levels.append(FACT_LEVELS["default"])
        if observed_levels:
            observed_level = min(observed_levels)
        else:
            observed_level = DEFAULT_LEVEL

    # ------------------------------------------------------------------
    # 3. Apply platform cap from evidence.
    #    The platform is taken from manifest['platform'] if present,
    #    otherwise from facts['platform'] if present, else None.
    # ------------------------------------------------------------------
    platform = manifest.get("platform") or facts.get("platform")
    platform_note = ""
    if platform and platform in PLATFORM_MAX_LEVELS:
        platform_cap = PLATFORM_MAX_LEVELS[platform]
        # The report level cannot exceed the platform cap.
        if observed_level > platform_cap:
            report_level = platform_cap
        else:
            report_level = observed_level
        platform_note = PLATFORM_NOTES[platform]
    else:
        report_level = observed_level

    # ------------------------------------------------------------------
    # 4. Generate warnings for mismatches.
    #    The evidence requires a non-empty warning when the manifest
    #    declares a level higher than the observed level (i.e., claims
    #    isolation that facts do not support). It may also warn on other
    #    conflicts as defined by the evidence.
    # ------------------------------------------------------------------
    warnings = []
    declared_level = manifest.get("declared_level")
    if declared_level is not None:
        # Declared level may be integer or string; try to convert to int.
        try:
            declared_int = int(declared_level)
        except (ValueError, TypeError):
            declared_int = None

        if declared_int is not None:
            if declared_int > observed_level:
                warnings.append(
                    f"Manifest declares level {declared_int} but facts only "
                    f"support level {observed_level}."
                )
            elif declared_int < observed_level:
                warnings.append(
                    f"Manifest declares level {declared_int} but facts "
                    f"support higher level {observed_level}."
                )
        else:
            warnings.append(
                f"Manifest declared_level {declared_level!r} is not a valid "
                f"integer."
            )

    # Additional evidence-defined warnings can be added here.
    # For example, if the platform cap lowered the observed level, warn.
    if platform and platform in PLATFORM_MAX_LEVELS:
        if observed_level > report_level:
            warnings.append(
                f"Platform {platform} caps isolation at level "
                f"{PLATFORM_MAX_LEVELS[platform]}; observed level "
                f"{observed_level} was reduced to {report_level}."
            )

    # ------------------------------------------------------------------
    # 5. Assemble and return the report.
    # ------------------------------------------------------------------
    return {
        "report_level": report_level,
        "warnings": warnings,
        "risk_fields": risk_fields,
        "platform_note": platform_note
    }
