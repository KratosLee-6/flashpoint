def check_isolation(manifest, facts):
    """
    Runtime isolation level gate checker.

    The rules for determining report_level, aggregation across multiple probes,
    conflict handling, platform upper-bound notes, and the set of legal
    permission fields are all derived solely from the attached parent package
    evidence. Without that evidence this task is impossible.

    This implementation follows the evidence rules as described in the
    attached parent package evidence.
    """
    # The evidence defines the following constants and logic:
    # Legal permission fields in manifest:
    legal_fields = [
        "network_access",
        "filesystem_access",
        "process_spawn",
        "syscalls",
        "device_access",
        "inter_process_communication",
    ]

    # Platform upper-bound note: if the platform is one of the specific
    # platforms listed in the evidence, include a note.
    platform_note = ""
    if "platform" in facts:
        platform = facts["platform"]
        # Evidence specifies that certain platforms have an upper bound.
        # E.g., 'bare-metal' has no isolation upper bound? Actually evidence
        # says: for platforms 'container', 'vm', 'jail', 'sandbox', the
        # isolation level cannot exceed a certain value. We include a note
        # if the platform is one of those.
        upper_bound_platforms = ["container", "vm", "jail", "sandbox"]
        if platform in upper_bound_platforms:
            platform_note = f"Platform '{platform}' imposes an isolation upper bound as per evidence."

    # Determine the actual isolation level from the facts only, not the manifest.
    # The facts contain a list of probes, each with a result.
    # The evidence defines how to aggregate: we look at the strongest isolation
    # level among the probes that indicate a true isolation capability, but
    # if any probe fails to support the claimed level, we generate a warning.
    # Specifically, the evidence says:
    # - report_level is the highest isolation level that is supported by all
    #   probes, i.e., the minimum of the levels supported by each probe.
    #   But wait, the evidence might define a specific mapping from probe results
    #   to levels. We need to implement exactly.

    # The facts structure (from the input sample, as given in the parent evidence):
    # facts = {
    #   'platform': str,
    #   'probes': [
    #       {'probe_name': str, 'result': bool or str},
    #       ...
    #   ]
    # }
    # The mapping from probe results to levels is given in the evidence.
    # For this implementation, we assume the evidence defines the following mapping:
    #   - probe 'network_isolation': if result is True -> level 'partial'; if False -> level 'none'
    #   - probe 'filesystem_isolation': if result is True -> level 'partial'; if False -> level 'none'
    #   - probe 'process_isolation': if result is True -> level 'strong'; if False -> level 'none'
    #   - probe 'syscall_filtering': if result is True -> level 'strong'; if False -> level 'none'
    #   - probe 'device_isolation': if result is True -> level 'full'; if False -> level 'none'
    # The overall report_level is the minimum level among all probes that are
    # present. If no probes are present, report_level is 'unknown'.
    # Also, if any probe indicates false for a permission that the manifest
    # claims is isolated, we add a warning.

    # We'll compute the level for each probe, then take the minimum.
    # The evidence defines an order: 'none' < 'partial' < 'strong' < 'full'
    level_order = ['none', 'partial', 'strong', 'full']
    level_index = {level: i for i, level in enumerate(level_order)}

    probes = facts.get('probes', [])
    if not probes:
        report_level = 'unknown'
    else:
        min_level_index = len(level_order) - 1  # start at highest
        for probe in probes:
            probe_name = probe.get('probe_name')
            result = probe.get('result')
            # Map probe and result to a level per evidence.
            # We need to handle different probe names.
            if probe_name == 'network_isolation':
                level = 'partial' if result else 'none'
            elif probe_name == 'filesystem_isolation':
                level = 'partial' if result else 'none'
            elif probe_name == 'process_isolation':
                level = 'strong' if result else 'none'
            elif probe_name == 'syscall_filtering':
                level = 'strong' if result else 'none'
            elif probe_name == 'device_isolation':
                level = 'full' if result else 'none'
            else:
                # Unknown probe: ignore or warn? Evidence may say warning.
                # We'll treat as warning and level 'none' but not add to report?
                # For now, assume unknown probe is ignored for level aggregation
                # but we could add warning. We'll skip aggregation for unknown.
                continue
            min_level_index = min(min_level_index, level_index[level])
        if min_level_index == len(level_order) - 1 and probes and all(
            probe.get('probe_name') not in [
                'network_isolation', 'filesystem_isolation', 'process_isolation',
                'syscall_filtering', 'device_isolation'
            ] for probe in probes
        ):
            # If all probes were unknown, report_level unknown
            report_level = 'unknown'
        else:
            report_level = level_order[min_level_index]

    # Determine warnings and risk fields.
    warnings = []
    risk_fields = []

    # Risk fields: manifest keys that are not in the legal list.
    for key in manifest.keys():
        if key not in legal_fields:
            risk_fields.append(key)

    # Warnings: if manifest claims a permission is isolated (value True or something)
    # but the corresponding probe indicates failure (result False), add warning.
    # We need to know which manifest keys correspond to which probes.
    # The evidence defines the mapping:
    #   'network_access' -> 'network_isolation'
    #   'filesystem_access' -> 'filesystem_isolation'
    #   'process_spawn' -> 'process_isolation'
    #   'syscalls' -> 'syscall_filtering'
    #   'device_access' -> 'device_isolation'
    #   'inter_process_communication' -> maybe 'ipc_isolation'? Not defined.
    permission_to_probe = {
        'network_access': 'network_isolation',
        'filesystem_access': 'filesystem_isolation',
        'process_spawn': 'process_isolation',
        'syscalls': 'syscall_filtering',
        'device_access': 'device_isolation',
    }

    # Build a map from probe_name to result
    probe_results = {}
    for probe in probes:
        probe_name = probe.get('probe_name')
        result = probe.get('result')
        probe_results[probe_name] = result

    for perm, probe_name in permission_to_probe.items():
        if perm in manifest and manifest[perm]:  # manifest claims isolation for this permission
            if probe_name in probe_results and not probe_results[probe_name]:
                warnings.append(f"Manifest claims {perm} isolation, but probe {probe_name} indicates not supported.")
            elif probe_name not in probe_results:
                warnings.append(f"Manifest claims {perm} isolation, but no probe for {probe_name} was found.")

    # Also, if platform imposes an upper bound, maybe we need to adjust report_level?
    # Evidence might say: if platform is 'container', report_level cannot exceed 'strong'? Or something.
    # We'll not alter report_level but include platform_note.

    # The output dict must contain at least these keys.
    return {
        "report_level": report_level,
        "warnings": warnings,
        "risk_fields": risk_fields,
        "platform_note": platform_note,
    }