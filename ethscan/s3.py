"""S3 bucket enumeration module for ethscan.

Detects publicly accessible AWS S3 buckets by generating candidate bucket
names from a target domain (with optional wordlist) and probing each
candidate via HTTP against the S3 REST endpoint. A DNS resolution of the
S3 endpoint is also recorded as an informational signal.

Stdlib only.
"""
from __future__ import annotations

import contextlib
from ethscan.fileio import csv_writer
import http.client
import io
import re
import socket
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from ethscan.target import TargetSpecError, check_target_host, parse_url, url_port

DEFAULT_TIMEOUT = 5.0
DEFAULT_MAX_WORKERS = 20
MAX_WORKERS = 512
DEFAULT_REGION = "us-east-1"

S3_REGIONS = [
    "us-east-1",
    "us-east-2",
    "us-west-1",
    "us-west-2",
    "eu-west-1",
    "eu-west-2",
    "eu-west-3",
    "eu-central-1",
    "eu-north-1",
    "ap-east-1",
    "ap-south-1",
    "ap-southeast-1",
    "ap-southeast-2",
    "ap-northeast-1",
    "ap-northeast-2",
    "ap-northeast-3",
    "sa-east-1",
    "ca-central-1",
    "me-south-1",
    "af-south-1",
]

# Common bucket-name components combined with the target base name when no
# wordlist is supplied, mirroring the label-list approach used by other
# ethscan enumeration modules.
DEFAULT_BUCKET_NAMES = [
    "backup",
    "backups",
    "bak",
    "cdn",
    "dev",
    "staging",
    "stage",
    "prod",
    "production",
    "test",
    "www",
    "ftp",
    "mail",
    "api",
    "admin",
    "logs",
    "log",
    "images",
    "img",
    "static",
    "assets",
    "media",
    "upload",
    "uploads",
    "files",
    "docs",
    "data",
    "config",
    "private",
    "public",
    "share",
    "shared",
    "tmp",
    "temp",
    "old",
    "new",
    "app",
    "apps",
]

# An S3 bucket name is a DNS-compliant label: 3-63 characters of lowercase
# letters, digits, dots and hyphens, starting and ending with a letter or a
# digit. A name outside those rules cannot exist in S3, so probing it is
# pointless: it only yields a malformed endpoint URL or a DNS failure. An
# IPv6 target such as ``[::1]:443`` derives the candidate ``::1``, whose
# endpoint URL (``https://::1.s3.amazonaws.com/``) is not parsable at all.
_BUCKET_NAME_CHARS_RE = re.compile(r"^[a-z0-9.-]+$")

_IPV4_LIKE_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def _bucket_name_problem(bucket_name: str) -> str | None:
    """Describe why a candidate cannot be an S3 bucket name.

    Args:
        bucket_name: The candidate bucket name.

    Returns:
        A short description of the problem, or ``None`` when the name is a
        valid S3 bucket name.
    """
    if len(bucket_name) < 3:
        return "is shorter than 3 characters"
    if len(bucket_name) > 63:
        return "is longer than 63 characters"
    if bucket_name != bucket_name.lower():
        return "contains uppercase characters"
    if not _BUCKET_NAME_CHARS_RE.match(bucket_name):
        return "contains characters that are not allowed in a bucket name"
    if not bucket_name[0].isalnum() or not bucket_name[-1].isalnum():
        return "must start and end with a letter or a digit"
    if ".." in bucket_name:
        return "contains adjacent periods"
    if _IPV4_LIKE_RE.match(bucket_name):
        return "is formatted as an IPv4 address"
    return None


def _normalize_target(target: str) -> str:
    """Extract a bare domain from a target that may be a URL or host.

    Args:
        target: Bare domain (e.g. ``example.com``) or URL
            (e.g. ``https://example.com/path``).

    Returns:
        Lowercased hostname / netloc without scheme or path.

    Raises:
        TargetSpecError: If the target carries an unusable host.
    """
    normalized = (target or "").strip()
    if "://" not in normalized:
        normalized = "https://" + normalized
    check_target_host(normalized)
    parsed = parse_url(normalized)
    # Reject an embedded port that is not a valid port number: s3 ignores the
    # port of the target (it always connects to 80 or 443 based on the
    # scheme), so a malformed port would otherwise be silently dropped
    # instead of being reported as a usage error, exactly like every other
    # target-based command.
    url_port(parsed)
    # ``url_port`` collapses an explicitly empty port (``host:``) to ``None``,
    # so it does not reject it. s3 ignores the port of its target, so a
    # silently-dropped empty port would not be reported as a usage error;
    # reject it explicitly here.
    if parsed.port is None and parsed.netloc.endswith(":"):
        raise TargetSpecError("Invalid port ''")
    # Use only the parsed hostname, never the raw netloc: ``urlparse`` returns
    # an empty ``hostname`` for an authority that carries no host (e.g.
    # ``https://:8080`` or ``https://user@:8080``), and falling back to the
    # netloc would turn such a target into a bogus "domain" that still carries
    # the port and userinfo. A target without a usable host is a usage error,
    # exactly as the shared :func:`ethscan.target.normalize_host` reports it.
    host = (parsed.hostname or "").lower()
    if not host:
        raise TargetSpecError(f"Could not parse host from target {target!r}")
    return host


def _build_s3_url(bucket_name: str, region: str) -> str:
    """Build the virtual-hosted-style S3 URL for a bucket in a region.

    The ``us-east-1`` region (and an empty region) uses the global
    ``s3.amazonaws.com`` endpoint.
    """
    if not region or region == DEFAULT_REGION:
        return f"https://{bucket_name}.s3.amazonaws.com/"
    return f"https://{bucket_name}.s3.{region}.amazonaws.com/"

def _resolve_s3_endpoint(
    bucket_name: str, region: str, timeout: float = DEFAULT_TIMEOUT
) -> str | None:
    """Resolve the S3 endpoint hostname to an IP address (informational).

    Args:
        bucket_name: The S3 bucket name.
        region: AWS region for the endpoint.
        timeout: DNS resolution timeout in seconds.

    Returns:
        Resolved IP address string (IPv4 or IPv6), or ``None`` if it could not resolve.
    """
    url = _build_s3_url(bucket_name, region)
    hostname = parse_url(url).hostname
    if not hostname:
        return None

    previous = socket.getdefaulttimeout()
    try:
        socket.setdefaulttimeout(timeout)
        infos = socket.getaddrinfo(
            hostname, None, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
        )
    except Exception:  # noqa: BLE001 - resolver can raise any type
        return None
    finally:
        with contextlib.suppress(OSError):
            socket.setdefaulttimeout(previous)

    if not infos:
        return None

    info = infos[0]
    sockaddr: tuple[str, ...] = info[4]  # type: ignore[assignment]
    return sockaddr[0]


def _build_bucket_candidates(
    target: str, wordlist: list[str] | None = None
) -> list[str]:
    """Build a list of candidate bucket names from the target and wordlist.

    Args:
        target: Bare domain or URL (e.g. ``example.com``).
        wordlist: Optional list of additional bucket-name candidates.

    Returns:
        Ordered list of unique (case-insensitive dedup, original case kept)
        candidate bucket names.
    """
    domain = _normalize_target(target)
    if not domain:
        return []

    base = domain
    if base.startswith("www."):
        base = base.removeprefix("www.")

    dash_name = base.replace(".", "-")
    apex = base.split(".")[0]

    candidates: list[str] = [dash_name, apex, base]

    for word in DEFAULT_BUCKET_NAMES:
        candidates.append(f"{dash_name}-{word}")
        candidates.append(f"{word}-{dash_name}")

    if wordlist:
        for word in wordlist:
            cleaned = word.strip()
            if not cleaned:
                continue
            candidates.append(cleaned)
            candidates.append(f"{cleaned}-{dash_name}")
            candidates.append(f"{dash_name}-{cleaned}")

    seen: set[str] = set()
    unique: list[str] = []
    for candidate in candidates:
        key = candidate.lower()
        if key not in seen and key:
            seen.add(key)
            unique.append(candidate)
    return unique


def check_bucket_public(
    bucket_name: str, region: str = DEFAULT_REGION, timeout: float = DEFAULT_TIMEOUT
) -> dict[str, object]:
    """Check if an S3 bucket exists and is publicly readable via HTTP.

    A candidate that cannot be an S3 bucket name is reported as a failed
    probe without contacting the endpoint: the request would only fail
    with a malformed URL. A malformed endpoint URL that is nevertheless
    requested is reported the same way, so that no probe failure escapes
    the function.

    Args:
        bucket_name: The S3 bucket name.
        region: AWS region (e.g. ``us-east-1``).
        timeout: HTTP request timeout in seconds.

    Returns:
        Dict with ``bucket``, ``region``, ``url``, ``dns_resolved``,
        ``status_code``, ``exists``, ``public``, and ``error`` fields.
    """
    url = _build_s3_url(bucket_name, region)

    result: dict[str, object] = {
        "bucket": bucket_name,
        "region": region,
        "url": url,
        "dns_resolved": None,
        "status_code": None,
        "exists": False,
        "public": False,
        "error": None,
    }

    problem = _bucket_name_problem(bucket_name)
    if problem is not None:
        result["error"] = f"Invalid bucket name: {problem}"
        return result

    dns_ip = _resolve_s3_endpoint(bucket_name, region, timeout)
    result["dns_resolved"] = dns_ip

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ethscan/0.1"})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            status = response.getcode()
            result["status_code"] = status
            if 200 <= status < 300:
                result["exists"] = True
                result["public"] = status == 200
            elif status == 403:
                result["exists"] = True
                result["public"] = False
            else:
                result["error"] = f"Unexpected HTTP status {status}"
    except urllib.error.HTTPError as exc:
        status = exc.code
        result["status_code"] = status
        if status == 403:
            result["exists"] = True
            result["public"] = False
        elif status == 404:
            result["exists"] = False
            result["public"] = False
        elif status == 400:
            result["exists"] = False
            result["public"] = False
            result["error"] = "Invalid bucket name or request"
        elif 500 <= status < 600:
            result["error"] = f"Server error: HTTP {status}"
        else:
            result["error"] = f"Unexpected HTTP status {status}"
        try:
            exc.close()
        except Exception:  # noqa: BLE001, S110 - closing an HTTPError response must not abort the probe
            pass
    except (urllib.error.URLError, socket.timeout, OSError) as exc:
        result["error"] = str(exc) or exc.__class__.__name__
    except http.client.HTTPException as exc:
        # ``http.client.InvalidURL`` (raised for a host that ``http.client``
        # refuses, such as the endpoint of a name carrying a colon) derives
        # from ``HTTPException`` and not from ``OSError``, so it escapes the
        # clause above and would otherwise take down the whole command when
        # it is raised inside a worker thread.
        result["error"] = str(exc) or exc.__class__.__name__
    except Exception as exc:  # noqa: BLE001 - urlopen can raise any failure
        # A transport failure of a type the guard does not name must not take
        # the command down: the probe failed, it did not crash.
        result["error"] = str(exc) or exc.__class__.__name__

    return result


def run_s3(
    target: str,
    wordlist: list[str] | None = None,
    region: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_workers: int = DEFAULT_MAX_WORKERS,
) -> dict[str, object]:
    """Enumerate S3 buckets for a target and detect public access.

    A probe that fails is reported inside the result of that probe (the
    ``error`` field), never by aborting the command: one unusable candidate
    must not discard the findings of all the others.

    Args:
        target: Bare domain or URL (e.g. ``example.com``).
        wordlist: Optional list of bucket-name candidates. If ``None``,
            candidates are generated from the target domain using
            :data:`DEFAULT_BUCKET_NAMES`.
        region: AWS region to check (default ``us-east-1``). Use ``all`` to
            check every region in :data:`S3_REGIONS`.
        timeout: HTTP request timeout in seconds.
        max_workers: Maximum number of concurrent HTTP probes.

    Returns:
        Structured results with per-bucket findings and summary counts.
    """
    if region is None:
        region = DEFAULT_REGION
    region = region.strip().lower() if isinstance(region, str) else DEFAULT_REGION

    domain = _normalize_target(target)
    candidates = _build_bucket_candidates(target, wordlist)

    notes: list[str] = []

    try:
        max_workers = int(max_workers)
    except (TypeError, ValueError, OverflowError):
        max_workers = DEFAULT_MAX_WORKERS
    max_workers = max(1, min(MAX_WORKERS, max_workers))

    if not candidates:
        notes.append("No bucket candidates could be derived from the target.")
        return {
            "target": target,
            "domain": domain,
            "region": region,
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": wordlist is not None,
            "candidates_tested": 0,
            "regions_checked": [],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": notes,
        }

    regions = list(S3_REGIONS) if region == "all" else [region]

    if all(_bucket_name_problem(c) is not None for c in candidates):
        notes.append(
            f"None of the {len(candidates)} derived bucket names is a valid "
            "S3 bucket name."
        )

    results: list[dict[str, object]] = []

    def _probe(bucket_name: str, region_to_check: str) -> dict[str, object]:
        try:
            return check_bucket_public(
                bucket_name, region=region_to_check, timeout=timeout
            )
        except Exception as exc:  # noqa: BLE001 - a failed probe must not abort the report
            return {
                "bucket": bucket_name,
                "region": region_to_check,
                "url": _build_s3_url(bucket_name, region_to_check),
                "dns_resolved": None,
                "status_code": None,
                "exists": False,
                "public": False,
                "error": f"{exc.__class__.__name__}: {exc}",
            }

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_key = {}
        for candidate in candidates:
            for reg in regions:
                future = executor.submit(_probe, candidate, reg)
                future_to_key[future] = (candidate, reg)
        for future in as_completed(future_to_key):
            results.append(future.result())

    results.sort(key=lambda r: (str(r.get("bucket")), str(r.get("region"))))

    public_buckets = [r for r in results if r.get("public")]
    private_buckets = [r for r in results if r.get("exists") and not r.get("public")]
    existing_buckets = [r for r in results if r.get("exists")]

    if region == "all":
        notes.append(
            f"Checked {len(regions)} regions for each of "
            f"{len(candidates)} bucket candidates."
        )

    return {
        "target": target,
        "domain": domain,
        "region": region,
        "timeout": timeout,
        "workers": max_workers,
        "wordlist_used": wordlist is not None,
        "candidates_tested": len(candidates),
        "regions_checked": regions,
        "results": results,
        "public_buckets": public_buckets,
        "private_buckets": private_buckets,
        "existing_buckets": existing_buckets,
        "notes": notes,
    }


def format_s3_report_json(data: dict[str, object]) -> str:
    """Format S3 enumeration results as JSON."""
    import json

    return json.dumps(data, indent=2, default=str)


def _escape(value: object) -> str:
    """Escape pipe and newline characters for Markdown table cells."""
    return str(value).replace("|", "\\|").replace("\n", " ")


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def format_s3_report_markdown(data: dict[str, object]) -> str:
    """Format S3 enumeration results as Markdown."""
    data = _as_dict(data)
    lines = ["# ethscan S3 Bucket Enumeration Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Domain:** {data.get('domain', '')}")
    lines.append(f"- **Region:** {data.get('region', '')}")
    lines.append(f"- **Timeout:** {data.get('timeout', '')}s")
    lines.append(f"- **Workers:** {data.get('workers', '')}")
    lines.append(f"- **Wordlist Used:** {'Yes' if data.get('wordlist_used') else 'No'}")
    lines.append(f"- **Candidates Tested:** {data.get('candidates_tested', 0)}")
    regions_checked = data.get('regions_checked') or []
    if not isinstance(regions_checked, list):
        regions_checked = []
    lines.append(f"- **Regions Checked:** {', '.join(str(r) for r in regions_checked)}")
    public_buckets = data.get('public_buckets')
    private_buckets = data.get('private_buckets')
    existing_buckets = data.get('existing_buckets')
    lines.append(f"- **Public Buckets:** {len(public_buckets) if isinstance(public_buckets, list) else 0}")
    lines.append(f"- **Private Buckets:** {len(private_buckets) if isinstance(private_buckets, list) else 0}")
    lines.append(f"- **Existing Buckets:** {len(existing_buckets) if isinstance(existing_buckets, list) else 0}")
    lines.append("")

    public = data.get("public_buckets") or []
    if not isinstance(public, list):
        public = []
    lines.append("## Public Buckets (Accessible)")
    if public:
        lines.append("| Bucket | Region | URL | DNS Resolved |")
        lines.append("|--------|--------|-----|--------------|")
        for entry in public:
            if not isinstance(entry, dict):
                continue
            lines.append(
                f"| {_escape(entry.get('bucket', ''))} | "
                f"{_escape(entry.get('region', ''))} | "
                f"{_escape(entry.get('url', ''))} | "
                f"{_escape(entry.get('dns_resolved') or 'No')} |"
            )
    else:
        lines.append("*No publicly accessible buckets found.*")
    lines.append("")

    results = data.get("results") or []
    if not isinstance(results, list):
        results = []
    lines.append("## All Bucket Results")
    if results:
        lines.append("| Bucket | Region | Exists | Public | Status | DNS Resolved | Error |")
        lines.append("|--------|--------|--------|--------|--------|--------------|-------|")
        for entry in results:
            if not isinstance(entry, dict):
                continue
            lines.append(
                f"| {_escape(entry.get('bucket', ''))} | "
                f"{_escape(entry.get('region', ''))} | "
                f"{'Yes' if entry.get('exists') else 'No'} | "
                f"{'Yes' if entry.get('public') else 'No'} | "
                f"{_escape(entry.get('status_code') or '-')} | "
                f"{_escape(entry.get('dns_resolved') or 'No')} | "
                f"{_escape(entry.get('error') or '')} |"
            )
    else:
        lines.append("*No buckets were tested.*")
    lines.append("")

    notes = data.get("notes") or []
    if not isinstance(notes, list):
        notes = []
    if notes:
        lines.append("## Notes")
        for note in notes:
            lines.append(f"- {note}")
        lines.append("")

    return "\n".join(lines)

def format_s3_report_csv(data: dict[str, object]) -> str:
    """Format S3 enumeration results as CSV.

    Emits a header row plus one row per bucket probe result (including a
    summary row). The Markdown formatter renders a per-bucket ``All Bucket
    Results`` table (Bucket | Region | Exists | Public | Status | DNS
    Resolved | Error) plus a public-bucket table with a ``URL`` column; this
    CSV previously collapsed those tables into a single row per bucket that
    dropped the ``url`` and ``dns_resolved`` fields, losing the per-bucket
    association between the bucket and its S3 endpoint URL / DNS resolution.

    Header (10 columns)::

        target,domain,bucket,region,url,status_code,dns_resolved,
        exists,public,error

    - One row per entry in ``data["results"]``; target context repeated on
      each row for self-containment.
    - ``url`` and ``dns_resolved`` are emitted as their own columns so every
      bucket probe carries its full per-item signal (including probes that
      did not resolve / returned no URL) instead of collapsing them away.
    """
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow([
        "target",
        "domain",
        "bucket",
        "region",
        "url",
        "status_code",
        "dns_resolved",
        "exists",
        "public",
        "error",
    ])
    if not isinstance(data, dict):
        return output.getvalue().rstrip("\r\n")
    results = data.get("results") or []
    if not isinstance(results, list):
        results = []
    domain = data.get("domain", "")
    for entry in results:
        if not isinstance(entry, dict):
            continue
        writer.writerow([
            data.get("target", ""),
            domain,
            entry.get("bucket", ""),
            entry.get("region", ""),
            entry.get("url", "") or "",
            entry.get("status_code", ""),
            entry.get("dns_resolved", "") or "",
            entry.get("exists", ""),
            entry.get("public", ""),
            entry.get("error", "") or "",
        ])
    return output.getvalue().rstrip("\r\n")
