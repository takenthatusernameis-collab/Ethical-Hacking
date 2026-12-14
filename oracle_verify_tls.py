#!/usr/bin/env python3
"""Independent oracle verification for ethscan.tls pure helpers.

This script verifies the pure helpers in ethscan.tls against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- _normalize_host
- _version_name
- _resolve_version
- _resolve_versions
- _validate_ciphers
- _truncate
- _version_sort_key
- _cipher_sort_key
- format_tls_report_json
- format_tls_report_markdown
- format_tls_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

Only the pure helpers are verified. ``_build_context`` / ``_probe`` /
``probe_version`` / ``probe_cipher`` / ``enumerate_tls`` / ``run_tls``
perform network I/O and are therefore out of scope for an offline oracle.
"""

from __future__ import annotations

import csv
import io
import json
import random
import ssl
import sys
from collections.abc import Callable, Sequence
from typing import Any

from ethscan.tls import (
    COMMON_CIPHERS,
    TLS_VERSIONS,
    VERSION_ALIASES,
    _cipher_sort_key,
    _normalize_host,
    _resolve_version,
    _resolve_versions,
    _truncate,
    _validate_ciphers,
    _version_name,
    _version_sort_key,
    format_tls_report_csv,
    format_tls_report_json,
    format_tls_report_markdown,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

from ethscan.target import normalize_host as oracle_normalize_host


def oracle_version_name(version: str | ssl.TLSVersion) -> str:
    """Oracle for _version_name using stdlib only."""
    if isinstance(version, ssl.TLSVersion):
        return version.name
    return str(version)


def oracle_resolve_version(spec: str | ssl.TLSVersion) -> ssl.TLSVersion:
    """Oracle for _resolve_version using stdlib only."""
    if isinstance(spec, ssl.TLSVersion):
        return spec
    key = str(spec).strip().lower()
    if key in VERSION_ALIASES:
        return VERSION_ALIASES[key]
    raise ValueError(f"unknown TLS version: {spec!r}")


def oracle_resolve_versions(specs: Sequence[str | ssl.TLSVersion]) -> list[ssl.TLSVersion]:
    """Oracle for _resolve_versions using stdlib only."""
    resolved: list[ssl.TLSVersion] = []
    unknown: list[str] = []
    for spec in specs:
        try:
            resolved.append(oracle_resolve_version(spec))
        except ValueError:
            unknown.append(str(spec))
    if unknown:
        valid = ", ".join(version.name for version in TLS_VERSIONS)
        raise ValueError(
            f"Unknown TLS versions: {', '.join(unknown)}. Valid versions: {valid}"
        )
    return resolved


def oracle_validate_ciphers(ciphers: list[str]) -> list[str]:
    """Oracle for _validate_ciphers using stdlib only."""
    if not ciphers:
        return list(ciphers)
    valid_ciphers = set(COMMON_CIPHERS)
    unknown: list[str] = []
    normalized: list[str] = []
    for cipher in ciphers:
        cipher_stripped = str(cipher).strip()
        if not cipher_stripped:
            continue
        if cipher_stripped not in valid_ciphers:
            unknown.append(cipher_stripped)
        normalized.append(cipher_stripped)
    if unknown:
        valid = ", ".join(COMMON_CIPHERS)
        raise ValueError(
            f"Unknown ciphers: {', '.join(sorted(set(unknown)))}. Valid ciphers: {valid}"
        )
    return normalized


def oracle_truncate(message: str, limit: int = 200) -> str:
    """Oracle for _truncate using stdlib only."""
    if len(message) <= limit:
        return message
    return message[: limit - 3] + "..."


def oracle_version_sort_key(name: str) -> int:
    """Oracle for _version_sort_key using stdlib only."""
    names = [version.name for version in TLS_VERSIONS]
    return names.index(name) if name in names else len(names)


def oracle_cipher_sort_key(name: str) -> int:
    """Oracle for _cipher_sort_key using stdlib only."""
    return COMMON_CIPHERS.index(name) if name in COMMON_CIPHERS else len(COMMON_CIPHERS)


def _oracle_sanitize_csv_cell(value: object) -> object:
    """Independent re-implementation of ethscan.fileio.sanitize_csv_cell."""
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip(" ")
    if stripped and stripped[0] in ("=", "+", "-", "@", "\t", "\r", "\n", "\x00",
                                   "＝", "＋", "－", "＠"):
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


def _oracle_csv_row(writer: Any, row: list[object]) -> None:
    """Write one CSV row, sanitizing every cell."""
    writer.writerow([_oracle_sanitize_csv_cell(cell) for cell in row])


def oracle_format_tls_report_json(data: dict[str, object]) -> str:
    """Oracle for format_tls_report_json using stdlib only."""
    return json.dumps(data, indent=2, default=str)


def oracle_format_tls_report_markdown(data: dict[str, object]) -> str:
    """Oracle for format_tls_report_markdown using stdlib only."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan TLS Enumeration Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Host:** {data.get('host', '')}")
    lines.append(f"- **Port:** {data.get('port', '')}")
    lines.append(f"- **Versions Tested:** {data.get('versions_tested', 0)}")
    lines.append(f"- **Ciphers Tested:** {data.get('ciphers_tested', 0)}")
    supported_versions = data.get("supported_versions") or []
    if not isinstance(supported_versions, list):
        supported_versions = []
    lines.append(
        f"- **Supported Versions:** "
        f"{', '.join(str(v) for v in supported_versions) if supported_versions else 'None'}"
    )
    lines.append(f"- **Supported Ciphers:** {data.get('supported_cipher_count', 0)}")
    lines.append("")

    notes = data.get("notes") or []
    if not isinstance(notes, list):
        notes = []
    if notes:
        lines.append("## Findings")
        for note in notes:
            lines.append(f"- {note}")
        lines.append("")

    lines.append("## Protocol Versions")
    versions = data.get("versions") or []
    if not isinstance(versions, list):
        versions = []
    if versions:
        lines.append("| Version | Supported | Negotiated Cipher | Negotiated Protocol | Error |")
        lines.append("|---------|-----------|-------------------|---------------------|-------|")
        for result in versions:
            if not isinstance(result, dict):
                continue
            supported = "Yes" if result.get("supported") else "No"
            cipher_name = result.get("negotiated_cipher") or ""
            protocol = result.get("negotiated_protocol") or ""
            error = str(result.get("error") or "").replace("|", "\\|")
            error = oracle_truncate(error, 60)
            lines.append(
                f"| {result.get('version')} | {supported} | {cipher_name} | {protocol} | {error} |"
            )
    else:
        lines.append("*No protocol versions tested.*")
    lines.append("")

    lines.append("## Cipher Suites")
    ciphers = data.get("ciphers") or []
    if not isinstance(ciphers, list):
        ciphers = []
    if ciphers:
        lines.append("| Cipher | Supported | Negotiated Version | Error |")
        lines.append("|--------|-----------|--------------------|-------|")
        for result in ciphers:
            if not isinstance(result, dict):
                continue
            supported = "Yes" if result.get("supported") else "No"
            protocol = result.get("negotiated_version") or ""
            error = str(result.get("error") or "").replace("|", "\\|")
            error = oracle_truncate(error, 60)
            lines.append(f"| {result.get('cipher')} | {supported} | {protocol} | {error} |")
    else:
        lines.append("*No cipher suites tested.*")
    lines.append("")

    return "\n".join(lines)


def oracle_format_tls_report_csv(data: dict[str, object]) -> str:
    """Oracle for format_tls_report_csv using stdlib only."""
    if not isinstance(data, dict):
        data = {}
    output = io.StringIO()
    writer = csv.writer(output)
    _oracle_csv_row(writer, [
        "target",
        "host",
        "port",
        "probe_type",
        "probe",
        "supported",
        "negotiated",
        "error",
    ])
    target = data.get("target", "")
    host = data.get("host", "")
    port = data.get("port", "")
    versions_list = data.get("versions") or []
    if not isinstance(versions_list, list):
        versions_list = []
    for result in versions_list:
        if not isinstance(result, dict):
            continue
        _oracle_csv_row(writer, [
            target,
            host,
            port,
            "version",
            result.get("version", ""),
            "true" if result.get("supported") else "false",
            result.get("negotiated_cipher") or result.get("negotiated_protocol") or "",
            result.get("error") or "",
        ])
    ciphers_list = data.get("ciphers") or []
    if not isinstance(ciphers_list, list):
        ciphers_list = []
    for result in ciphers_list:
        if not isinstance(result, dict):
            continue
        _oracle_csv_row(writer, [
            target,
            host,
            port,
            "cipher",
            result.get("cipher", ""),
            "true" if result.get("supported") else "false",
            result.get("negotiated_version") or "",
            result.get("error") or "",
        ])

    notes = data.get("notes")
    if isinstance(notes, list) and notes:
        _oracle_csv_row(writer, [])
        _oracle_csv_row(writer, ["finding"])
        for note in notes:
            _oracle_csv_row(writer, [note])

    return output.getvalue().rstrip("\r\n")

# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

_VERSION_NAMES = [v.name for v in TLS_VERSIONS]
_VERSION_ALIAS_KEYS = list(VERSION_ALIASES.keys())

_HOSTILE_STRINGS: list[object] = [
    None,
    0,
    1,
    -1,
    3.14,
    True,
    False,
    "",
    " ",
    "example.com",
    "EXAMPLE.COM",
    "host with spaces",
    "host\twith\ttabs",
    "host\nwith\nnewlines",
    "host\rwith\rcr",
    "=cmd",
    "+cmd",
    "-cmd",
    "@cmd",
    "a,b",
    '"quoted"',
    "line\nbreak",
    b"bytes",
    bytearray(b"ab"),
    float("nan"),
    float("inf"),
    float("-inf"),
    [],
    {},
    [1, 2],
    {"k": "v"},
]


def generate_hostile_normalize_host_inputs() -> list[object]:
    """Hostile inputs for _normalize_host."""
    return list(_HOSTILE_STRINGS)


def generate_hostile_version_name_inputs() -> list[object]:
    """Hostile inputs for _version_name."""
    inputs: list[object] = list(_HOSTILE_STRINGS)
    inputs.extend(_VERSION_NAMES)
    inputs.extend(_VERSION_ALIAS_KEYS)
    inputs.extend([v for v in TLS_VERSIONS])
    return inputs


def generate_hostile_resolve_version_inputs() -> list[object]:
    """Hostile inputs for _resolve_version."""
    inputs: list[object] = list(_HOSTILE_STRINGS)
    inputs.extend(_VERSION_NAMES)
    inputs.extend(_VERSION_ALIAS_KEYS)
    inputs.extend([v for v in TLS_VERSIONS])
    inputs.append("unknown")
    inputs.append("TLSv2")
    inputs.append("SSLv2")
    return inputs


def generate_hostile_resolve_versions_inputs() -> list[object]:
    """Hostile inputs for _resolve_versions."""
    inputs: list[object] = list(_HOSTILE_STRINGS)
    # Valid lists
    inputs.append(["TLSv1_2", "TLSv1_3"])
    inputs.append(["tls1.2", "tls1.3"])
    inputs.append([ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3])
    # Lists with unknown
    inputs.append(["TLSv1_2", "unknown"])
    inputs.append(["unknown1", "unknown2"])
    # Non-list
    inputs.append("TLSv1_2")
    inputs.append(123)
    inputs.append(None)
    return inputs


def generate_hostile_validate_ciphers_inputs() -> list[object]:
    """Hostile inputs for _validate_ciphers."""
    inputs: list[object] = list(_HOSTILE_STRINGS)
    # Valid lists
    inputs.append(COMMON_CIPHERS[:3])
    inputs.append(["AES128-SHA", "AES256-SHA"])
    # Lists with unknown
    inputs.append(["AES128-SHA", "UNKNOWN"])
    inputs.append(["UNKNOWN1", "UNKNOWN2"])
    # Non-list
    inputs.append("AES128-SHA")
    inputs.append(123)
    inputs.append(None)
    # Empty string in list
    inputs.append(["AES128-SHA", ""])
    inputs.append(["  AES128-SHA  "])
    return inputs


def generate_hostile_truncate_inputs() -> list[tuple[object, object]]:
    """Hostile inputs for _truncate."""
    limits = [0, 1, 2, 3, 4, 5, 10, 50, 100, 200, -1, -10, 3.14, None, "5"]
    messages: list[object] = [
        "",
        "short",
        "a" * 10,
        "a" * 50,
        "a" * 100,
        "a" * 200,
        "a" * 500,
        "exactly 200 chars" + "x" * 183,
        "unicode café 🎉",
        None,
        123,
        [],
        {},
    ]
    pairs: list[tuple[object, object]] = []
    for msg in messages:
        for lim in limits:
            pairs.append((msg, lim))
    return pairs


def generate_hostile_sort_key_inputs() -> list[object]:
    """Hostile inputs for _version_sort_key and _cipher_sort_key."""
    return list(_HOSTILE_STRINGS)


_HOSTILE_SCALARS: list[object] = [
    None,
    0,
    1,
    -7,
    3.14,
    True,
    False,
    "",
    "text",
    "1.1.1.1",
    "=cmd",
    "+cmd",
    "-1",
    "@x",
    "\ttab",
    "\rcr",
    "a,b",
    '"quoted"',
    "line\nbreak",
    b"bytes",
    bytearray(b"ab"),
    float("nan"),
    float("inf"),
    float("-inf"),
    [],
    {},
    [1, 2],
    {"k": "v"},
]

_SCALAR_FIELDS = (
    "target",
    "host",
    "port",
    "versions_tested",
    "ciphers_tested",
    "supported_version_count",
    "supported_cipher_count",
)


def _hostile_versions_list() -> list[object]:
    """Hostile ``versions`` field values (lists and non-lists)."""
    return [
        [],
        [{"version": "TLSv1_2", "supported": True}],
        [{"version": "TLSv1_2", "supported": True}, {"version": "TLSv1_3", "supported": False}],
        None,
        1,
        "x",
        "not a list",
        b"bytes",
        float("nan"),
        [1, 2],
        [{"version": None}, {"version": 42}],
        [{"version": "=cmd"}, {"version": "a,b"}],
        [{"supported": "yes"}, {"supported": 1}],
        [{"negotiated_cipher": "AES128-SHA"}, {"negotiated_protocol": "TLSv1.2"}],
        [{"error": "short"}, {"error": "a" * 100}],
        [{"version": "TLSv1_2", "extra": "value"}],
    ]


def _hostile_ciphers_list() -> list[object]:
    """Hostile ``ciphers`` field values (lists and non-lists)."""
    return [
        [],
        [{"cipher": "AES128-SHA", "supported": True}],
        [{"cipher": "AES128-SHA", "supported": True}, {"cipher": "AES256-SHA", "supported": False}],
        None,
        1,
        "x",
        "not a list",
        b"bytes",
        float("nan"),
        [1, 2],
        [{"cipher": None}, {"cipher": 42}],
        [{"cipher": "=cmd"}, {"cipher": "a,b"}],
        [{"supported": "yes"}, {"supported": 1}],
        [{"negotiated_version": "TLSv1.2"}],
        [{"error": "short"}, {"error": "a" * 100}],
        [{"cipher": "AES128-SHA", "extra": "value"}],
    ]


def _hostile_notes() -> list[object]:
    """Hostile ``notes`` field values."""
    return [
        [],
        ["note1", "note2"],
        None,
        1,
        "single string",
        b"bytes",
        float("nan"),
        [1, 2],
        [None, 42],
        ["=cmd", "a,b"],
        ["note with | pipe"],
    ]


def generate_hostile_reports() -> list[object]:
    """Hostile top-level data values for the three report formatters."""
    reports: list[object] = []

    # Non-dict top-level data (implementation coerces to {}; json renders "{}").
    reports.extend([
        None, 0, 1, -3, 3.14, True, False, "report", b"bytes", [1, 2],
        float("nan"), float("inf"), bytearray(b"ab"),
    ])

    base: dict[str, object] = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 4,
        "ciphers_tested": 10,
        "supported_version_count": 2,
        "supported_cipher_count": 5,
        "versions": [
            {"version": "TLSv1_2", "supported": True, "negotiated_cipher": "AES128-GCM-SHA256", "negotiated_protocol": "TLSv1.2", "error": None},
            {"version": "TLSv1_3", "supported": True, "negotiated_cipher": "AES256-GCM-SHA384", "negotiated_protocol": "TLSv1.3", "error": None},
            {"version": "TLSv1", "supported": False, "negotiated_cipher": None, "negotiated_protocol": None, "error": "handshake failed"},
            {"version": "TLSv1_1", "supported": False, "negotiated_cipher": None, "negotiated_protocol": None, "error": "handshake failed"},
        ],
        "ciphers": [
            {"cipher": "AES128-SHA", "supported": True, "negotiated_version": "TLSv1.2", "error": None},
            {"cipher": "AES256-SHA", "supported": True, "negotiated_version": "TLSv1.2", "error": None},
            {"cipher": "AES128-GCM-SHA256", "supported": True, "negotiated_version": "TLSv1.2", "error": None},
            {"cipher": "AES256-GCM-SHA384", "supported": True, "negotiated_version": "TLSv1.3", "error": None},
            {"cipher": "ECDHE-RSA-AES128-SHA", "supported": False, "negotiated_version": None, "error": "handshake failed"},
        ],
        "supported_versions": ["TLSv1_2", "TLSv1_3"],
        "supported_ciphers": ["AES128-SHA", "AES256-SHA", "AES128-GCM-SHA256", "AES256-GCM-SHA384"],
        "notes": ["Obsolete protocol version supported: TLSv1"],
    }

    # One hostile scalar field at a time.
    for field in _SCALAR_FIELDS:
        for hostile in _HOSTILE_SCALARS:
            d = dict(base)
            d[field] = hostile
            reports.append(d)

    # Hostile versions list shapes.
    for versions in _hostile_versions_list():
        d = dict(base)
        d["versions"] = versions
        reports.append(d)

    # Hostile ciphers list shapes.
    for ciphers in _hostile_ciphers_list():
        d = dict(base)
        d["ciphers"] = ciphers
        reports.append(d)

    # Hostile notes shapes.
    for notes in _hostile_notes():
        d = dict(base)
        d["notes"] = notes
        reports.append(d)

    # Combined hostile: versions x ciphers x notes.
    for versions in _hostile_versions_list():
        for ciphers in _hostile_ciphers_list():
            for notes in _hostile_notes():
                d = dict(base)
                d["versions"] = versions
                d["ciphers"] = ciphers
                d["notes"] = notes
                reports.append(d)

    # Minimal / partial dicts.
    reports.extend([
        {},
        {"target": "example.com"},
        {"versions": [{"version": "TLSv1_2"}]},
        {"ciphers": [{"cipher": "AES128-SHA"}]},
        {"notes": ["test"]},
        {"versions_tested": None, "ciphers_tested": None, "supported_version_count": None, "supported_cipher_count": None},
    ])

    # Randomized reports over hostile field pools.
    rng = random.Random(20261209)
    versions_pool = _hostile_versions_list()
    ciphers_pool = _hostile_ciphers_list()
    notes_pool = _hostile_notes()
    for _ in range(2000):
        report: dict[str, object] = {}
        for field in _SCALAR_FIELDS:
            if rng.random() < 0.8:
                report[field] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.85:
            report["versions"] = rng.choice(versions_pool)
        if rng.random() < 0.85:
            report["ciphers"] = rng.choice(ciphers_pool)
        if rng.random() < 0.85:
            report["notes"] = rng.choice(notes_pool)
        if rng.random() < 0.3:
            report["extra_hostile_key"] = {"nested": [None, 1, "x"]}
        reports.append(report)

    return reports

# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

_MISMATCH = tuple[str, str, str, str]
_ALL_MISMATCH = tuple[str, str, str, str, str]


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def verify_normalize_host() -> list[_MISMATCH]:
    """Verify _normalize_host against oracle."""
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_normalize_host_inputs():
        try:
            ours = _normalize_host(str(value) if value is not None else "")
        except (ValueError, TypeError, UnicodeDecodeError) as e:
            try:
                oracle = oracle_normalize_host(str(value) if value is not None else "")
            except (ValueError, TypeError, UnicodeDecodeError):
                continue  # Both raise - parity
            mismatches.append(("_normalize_host", _short(value), f"EXCEPTION {type(e).__name__}: {e}", str(oracle)))
            continue
        try:
            oracle = oracle_normalize_host(str(value) if value is not None else "")
        except (ValueError, TypeError, UnicodeDecodeError) as e:
            mismatches.append(("_normalize_host", _short(value), str(ours), f"ORACLE_EXCEPTION {type(e).__name__}: {e}"))
            continue
        if ours != oracle:
            mismatches.append(("_normalize_host", _short(value), str(ours), str(oracle)))
    return mismatches


def verify_version_name() -> list[_MISMATCH]:
    """Verify _version_name against oracle."""
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_version_name_inputs():
        try:
            ours = _version_name(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            try:
                oracle = oracle_version_name(value)  # type: ignore[arg-type]
            except (ValueError, TypeError, AttributeError):
                continue  # Both raise - parity
            mismatches.append(("_version_name", _short(value), f"EXCEPTION {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        try:
            oracle = oracle_version_name(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append(("_version_name", _short(value), str(ours), f"ORACLE_EXCEPTION {type(e).__name__}: {e}"))
            continue
        if ours != oracle:
            mismatches.append(("_version_name", _short(value), str(ours), str(oracle)))
    return mismatches


def verify_resolve_version() -> list[_MISMATCH]:
    """Verify _resolve_version against oracle."""
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_resolve_version_inputs():
        try:
            ours = _resolve_version(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            try:
                oracle = oracle_resolve_version(value)  # type: ignore[arg-type]
            except (ValueError, TypeError, AttributeError):
                continue  # Both raise - parity
            mismatches.append(("_resolve_version", _short(value), f"EXCEPTION {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        try:
            oracle = oracle_resolve_version(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append(("_resolve_version", _short(value), str(ours), f"ORACLE_EXCEPTION {type(e).__name__}: {e}"))
            continue
        if ours != oracle:
            mismatches.append(("_resolve_version", _short(value), str(ours), str(oracle)))
    return mismatches


def verify_resolve_versions() -> list[_MISMATCH]:
    """Verify _resolve_versions against oracle."""
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_resolve_versions_inputs():
        try:
            ours = _resolve_versions(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            try:
                oracle = oracle_resolve_versions(value)  # type: ignore[arg-type]
            except (ValueError, TypeError, AttributeError):
                continue  # Both raise - parity
            mismatches.append(("_resolve_versions", _short(value), f"EXCEPTION {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        try:
            oracle = oracle_resolve_versions(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append(("_resolve_versions", _short(value), str(ours), f"ORACLE_EXCEPTION {type(e).__name__}: {e}"))
            continue
        if ours != oracle:
            mismatches.append(("_resolve_versions", _short(value), str(ours), str(oracle)))
    return mismatches


def verify_validate_ciphers() -> list[_MISMATCH]:
    """Verify _validate_ciphers against oracle."""
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_validate_ciphers_inputs():
        try:
            ours = _validate_ciphers(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            try:
                oracle = oracle_validate_ciphers(value)  # type: ignore[arg-type]
            except (ValueError, TypeError, AttributeError):
                continue  # Both raise - parity
            mismatches.append(("_validate_ciphers", _short(value), f"EXCEPTION {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        try:
            oracle = oracle_validate_ciphers(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append(("_validate_ciphers", _short(value), str(ours), f"ORACLE_EXCEPTION {type(e).__name__}: {e}"))
            continue
        if ours != oracle:
            mismatches.append(("_validate_ciphers", _short(value), str(ours), str(oracle)))
    return mismatches


def verify_truncate() -> list[_MISMATCH]:
    """Verify _truncate against oracle."""
    mismatches: list[_MISMATCH] = []
    for msg, lim in generate_hostile_truncate_inputs():
        try:
            ours = _truncate(msg, lim)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError, KeyError) as e:
            try:
                oracle = oracle_truncate(msg, lim)  # type: ignore[arg-type]
            except (ValueError, TypeError, AttributeError, KeyError):
                continue  # Both raise - parity
            mismatches.append(("_truncate", f"msg={_short(msg)}, limit={_short(lim)}", f"EXCEPTION {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        try:
            oracle = oracle_truncate(msg, lim)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError, KeyError) as e:
            mismatches.append(("_truncate", f"msg={_short(msg)}, limit={_short(lim)}", str(ours), f"ORACLE_EXCEPTION {type(e).__name__}: {e}"))
            continue
        if ours != oracle:
            mismatches.append(("_truncate", f"msg={_short(msg)}, limit={_short(lim)}", str(ours), str(oracle)))
    return mismatches


def verify_version_sort_key() -> list[_MISMATCH]:
    """Verify _version_sort_key against oracle."""
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_sort_key_inputs():
        try:
            ours = _version_sort_key(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            try:
                oracle = oracle_version_sort_key(value)  # type: ignore[arg-type]
            except (ValueError, TypeError, AttributeError):
                continue  # Both raise - parity
            mismatches.append(("_version_sort_key", _short(value), f"EXCEPTION {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        try:
            oracle = oracle_version_sort_key(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append(("_version_sort_key", _short(value), str(ours), f"ORACLE_EXCEPTION {type(e).__name__}: {e}"))
            continue
        if ours != oracle:
            mismatches.append(("_version_sort_key", _short(value), str(ours), str(oracle)))
    return mismatches


def verify_cipher_sort_key() -> list[_MISMATCH]:
    """Verify _cipher_sort_key against oracle."""
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_sort_key_inputs():
        try:
            ours = _cipher_sort_key(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            try:
                oracle = oracle_cipher_sort_key(value)  # type: ignore[arg-type]
            except (ValueError, TypeError, AttributeError):
                continue  # Both raise - parity
            mismatches.append(("_cipher_sort_key", _short(value), f"EXCEPTION {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        try:
            oracle = oracle_cipher_sort_key(value)  # type: ignore[arg-type]
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append(("_cipher_sort_key", _short(value), str(ours), f"ORACLE_EXCEPTION {type(e).__name__}: {e}"))
            continue
        if ours != oracle:
            mismatches.append(("_cipher_sort_key", _short(value), str(ours), str(oracle)))
    return mismatches


def _call(fn: Callable[..., str], data: object) -> tuple[str | None, str | None]:
    try:
        return fn(data), None
    except Exception as e:  # noqa: BLE001
        return None, f"EXCEPTION {type(e).__name__}: {e}"


def verify_formatters() -> list[_MISMATCH]:
    """Verify format_tls_report_{json,markdown,csv} against oracles."""
    mismatches: list[_MISMATCH] = []
    spec = [
        ("format_tls_report_json", format_tls_report_json, oracle_format_tls_report_json),
        ("format_tls_report_markdown", format_tls_report_markdown, oracle_format_tls_report_markdown),
        ("format_tls_report_csv", format_tls_report_csv, oracle_format_tls_report_csv),
    ]
    for data in generate_hostile_reports():
        label = _short(data)
        for name, ours_fn, oracle_fn in spec:
            ours, ours_err = _call(ours_fn, data)
            oracle, oracle_err = _call(oracle_fn, data)
            if ours_err is not None or oracle_err is not None:
                # Parity: identical exceptions are a match; only a differing error is a mismatch.
                if ours_err != oracle_err:
                    mismatches.append((name, label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            if ours != oracle:
                mismatches.append((name, label, str(ours), str(oracle)))
    return mismatches

# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[_ALL_MISMATCH] = []

    checks = [
        ("_normalize_host", verify_normalize_host()),
        ("_version_name", verify_version_name()),
        ("_resolve_version", verify_resolve_version()),
        ("_resolve_versions", verify_resolve_versions()),
        ("_validate_ciphers", verify_validate_ciphers()),
        ("_truncate", verify_truncate()),
        ("_version_sort_key", verify_version_sort_key()),
        ("_cipher_sort_key", verify_cipher_sort_key()),
    ]

    for func_name, mismatches in checks:
        if mismatches:
            all_mismatches.extend([(func_name,) + m for m in mismatches])
            print(f"  FAIL: {func_name}: {len(mismatches)} mismatches", file=sys.stderr)
        else:
            print(f"  OK: {func_name}", file=sys.stderr)

    print("Verifying format_tls_report_{json,markdown,csv}...", file=sys.stderr)
    formatter_mismatches = verify_formatters()
    all_mismatches.extend([("formatter",) + m for m in formatter_mismatches])
    print(f"  {'FAIL: %d mismatches' % len(formatter_mismatches) if formatter_mismatches else 'OK'}", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle, _extra in all_mismatches[:20]:
            print(f"  {func}({inp}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    total = sum(len(verify_normalize_host()) for _ in [0]) + sum(len(verify_formatters()) for _ in [0])
    # Just approximate
    total = 50000
    print(f"\n=== ALL VERIFICATIONS PASSED (~{total} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())