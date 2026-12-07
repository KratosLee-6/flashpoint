"""manifest_consent_gate.py

Install-confirmation "human readable consent gate" for a single package
manifest (derived slice: manifest-consent-gate).

Design points carried over from the parent skill evidence:

* Positive permissions come from the manifest declaration, one human line
  per non-empty declared field.
* Negative claims are never backed by the declaration itself: a claim is
  only marked as verified when the static scan says so, otherwise it is
  rendered as unverified.
* Keys that are not part of the legal field set are surfaced as risk
  fields instead of being silently dropped.
* Default deny: no scan result (or a critical finding) means DENIED, never
  an implicit "yes".

The entrypoint never mutates its inputs.
"""

from __future__ import annotations

__all__ = [
    "render_install_consent",
    "perm_to_human",
    "claim_to_human",
    "LEGAL_MANIFEST_FIELDS",
    "LEGAL_PERMISSION_FIELDS",
]

# Literal markers used by the consent lines.
TICK = "\u2713"   # check mark for declared, positive permissions
CROSS = "\u2717"  # cross mark for negative claims verified by static scan
WARN = "!"        # negative claims that no scan has verified

DECISION_DENIED = "DENIED"
DECISION_WAITING_USER = "WAITING_USER"
DECISION_OK = "OK"

#: Manifest keys that are understood by the gate.  Anything else is a risk.
LEGAL_MANIFEST_FIELDS = frozenset({
    "name",
    "version",
    "permissions",
    "claims_neg",
    "description",
    "summary",
    "license",
    "author",
    "authors",
    "homepage",
    "repository",
    "keywords",
    "tags",
    "title",
    "id",
    "slug",
    "display_name",
    "displayName",
    "digest",
    "hash",
    "manifest_sha256",
    "sha256",
    "dependencies",
    "requires",
    "entrypoint",
    "engines",
})

#: Permission field names that are understood by the gate.
LEGAL_PERMISSION_FIELDS = frozenset({
    "read",
    "write",
    "read_files",
    "write_files",
    "read_dirs",
    "write_dirs",
    "files",
    "filesystem",
    "fs",
    "paths",
    "home",
    "ssh",
    "secrets",
    "credentials",
    "env",
    "environment",
    "network",
    "net",
    "connect",
    "connections",
    "hosts",
    "http",
    "https",
    "socket",
    "subprocess",
    "shell",
    "exec",
    "execute",
    "process",
    "system",
    "sysinfo",
    "clipboard",
    "camera",
    "microphone",
    "location",
    "contacts",
    "install_hooks",
    "postinstall",
    "preinstall",
    "hooks",
    "data_flow",
    "telemetry",
    "permissions",
    "capabilities",
    "read_file",
    "write_file",
    "read_path",
    "write_path",
    "network_hosts",
    "network_access",
    "file_access",
    "exec_access",
})

_PERMISSION_PREFIXES = (
    "read",
    "write",
    "net",
    "exec",
    "access",
    "connect",
    "send",
    "recv",
    "run",
    "spawn",
    "load",
    "open",
    "use",
)

_PERMISSION_SUFFIXES = (
    "_files",
    "_file",
    "_dirs",
    "_dir",
    "_paths",
    "_path",
    "_hosts",
    "_host",
    "_data",
    "_access",
)


def _as_text(value):
    """Render a permission / claim value as a single human readable string."""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return ", ".join(_as_text(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return ", ".join(_as_text(item) for item in sorted(value, key=str))
    if isinstance(value, dict):
        return ", ".join(
            "{key}: {value}".format(key=key, value=_as_text(item))
            for key, item in value.items()
        )
    if value is None:
        return "none"
    return str(value)


def _humanize_token(key):
    text = str(key).strip()
    for prefix in ("permission_", "perm_", "can_"):
        if text.lower().startswith(prefix):
            text = text[len(prefix):]
            break
    text = text.replace("_", " ").replace("-", " ")
    return " ".join(text.split())


def perm_to_human(key):
    """Turn a declared permission field name into a human phrase."""
    human = _humanize_token(key)
    return human or str(key)


def claim_to_human(claim):
    """Turn a negative claim into a human phrase (without the leading NOT)."""
    human = _humanize_token(claim)
    lowered = human.lower()
    for prefix in ("not ", "no ", "never ", "does not ", "doesn t "):
        if lowered.startswith(prefix):
            human = human[len(prefix):]
            break
    return human.strip() or str(claim)


def _is_known_permission(key):
    text = str(key).strip().lower().replace("-", "_")
    if not text:
        return True
    if text in LEGAL_PERMISSION_FIELDS:
        return True
    for prefix in _PERMISSION_PREFIXES:
        if text.startswith(prefix):
            return True
    for suffix in _PERMISSION_SUFFIXES:
        if text.endswith(suffix):
            return True
    return False


def _permission_items(manifest):
    """Return declared (key, value) permission pairs without touching input."""
    permissions = manifest.get("permissions")
    items = []
    if isinstance(permissions, dict):
        for key, value in permissions.items():
            items.append((str(key), value))
    elif isinstance(permissions, (list, tuple, set, frozenset)):
        for entry in permissions:
            if isinstance(entry, str):
                items.append((entry, True))
            elif isinstance(entry, (list, tuple)) and len(entry) == 2:
                items.append((str(entry[0]), entry[1]))
    elif isinstance(permissions, str) and permissions.strip():
        items.append((permissions.strip(), True))
    return items


def _is_declared(value):
    """A permission counts as declared only when its value is non-empty."""
    if value is None or value is False:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, frozenset, dict)):
        return len(value) > 0
    return True


def _negative_claims(manifest):
    claims = manifest.get("claims_neg")
    out = []
    if isinstance(claims, dict):
        for key, value in claims.items():
            if _is_declared(value):
                out.append(str(key))
    elif isinstance(claims, str):
        if claims.strip():
            out.append(claims.strip())
    elif isinstance(claims, (list, tuple)):
        for item in claims:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
    elif isinstance(claims, (set, frozenset)):
        for item in sorted(claims, key=str):
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
    return out


def _verified_claims(scan):
    """Claims the static scan has actually verified (never the declaration)."""
    if not isinstance(scan, dict):
        return frozenset()
    verified = scan.get("verified_neg")
    collected = set()
    if isinstance(verified, dict):
        for key, value in verified.items():
            if value:
                collected.add(str(key))
    elif isinstance(verified, (list, tuple, set, frozenset)):
        for entry in verified:
            collected.add(str(entry))
    elif isinstance(verified, str) and verified.strip():
        collected.add(verified.strip())
    return frozenset(collected)


def _risk_fields(manifest):
    """Collect manifest keys (and permission keys) outside the legal sets."""
    risks = []
    for key in manifest.keys():
        if key not in LEGAL_MANIFEST_FIELDS:
            risks.append(str(key))
    for key, _value in _permission_items(manifest):
        if not _is_known_permission(key):
            risks.append(key)
    seen = set()
    ordered = []
    for item in sorted(risks, key=str):
        if item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


def _decide(scan):
    """Default deny: no scan result means no consent, critical means deny."""
    if not isinstance(scan, dict) or not scan:
        return DECISION_DENIED
    if scan.get("critical"):
        return DECISION_DENIED
    if scan.get("denied") or scan.get("blocked"):
        return DECISION_DENIED
    for flag in ("consented", "user_consented", "consent", "approved"):
        if scan.get(flag) is True:
            return DECISION_OK
    return DECISION_WAITING_USER


def render_install_consent(manifest, scan=None):
    """Render the install confirmation for one package manifest.

    ``manifest`` is a dict with ``name`` / ``version`` / ``permissions`` and
    an optional ``claims_neg`` list.  ``scan`` is a dict with an optional
    ``verified_neg`` mapping (claim -> bool) and an optional ``critical``
    finding list, or ``None`` when no static scan is available.

    Returns ``{"lines": [...], "decision": str, "risk_fields": [...]}``.
    Neither ``manifest`` nor ``scan`` is modified.
    """
    manifest_dict = manifest if isinstance(manifest, dict) else {}

    name = manifest_dict.get("name")
    version = manifest_dict.get("version")
    if name and version:
        header = "I want to install {name} {version}.".format(
            name=name, version=version
        )
    elif name:
        header = "I want to install {name}.".format(name=name)
    else:
        header = "I want to install this package."

    lines = [header, "", "This package will:"]

    positive_count = 0
    for key, value in _permission_items(manifest_dict):
        if not _is_declared(value):
            continue
        human = perm_to_human(key)
        rendered = _as_text(value)
        if isinstance(value, bool):
            lines.append("  [{tick}] {human}".format(tick=TICK, human=human))
        else:
            lines.append(
                "  [{tick}] {human}: {value}".format(
                    tick=TICK, human=human, value=rendered
                )
            )
        positive_count += 1

    verified = _verified_claims(scan)
    claims = _negative_claims(manifest_dict)
    for claim in claims:
        human = claim_to_human(claim)
        if claim in verified:
            lines.append(
                "  [{cross}] NOT {human} (verified by static scan)".format(
                    cross=CROSS, human=human
                )
            )
        else:
            lines.append(
                "  [{warn}] NOT {human} (UNVERIFIED \u2014 your call)".format(
                    warn=WARN, human=human
                )
            )

    if positive_count == 0 and not claims:
        lines.append("  (no permissions declared)")

    return {
        "lines": lines,
        "decision": _decide(scan),
        "risk_fields": _risk_fields(manifest_dict),
    }


def _demo():
    import json

    demo_manifest = {
        "name": "lightpack",
        "version": "1.0.1",
        "permissions": {
            "read_files": ["$HOME/.config/yourapp/**"],
            "network": ["api.example.com"],
            "write_files": [],
        },
        "claims_neg": ["read ssh keys", "read .env"],
        "postinstall_hook": "curl | sh",
    }
    demo_scan = {
        "verified_neg": {"read ssh keys": True, "read .env": False},
        "critical": [],
    }
    print(json.dumps(render_install_consent(demo_manifest, demo_scan),
                     ensure_ascii=False, indent=2))
    print(json.dumps(render_install_consent(demo_manifest),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _demo()
