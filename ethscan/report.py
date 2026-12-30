"""Combined report generation: port scan plus password audit."""
from __future__ import annotations

import io
import json
from typing import Any

from ethscan.fileio import read_lines, csv_writer
from ethscan.passwords import audit_passwords
from ethscan.scanner import (
    get_profile_defaults,
    resolve_port_list,
    scan_ports,
)

CSV_COLUMNS = [
    "section",
    "port",
    "open",
    "password",
    "length",
    "entropy",
    "common",
    "patterns",
    "too_short",
    "score",
    "verdict",
    "salt",
    "pepper",
]


def _parse_ports(ports: str) -> list[int]:
    return resolve_port_list(ports)


def _as_list(value: object) -> list[object]:
    """Return ``value`` as a list, or ``[]`` for a hostile non-list value.

    The report formatters read list fields (``details``/``open_ports``/
    ``results``) out of the nested ``scan``/``audit`` dicts. A crafted report
    can place a non-iterable scalar there (e.g. ``{"scan": {"details": 1}}``),
    which would otherwise raise ``TypeError`` on iteration; coercing to ``[]``
    keeps the formatters total without changing valid-output behaviour.
    """
    return list(value) if isinstance(value, (list, tuple)) else []


def _resolve_ports_and_defaults(
    ports: str,
    timeout: float,
    workers: int,
    profile: str | None,
    timeout_explicit: bool | None = None,
    workers_explicit: bool | None = None,
) -> tuple[list[int], float, int]:
    """Resolve the effective port list, timeout, and workers.

    Mirrors the profile logic in ``scan``/``service``: a profile overrides
    ``--ports``/``--timeout``/``--workers`` unless the corresponding CLI
    option was explicitly set. ``--ports`` can still override the profile's
    port selection; ``--timeout``/``--workers`` can still override the
    profile defaults.
    """
    if profile:
        defaults = get_profile_defaults(profile)
        port_list = resolve_port_list(ports, profile=profile)
        if timeout_explicit is None and workers_explicit is None:
            if timeout == 1.0:
                timeout = defaults["timeout"]
            if workers == 100:
                workers = defaults["workers"]
        else:
            if timeout_explicit is False:
                timeout = defaults["timeout"]
            if workers_explicit is False:
                workers = defaults["workers"]
    else:
        port_list = _parse_ports(ports)
    return port_list, timeout, workers


def _load_passwords(audit_file: str | None) -> list[str]:
    if not audit_file:
        return []
    return read_lines(audit_file, skip_comments=False)


VALID_SORT_KEYS = ("score", "verdict", "length")


def _sort_audit_results(
    results: list[dict[str, Any]],
    sort_by: str | None,
    sort_desc: bool,
) -> list[dict[str, Any]]:
    """Return a sorted copy of the audit results.

    Args:
        results: Audit result dicts (each with ``score``/``verdict``/``length``).
        sort_by: Field to sort by ('score', 'verdict', or 'length'); None keeps order.
        sort_desc: When True, sort descending.

    Returns:
        A new list sorted in place-safe order.
    """
    if sort_by not in VALID_SORT_KEYS:
        return list(results)

    def sort_key(item: dict[str, Any]) -> Any:
        value = item.get(sort_by)
        if sort_by == "verdict":
            # Verdicts are strings; sort alphabetically (case-insensitive).
            return str(value).lower()
        return value

    return sorted(results, key=sort_key, reverse=sort_desc)


def run_report(
    target: str,
    ports: str = "common",
    timeout: float = 1.0,
    workers: int = 100,
    audit_file: str | None = None,
    min_length: int | None = None,
    profile: str | None = None,
    open_only: bool = False,
    sort_by: str | None = None,
    sort_desc: bool = True,
    salt: str | None = None,
    pepper: str | None = None,
    algorithm: str = "sha256",
    timeout_explicit: bool | None = None,
    workers_explicit: bool | None = None,
) -> dict[str, Any]:
    """Run a port scan and an optional password audit, returning combined report data.

    Args:
        target: Target host (URL or bare IP/hostname).
        ports: Port specification ('common', 'all', or comma-separated list/ranges).
        timeout: Connection timeout in seconds.
        workers: Maximum concurrent workers.
        audit_file: Optional path to a file with one password per line.
        min_length: Optional minimum length threshold passed to the password audit.
        profile: Optional scan profile ('fast', 'normal', 'full') that overrides
            ports/timeout/workers unless explicitly set.
        open_only: If True, filter scan results to open ports only in output.
        sort_by: Optional audit sort field ('score', 'verdict', 'length').
        sort_desc: When True (default), sort descending.
        salt: Optional salt prepended to each password before audit evaluation.
        pepper: Optional pepper used as HMAC key for peppered audit evaluation.
        algorithm: Hash algorithm for salted/peppered audit (default: sha256).
        timeout_explicit: True when ``timeout`` was explicitly supplied by the
            caller. When False the profile default replaces it; when None
            (the default) legacy sentinel behaviour is used.
        workers_explicit: True when ``workers`` was explicitly supplied by the
            caller. When False the profile default replaces it; when None
            (the default) legacy sentinel behaviour is used.

    Returns:
        Combined report dict with ``scan`` and ``audit`` sections.
    """
    port_list, timeout, workers = _resolve_ports_and_defaults(
        ports, timeout, workers, profile, timeout_explicit, workers_explicit
    )

    scan_results = scan_ports(target, port_list, timeout=timeout, max_workers=workers)
    open_ports = [port for port, is_open in scan_results if is_open]

    passwords = _load_passwords(audit_file)
    audit_results = (
        audit_passwords(
            passwords,
            min_length=min_length,
            salt=salt,
            pepper=pepper,
            algorithm=algorithm,
        )
        if passwords
        else []
    )

    scan_details = [{"port": port, "open": is_open} for port, is_open in scan_results]
    if open_only:
        scan_details = [d for d in scan_details if d["open"]]

    audit_result_dicts = [
        {
            "password": pwd,
            "length": eval_data["length"],
            "entropy": eval_data["entropy"],
            "common": eval_data["common"],
            "patterns": eval_data["patterns"],
            "too_short": eval_data.get("too_short", False),
            "score": eval_data["score"],
            "verdict": eval_data["verdict"],
            "salt": eval_data.get("salt", False),
            "pepper": eval_data.get("pepper", False),
        }
        for pwd, eval_data in audit_results
    ]
    audit_result_dicts = _sort_audit_results(audit_result_dicts, sort_by, sort_desc)

    return {
        "scan": {
            "target": target,
            "profile": profile,
            "ports_scanned": len(port_list),
            "open_ports": open_ports,
            "details": scan_details,
            "open_only": open_only,
        },
        "audit": {
            "passwords_audited": len(passwords),
            "min_length": min_length,
            "salt": bool(salt),
            "pepper": bool(pepper),
            "sort_by": sort_by,
            "sort_desc": sort_desc,
            "results": audit_result_dicts,
        },
    }


def format_report_json(data: dict[str, Any]) -> str:
    """Render the combined report as JSON."""
    return json.dumps(data, indent=2, default=str)


def format_report_markdown(data: dict[str, Any]) -> str:
    """Render the combined report as Markdown."""
    if not isinstance(data, dict):
        data = {}
    scan = data.get("scan", {}) or {}
    if not isinstance(scan, dict):
        scan = {}
    audit = data.get("audit", {}) or {}
    if not isinstance(audit, dict):
        audit = {}
    lines = ["# ethscan Report", ""]

    lines.append("## Port Scan")
    lines.append(f"- **Target:** {scan.get('target', '')}")
    lines.append(f"- **Ports Scanned:** {scan.get('ports_scanned', 0)}")
    open_ports = _as_list(scan.get("open_ports"))
    lines.append(
        f"- **Open Ports:** {', '.join(map(str, open_ports)) if open_ports else 'None'}"
    )
    lines.append(f"- **Open Only:** {'Yes' if scan.get('open_only') else 'No'}")
    lines.append("")
    lines.append("| Port | Status |")
    lines.append("|------|--------|")
    for detail in _as_list(scan.get("details")):
        if not isinstance(detail, dict):
            continue
        status = "Open" if detail.get("open") else "Closed"
        lines.append(f"| {detail.get('port', '')} | {status} |")
    lines.append("")

    lines.append("## Password Audit")
    lines.append(f"- **Passwords Audited:** {audit.get('passwords_audited', 0)}")
    if audit.get("min_length") is not None:
        lines.append(f"- **Min Length:** {audit['min_length']}")
    if audit.get("salt"):
        lines.append("- **Salt:** applied (prepended to password)")
    if audit.get("pepper"):
        lines.append("- **Pepper:** applied (HMAC key)")
    if audit.get("sort_by"):
        direction = "Descending" if audit.get("sort_desc") else "Ascending"
        lines.append(f"- **Sorted By:** {audit['sort_by']} ({direction})")
    lines.append("")
    if audit.get("results"):
        lines.append("| Password | Length | Entropy | Common | Patterns | Too Short | Score | Verdict |")
        lines.append("|----------|--------|---------|--------|----------|-----------|-------|---------|")
        for result in _as_list(audit.get("results")):
            if not isinstance(result, dict):
                continue
            too_short = "Yes" if result.get("too_short", False) else "No"
            lines.append(
                f"| {result.get('password', '')!r} | {result.get('length', 0)} | {result.get('entropy', 0.0)} | "
                f"{'Yes' if result.get('common', False) else 'No'} | {'Yes' if result.get('patterns', False) else 'No'} | "
                f"{too_short} | "
                f"{result.get('score', 0.0)} | {result.get('verdict', '')} |"
            )
    else:
        lines.append("*No passwords provided for audit.*")
    lines.append("")

    return "\n".join(lines)


def format_report_csv(data: dict[str, Any]) -> str:
    """Render the combined report as CSV.

    Both sections share one table with a ``section`` discriminator column
    (``scan`` rows carry port/open, ``audit`` rows carry the password fields),
    so the output stays a single valid CSV document that any CSV reader can
    filter by section.
    """
    if not isinstance(data, dict):
        data = {}
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow(CSV_COLUMNS)

    scan = data.get("scan", {}) or {}
    if not isinstance(scan, dict):
        scan = {}
    for detail in _as_list(scan.get("details")):
        if not isinstance(detail, dict):
            continue
        writer.writerow(
            [
                "scan",
                detail.get("port", ""),
                "true" if detail.get("open") else "false",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ]
        )

    audit = data.get("audit", {}) or {}
    if not isinstance(audit, dict):
        audit = {}
    for result in _as_list(audit.get("results")):
        if not isinstance(result, dict):
            continue
        writer.writerow(
            [
                "audit",
                "",
                "",
                result.get("password", ""),
                result.get("length", 0),
                result.get("entropy", 0.0),
                "true" if result.get("common", False) else "false",
                "true" if result.get("patterns", False) else "false",
                "true" if result.get("too_short", False) else "false",
                result.get("score", 0.0),
                result.get("verdict", ""),
                "true" if result.get("salt", False) else "false",
                "true" if result.get("pepper", False) else "false",
            ]
        )

    return output.getvalue().rstrip("\r\n")
