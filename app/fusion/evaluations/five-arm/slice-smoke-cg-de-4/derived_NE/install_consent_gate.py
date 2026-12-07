import sys
from typing import Any, Dict, List


LEGAL_STATUSES = ("DENIED", "WAITING_USER", "OK")


def _has_critical(scan_critical: List[str]) -> bool:
    """Return True if any critical issues exist."""
    return bool(scan_critical)


def _previous_consent_valid(consented_before: bool, consented_hash: str, current_hash: str) -> bool:
    """Previous consent is valid only when there was a consent record and the
    stored hash matches the current hash (content-bound consent)."""
    return consented_before and consented_hash == current_hash


def _evaluate_request(req: Dict[str, Any]) -> Dict[str, Any]:
    req_id = req["req_id"]
    plugin = req["plugin"]
    scan_critical = req["scan_critical"]
    auto_yes = req["auto_yes"]
    has_tty = req["has_tty"]
    consented_before = req["consented_before"]
    consented_hash = req["consented_hash"]
    current_hash = req["current_hash"]

    # Critical issues are undeniable, even with --yes.
    if _has_critical(scan_critical):
        why = "scan found " + scan_critical[0]
        return {
            "req_id": req_id,
            "status": "DENIED",
            "reason": why,
            "no_override": True,
        }

    # No TTY and no auto_yes -> default deny.
    if not has_tty and not auto_yes:
        return {
            "req_id": req_id,
            "status": "DENIED",
            "reason": "no TTY, default deny",
            "no_override": False,
        }

    # Auto yes: it passes non-critical checks automatically.
    if auto_yes:
        return {
            "req_id": req_id,
            "status": "OK",
            "reason": "auto-yes passed non-critical checks",
            "no_override": False,
        }

    # Interactive (has_tty) and no auto_yes:
    # If previous consent is valid (hash matches) -> OK.
    if _previous_consent_valid(consented_before, consented_hash, current_hash):
        return {
            "req_id": req_id,
            "status": "OK",
            "reason": "previous consent hash matches",
            "no_override": False,
        }

    # Otherwise wait for user.
    return {
        "req_id": req_id,
        "status": "WAITING_USER",
        "reason": "waiting for user consent",
        "no_override": False,
    }


def gate_install_requests(requests: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Evaluate a batch of plugin install requests.

    Returns a dict with:
      * results: list of per-request evaluation results.  Each item includes
        req_id, status, reason, and a boolean flag `no_override`.
      * counts: dict mapping each legal status to its count.
      * installable: list of request IDs (in input order) that should be
        installable.  Per the evidence, a request is installable if its final
        status is OK and there is no critical issue.
    """
    results: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {status: 0 for status in LEGAL_STATUSES}
    installable: List[str] = []

    for req in requests:
        result = _evaluate_request(req)
        results.append(result)
        status = result["status"]
        counts[status] += 1

        # A request is installable only if it is OK and had no critical issues
        # (critical issues are always denied, even with auto_yes).
        if status == "OK" and not _has_critical(req["scan_critical"]):
            installable.append(req["req_id"])

    return {
        "results": results,
        "counts": counts,
        "installable": installable,
    }
