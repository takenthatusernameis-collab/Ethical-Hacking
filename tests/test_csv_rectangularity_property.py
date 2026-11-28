"""Property tests: the rectangular CSV formatters must emit a single valid CSV
document whose rows all share the header's field count.

The hostile sweeps assert the formatters never raise and that the JSON
formatters emit valid JSON; they do not assert that the emitted CSV stays
rectangular. A formatter that adds a column to the header (or to a single row)
without updating the others would silently produce a ragged document that
``csv.reader`` / ``pandas.read_csv`` cannot load into a frame. These tests pin
the documented rectangular-CSV invariant for the formatters that emit one
table (``report`` / ``recon`` / ``dns`` / ``brute``) and check the output
round-trips through ``csv.reader``.

``headers`` is intentionally excluded: its CSV is a heterogeneous document
(2-column sections plus a 1-column ``finding`` block after a blank separator),
which ``tests/test_headers.py`` pins as intended.
"""

from __future__ import annotations

import csv
import io
import json
import random
import string

from ethscan import brute, dns, recon, report

# A conservative alphabet keeps the round-trip check focused on structure
# rather than on exotic quoting edge cases (csv handles those regardless).
_ALPHABET = string.ascii_letters + string.digits + " @.,-_"


def _rand_str(rng: random.Random, max_len: int = 12) -> str:
    return "".join(rng.choice(_ALPHABET) for _ in range(rng.randint(0, max_len)))


def _rows(csv_text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(csv_text)))


def _assert_rectangular(name: str, csv_text: str) -> None:
    rows = _rows(csv_text)
    assert rows, f"{name}: empty CSV output"
    width = len(rows[0])
    for index, row in enumerate(rows):
        assert len(row) == width, (
            f"{name}: row {index} has {len(row)} fields, header has {width}: {row!r}"
        )
    # The document must round-trip: re-reading yields the same rows.
    assert _rows(csv_text) == rows, f"{name}: CSV did not round-trip"


def _report_data(rng: random.Random) -> dict[str, object]:
    details = [
        {"port": rng.randint(1, 65535), "open": rng.choice([True, False])}
        for _ in range(rng.randint(0, 6))
    ]
    results = [
        {
            "password": _rand_str(rng),
            "length": rng.randint(0, 20),
            "entropy": rng.random() * 10,
            "common": rng.choice([True, False]),
            "patterns": rng.choice([True, False]),
            "too_short": rng.choice([True, False]),
            "score": rng.random() * 100,
            "verdict": rng.choice(["weak", "ok", "strong"]),
            "salt": rng.choice([True, False]),
            "pepper": rng.choice([True, False]),
        }
        for _ in range(rng.randint(0, 6))
    ]
    return {
        "scan": {
            "target": _rand_str(rng),
            "ports_scanned": len(details),
            "open_ports": [d["port"] for d in details if d["open"]],
            "details": details,
            "open_only": False,
        },
        "audit": {
            "passwords_audited": len(results),
            "min_length": None,
            "salt": False,
            "pepper": False,
            "sort_by": None,
            "sort_desc": True,
            "results": results,
        },
    }


def _recon_data(rng: random.Random) -> dict[str, object]:
    resolved = [
        {"subdomain": _rand_str(rng), "hostname": _rand_str(rng), "ip": _rand_str(rng)}
        for _ in range(rng.randint(0, 4))
    ]
    records = {
        rtype: [_rand_str(rng) for _ in range(rng.randint(0, 3))]
        for rtype in rng.sample(["A", "AAAA", "MX", "NS", "TXT"], rng.randint(0, 3))
    }
    hops = [
        {"hop": i, "ip": _rand_str(rng), "rtt_avg_ms": rng.random() * 100}
        for i in range(rng.randint(0, 4))
    ]
    return {
        "target": _rand_str(rng),
        "domain": _rand_str(rng),
        "modules_run": ["dns", "whois"],
        "subdomains": {"resolved": resolved, "subdomains_tested": 1, "resolved_count": len(resolved)},
        "dns": {"record_types_queried": list(records), "records": records, "dnspython_available": True},
        "whois": {"server": "s", "port": 43, "parsed": {"registrar": _rand_str(rng), "nameservers": [_rand_str(rng)]}},
        "geo": {"geolocation": {"status": "success", "query": _rand_str(rng), "country": _rand_str(rng)}},
        "trace": {"port": 80, "max_hops": 30, "probes_per_hop": 3, "hops": hops},
        "notes": [_rand_str(rng) for _ in range(rng.randint(0, 3))],
    }


def _dns_data(rng: random.Random) -> dict[str, object]:
    records = {
        rtype: [_rand_str(rng) for _ in range(rng.randint(0, 3))]
        for rtype in rng.sample(["A", "AAAA", "MX", "NS", "TXT"], rng.randint(0, 3))
    }
    return {
        "target": _rand_str(rng),
        "domain": _rand_str(rng),
        "record_types_queried": list(records),
        "records": records,
        "dnspython_available": True,
    }


def _brute_data(rng: random.Random) -> dict[str, object]:
    results = [
        {
            "username": _rand_str(rng),
            "password": _rand_str(rng),
            "success": rng.choice([True, False]),
            "error": rng.choice([None, _rand_str(rng)]),
        }
        for _ in range(rng.randint(0, 6))
    ]
    return {"target": _rand_str(rng), "results": results, "attempts": len(results)}


_RECTANGULAR_FORMATTERS = (
    ("report", report.format_report_csv, _report_data),
    ("recon", recon.format_recon_report_csv, _recon_data),
    ("dns", dns.format_dns_report_csv, _dns_data),
    ("brute", brute.format_brute_report_csv, _brute_data),
)


def test_rectangular_csv_formatters_stay_rectangular() -> None:
    """Every row of a rectangular CSV formatter shares the header width."""
    rng = random.Random(20261128)
    for _ in range(500):
        for name, formatter, builder in _RECTANGULAR_FORMATTERS:
            data = builder(rng)
            _assert_rectangular(name, formatter(data))


def test_rectangular_csv_formatters_empty_sections_stay_rectangular() -> None:
    """A report with empty sections still emits a rectangular document."""
    cases = {
        "report": report.format_report_csv(
            {"scan": {"details": []}, "audit": {"results": []}}
        ),
        "recon": recon.format_recon_report_csv({}),
        "dns": dns.format_dns_report_csv({"records": {}}),
        "brute": brute.format_brute_report_csv({"results": []}),
    }
    for name, csv_text in cases.items():
        _assert_rectangular(name, csv_text)


def test_json_formatters_emit_valid_json_for_rectangular_data() -> None:
    """The JSON siblings of the rectangular formatters emit valid JSON."""
    rng = random.Random(7)
    json_formatters = (
        (report.format_report_json, _report_data),
        (recon.format_recon_report_json, _recon_data),
        (dns.format_dns_report_json, _dns_data),
        (brute.format_brute_report_json, _brute_data),
    )
    for _ in range(200):
        for formatter, builder in json_formatters:
            data = builder(rng)
            json.loads(formatter(data))