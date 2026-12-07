"""Consent gate: turn a package permission manifest into human-readable
install-consent lines, a risk-field list and an install decision.

Entry point: render_install_consent(manifest, scan=None)

Standard library only. The input objects (manifest / scan) are never mutated.
"""

DECISION_ALLOW = "allow"
DECISION_DENY = "deny"

# The only permission fields a manifest is allowed to declare.
PERMISSION_FIELDS = (
    "fs:read",
    "fs:write",
    "net:out",
    "exec",
    "env:read",
    "env:write",
    "cred:read",
    "cred:write",
    "paths",
    "signals",
    "capabilities",
    "ui:show",
)

# Permission field -> plain-language phrase.
FIELD_LABELS = {
    "fs:read": "read files or directories",
    "fs:write": "write files or directories",
    "net:out": "make network connections to",
    "exec": "run executables",
    "env:read": "read environment variables",
    "env:write": "write environment variables",
    "cred:read": "read credential files",
    "cred:write": "write credentials",
    "paths": "add directories to PATH",
    "signals": "report signals",
    "capabilities": "use AI capabilities",
    "ui:show": "show UI",
}

# Fields that carry path globs and therefore go through validate_globs().
PATH_FIELDS = ("fs:read", "fs:write", "paths")

# Globs that are technically paths but far too broad to be consented to blindly.
TOO_BROAD_GLOBS = frozenset(
    {"/", "~", "~/", "*", "**", "/*", "/**", "$HOME", "$HOME/"}
)

# Keys that may carry an explicit user decision.
CONSENT_KEYS = ("user_consent", "consent", "user_approved", "approved", "accepted")


def perm_to_human(field):
    """Map a permission field to a plain-language phrase.

    The raw field key stays visible in parentheses so the reader can always
    tell which declaration the line comes from.
    """
    if not isinstance(field, str):
        return str(field)
    label = FIELD_LABELS.get(field)
    if label:
        return f"{label} ({field})"
    pretty = field.replace(":", " ").replace("_", " ").strip()
    return f"{pretty} ({field})" if pretty else field


def claim_to_human(claim):
    """Map a negative claim id to a plain-language phrase."""
    return perm_to_human(claim)


def _as_entries(value):
    """Normalise a permission value into a list of entries (None if unusable)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return list(value)
    return None


def _has_rooted_prefix(text):
    """True when a glob starts from an absolute root, a variable or a drive."""
    if text.startswith(("/", "~", "$", "%")):
        return True
    if len(text) > 1 and text[1] == ":" and text[0].isalpha():
        return True
    return False


def validate_globs(value):
    """Validate a path-like permission value against the glob rules.

    A value must be a list of non-empty strings, each rooted (absolute path,
    $VAR, ~ or a drive letter), free of parent-directory escapes and not a
    catch-all root glob.
    """
    entries = _as_entries(value)
    if entries is None:
        return False
    for entry in entries:
        if not isinstance(entry, str):
            return False
        text = entry.strip()
        if not text:
            return False
        if "\x00" in text:
            return False
        segments = [
            seg
            for seg in text.replace("\\", "/").split("/")
            if seg not in ("", ".")
        ]
        if ".." in segments:
            return False
        if text in TOO_BROAD_GLOBS:
            return False
        if not _has_rooted_prefix(text):
            return False
    return True


def _verified_neg(scan_data):
    """Extract the verified_neg mapping from a scan result."""
    if not isinstance(scan_data, dict):
        return {}
    verified = scan_data.get("verified_neg")
    if isinstance(verified, dict):
        return verified
    if isinstance(verified, (list, tuple, set, frozenset)):
        return {item: True for item in verified}
    return {}


def _has_user_consent(man, scan_data):
    """True only when an explicit positive user decision is present."""
    for source in (scan_data, man):
        if isinstance(source, dict):
            for key in CONSENT_KEYS:
                if source.get(key) is True:
                    return True
    return False


def render_install_consent(manifest, scan=None):
    """Render the install-consent dialogue for one package.

    manifest is a dict carrying name, version, permissions and optionally
    claims_neg. scan is an optional dict carrying verified_neg. Returns
    {"lines": [...], "decision": "allow" or "deny", "risk_fields": [...]}.
    """
    man = manifest if isinstance(manifest, dict) else {}
    scan_data = scan if isinstance(scan, dict) else None

    name = man.get("name", "unknown")
    version = man.get("version", "")

    permissions = man.get("permissions")
    if not isinstance(permissions, dict):
        permissions = {}

    claims_neg = man.get("claims_neg")
    if not isinstance(claims_neg, (list, tuple)):
        claims_neg = []

    lines = [f"I want to install {name} {version}.\n", "This package will:\n"]

    risk_fields = []
    seen_risk = set()

    def flag(field):
        if field not in seen_risk:
            seen_risk.add(field)
            risk_fields.append(field)

    # Positive side: declaration -> plain language.
    for field, value in permissions.items():
        if field not in PERMISSION_FIELDS:
            flag(field)
        if not value:
            continue
        lines.append(f"  [✓] {perm_to_human(field)}: {value}")
        if field in PATH_FIELDS and not validate_globs(value):
            flag(field)

    # Negative side: claim -> verified by static scan, or explicitly unverified.
    verified = _verified_neg(scan_data)
    for claim in claims_neg:
        if verified.get(claim):
            lines.append(
                f"  [✗] NOT {claim_to_human(claim)} (verified by static scan)"
            )
        else:
            lines.append(f"  [!] NOT {claim_to_human(claim)} (UNVERIFIED — your call)")

    decision = DECISION_ALLOW if _has_user_consent(man, scan_data) else DECISION_DENY
    return {"lines": lines, "decision": decision, "risk_fields": risk_fields}


# Convenience alias for callers that only know the render_consent name.
render_consent = render_install_consent

__all__ = [
    "PERMISSION_FIELDS",
    "FIELD_LABELS",
    "PATH_FIELDS",
    "DECISION_ALLOW",
    "DECISION_DENY",
    "perm_to_human",
    "claim_to_human",
    "validate_globs",
    "render_install_consent",
    "render_consent",
]
