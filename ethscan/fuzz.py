"""HTTP fuzzing module for ethscan."""
from __future__ import annotations

import http.client
import io
import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import cast
from urllib.parse import SplitResult

from ethscan.fileio import read_lines, csv_writer
from ethscan.target import (
    TargetSpecError,
    check_target_host,
    ensure_http_url,
    parse_url,
    strip_userinfo,
    strip_userinfo_bracketed,
    url_port,
)

DEFAULT_WORDLIST = [
    "/admin",
    "/login",
    "/config",
    "/backup",
    "/test",
    "/dev",
    "/api",
    "/swagger",
    "/docs",
    "/robots.txt",
    "/sitemap.xml",
    "/.git",
    "/.env",
    "/phpinfo.php",
    "/server-status",
    "/actuator",
    "/health",
    "/metrics",
]

MAX_WORKERS = 512


def load_wordlist(path: str) -> list[str]:
    """Load wordlist from file, one path per line.

    Args:
        path: Path to wordlist file.

    Returns:
        List of paths (lines stripped, empty lines skipped).
    """
    return read_lines(path)


def _normalize_base_url(target: str) -> str:
    """Normalize target to a base URL with scheme.

    The userinfo of the target is dropped: ``urllib.request`` would keep it
    in the host it connects to, and ``http.client`` would read the text
    after the last colon of that host as the port.

    Raises:
        TargetSpecError: If the target carries an unusable host or port.
    """
    normalized = (target or "").strip()
    if "://" not in normalized:
        normalized = "https://" + normalized
    check_target_host(normalized)
    parsed = parse_url(normalized)
    url_port(cast("SplitResult", parsed))
    ensure_http_url(normalized)
    host = parsed.hostname or ""
    if not host:  # pragma: no branch - defensive guard
        raise TargetSpecError(f"Could not parse host from target {target!r}")
    return f"{parsed.scheme}://{strip_userinfo(parsed.netloc)}"


def _join_url(base: str, path: str) -> str:
    """Join base URL with path, handling slashes correctly."""
    base = base.rstrip("/")
    path = path.lstrip("/")
    return f"{base}/{path}"


def fuzz_path(base_url: str, path: str, timeout: float = 5.0) -> dict[str, object]:
    """Send a single HTTP request to a path and return result.

    Args:
        base_url: Base URL (e.g., https://example.com).
        path: Path to test (e.g., /admin).
        timeout: Request timeout in seconds.

    Returns:
        Dict with path, status_code, and error (if any).

    Raises:
        TargetSpecError: If ``base_url`` is not an ``http`` or ``https`` URL.
    """
    ensure_http_url(base_url)
    url = strip_userinfo_bracketed(_join_url(base_url, path))
    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return {"path": path, "status_code": response.status, "error": None}
    except urllib.error.HTTPError as exc:
        return {"path": path, "status_code": exc.code, "error": None}
    except http.client.HTTPException as exc:
        # ``http.client.InvalidURL`` (raised for a path that holds a space or a
        # control character) derives from ``HTTPException`` and not from
        # ``ValueError``, so it escapes the ``except`` below. A path of a
        # wordlist that cannot be requested is a failed probe, not a crash.
        return {"path": path, "status_code": None, "error": str(exc)}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"path": path, "status_code": None, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - urlopen can raise any failure
        # A transport failure of a type the guard does not name must not take
        # the command down: the path is a failed probe, not a crash.
        return {"path": path, "status_code": None, "error": str(exc) or exc.__class__.__name__}


def _is_finding_status(status_code: object) -> bool:
    """Return whether a status code marks a discovered or protected path.

    A finding is a response that suggests the probed path is present or
    protected, not a missing resource, server error, or rate-limit artifact.
    404 means absent; 5xx are server failures and 429 is rate limiting rather
    than path discovery. A status that is not an integer (a hostile handoff
    can carry a string, a list, or ``None``) is not a finding.
    """
    if not isinstance(status_code, int):
        return False
    if status_code == 404:
        return False
    if 500 <= status_code <= 599:
        return False
    if status_code == 429:
        return False
    return True


def run_fuzz(
    target: str,
    wordlist: list[str] | None = None,
    timeout: float = 5.0,
    workers: int = 1,
) -> dict[str, object]:
    """Run HTTP fuzzing against target.

    Args:
        target: Target URL (e.g., https://example.com).
        wordlist: List of paths to test. If None, uses DEFAULT_WORDLIST.
        timeout: Per-request timeout in seconds.
        workers: Number of concurrent workers (default: 1).

    Returns:
        Structured results with target, base_url, and findings.
    """
    base_url = _normalize_base_url(target)
    # Handle None case with default wordlist
    if wordlist is None:
        paths = list(DEFAULT_WORDLIST)
    else:
        # A hostile wordlist (a non-iterable, or a list carrying non-string
        # entries) must not crash enumeration; non-string entries are ignored,
        # mirroring ethscan.dns.run_dns and ethscan.resolve.run_resolve.
        paths = [
            p
            for p in (wordlist if isinstance(wordlist, (list, tuple)) else [])
            if isinstance(p, str)
        ]

    results: list[dict[str, object]]

    try:
        workers = int(workers)
    except (TypeError, ValueError, OverflowError):
        workers = 1
    workers = max(1, min(MAX_WORKERS, workers))
    if workers <= 1:
        results = [fuzz_path(base_url, path, timeout=timeout) for path in paths]
    else:
        # Collect by submission index, not completion order: a stable sort by
        # path would collapse duplicate paths onto the last occurrence's index
        # and reorder the other entries (e.g. ["/a", "/b", "/a", "/c"]).
        indexed: list[tuple[int, dict[str, object]]] = []
        with ThreadPoolExecutor(max_workers=workers) as executor:
            future_to_index = {
                executor.submit(fuzz_path, base_url, path, timeout=timeout): i
                for i, path in enumerate(paths)
            }
            for future in as_completed(future_to_index):
                indexed.append((future_to_index[future], future.result()))
        indexed.sort(key=lambda pair: pair[0])
        results = [result for _, result in indexed]

    findings = [r for r in results if _is_finding_status(r.get("status_code"))]

    return {
        "target": target,
        "base_url": base_url,
        "paths_tested": len(paths),
        "findings": findings,
        "all_results": results,
    }


def format_fuzz_report_json(data: dict[str, object]) -> str:
    """Format fuzz results as JSON."""
    return json.dumps(data, indent=2, default=str)


def format_fuzz_report_markdown(data: dict[str, object]) -> str:
    """Format fuzz results as Markdown."""
    lines = ["# ethscan HTTP Fuzz Report", ""]
    if not isinstance(data, dict):
        lines.append("*No structured report data.*")
        return "\n".join(lines)
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Base URL:** {data.get('base_url', '')}")
    lines.append(f"- **Paths Tested:** {data.get('paths_tested', 0)}")
    findings_list = data.get("findings") or []
    if not isinstance(findings_list, list):
        findings_list = []
    lines.append(f"- **Findings:** {len(findings_list)}")
    lines.append("")

    if findings_list:
        lines.append("## Findings")
        lines.append("| Path | Status Code |")
        lines.append("|------|-------------|")
        for finding in findings_list:
            if not isinstance(finding, dict):
                continue
            code = finding.get("status_code", "N/A")
            path = finding.get("path", "")
            lines.append(f"| {path} | {code} |")
        lines.append("")

    lines.append("## All Results")
    lines.append("| Path | Status Code | Error |")
    lines.append("|------|-------------|-------|")
    all_results_list = data.get("all_results") or []
    if isinstance(all_results_list, list):
        for result in all_results_list:
            if not isinstance(result, dict):
                continue
            code = result.get("status_code") if result.get("status_code") is not None else "N/A"
            error = result.get("error") or ""
            lines.append(f"| {result.get('path', '')} | {code} | {error} |")

    return "\n".join(lines)


def format_fuzz_report_csv(data: dict[str, object]) -> str:
    """Format fuzz results as CSV."""
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow(["target", "base_url", "path", "status_code", "error", "is_finding"])

    findings = data.get("findings") or [] if isinstance(data, dict) else []
    if not isinstance(findings, list):
        findings = []

    all_results_data = data.get("all_results") if isinstance(data, dict) else None
    if not isinstance(all_results_data, list):
        all_results_data = []
    for result in all_results_data:
        if not isinstance(result, dict):
            continue
        status_code = result.get("status_code")
        is_finding = _is_finding_status(status_code)
        writer.writerow([
            data.get("target", "") if isinstance(data, dict) else "",
            data.get("base_url", "") if isinstance(data, dict) else "",
            result.get("path", ""),
            status_code if status_code is not None else "",
            result.get("error") or "",
            "true" if is_finding else "false",
        ])

    # A findings section mirroring the Markdown report.
    if findings:
        writer.writerow([])
        writer.writerow(["finding_path", "finding_status_code"])
        for finding in findings:
            if isinstance(finding, dict):
                writer.writerow([
                    finding.get("path", ""),
                    finding.get("status_code", ""),
                ])

    return output.getvalue().rstrip("\r\n")