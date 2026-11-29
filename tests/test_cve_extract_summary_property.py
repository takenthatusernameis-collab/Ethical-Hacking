"""Property-based tests for ethscan.cve._extract_cve_summary.

``_extract_cve_summary`` parses an untrusted NVD API response (nested
``vulnerabilities`` -> ``cve`` -> ``descriptions`` / ``metrics`` / ``references``)
into a normalized summary that drives the vulnerability report. A regression in
the English-description preference, the CVSS metric priority order
(v3.1 > v3.0 > v2), the severity upper-casing, the reference filtering, or the
"first vulnerability only" rule would silently report the wrong data. The
existing tests only cover a few fixed examples, so these lock the behaviour
against an INDEPENDENT from-scratch oracle that does not call any ethscan
helper.
"""
import random

from ethscan.cve import _extract_cve_summary

_SEED = 20261129

_SCALARS: list[object] = [None, "", "x", "en", "critical", 0, 1, 7.5, True, False, [], {}, "a,b"]
_KEYS: list[str] = [
    "id", "descriptions", "metrics", "published", "lastModified", "references",
    "cvssMetricV31", "cvssMetricV30", "cvssMetricV2", "cvssData", "baseSeverity",
    "baseScore", "lang", "value", "url", "cve", "vulnerabilities",
]


def _oracle(cve_data: object) -> dict[str, object]:
    if not isinstance(cve_data, dict):
        return {}
    vulns_raw = cve_data.get("vulnerabilities")
    vulns = vulns_raw if isinstance(vulns_raw, list) else []
    if not vulns:
        return {}
    first = vulns[0]
    if not isinstance(first, dict):
        return {}
    cve_raw = first.get("cve")
    cve = cve_raw if isinstance(cve_raw, dict) else {}
    if not cve:
        return {}
    cve_id = cve.get("id") or ""
    descriptions_raw = cve.get("descriptions")
    descriptions = descriptions_raw if isinstance(descriptions_raw, list) else []
    description = ""
    for entry in descriptions:
        if isinstance(entry, dict) and entry.get("lang") == "en":
            description = entry.get("value") or ""
            break
    if not description and descriptions and isinstance(descriptions[0], dict):
        description = descriptions[0].get("value") or ""
    metrics_raw = cve.get("metrics")
    metrics = metrics_raw if isinstance(metrics_raw, dict) else {}
    cvss: dict[str, object] = {}
    for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        entries_raw = metrics.get(key)
        entries = entries_raw if isinstance(entries_raw, list) else []
        if entries and isinstance(entries[0], dict):
            cvss_raw = entries[0].get("cvssData")
            cvss = cvss_raw if isinstance(cvss_raw, dict) else {}
            break
    severity_raw = cvss.get("baseSeverity")
    severity = str(severity_raw).upper() if severity_raw else None
    score = cvss.get("baseScore")
    published = cve.get("published") or ""
    last_modified = cve.get("lastModified") or ""
    references_raw = cve.get("references")
    references = [
        r.get("url")
        for r in (references_raw if isinstance(references_raw, list) else [])
        if isinstance(r, dict) and r.get("url")
    ]
    return {
        "id": cve_id,
        "description": description,
        "severity": severity,
        "score": score,
        "published": published,
        "last_modified": last_modified,
        "references": references,
    }


def _rand_value(rng: random.Random, depth: int = 0) -> object:
    if depth > 3 or rng.random() < 0.5:
        return rng.choice(_SCALARS)
    if rng.random() < 0.5:
        return [_rand_value(rng, depth + 1) for _ in range(rng.randint(0, 3))]
    return {rng.choice(_KEYS): _rand_value(rng, depth + 1) for _ in range(rng.randint(0, 4))}


def _gen_cve(rng: random.Random) -> object:
    r = rng.random()
    if r < 0.1:
        return _rand_value(rng)
    if r < 0.2:
        return {}
    cve: dict[str, object] = {}
    for _ in range(rng.randint(0, 6)):
        cve[rng.choice(_KEYS)] = _rand_value(rng)
    if rng.random() < 0.7:
        cve["id"] = rng.choice(["CVE-2024-1234", "", None, 123])
    if rng.random() < 0.7:
        cve["descriptions"] = [
            {"lang": rng.choice(["en", "fr", "en"]), "value": rng.choice(["desc", "", None])}
            for _ in range(rng.randint(0, 3))
        ]
    if rng.random() < 0.6:
        cve["metrics"] = {
            rng.choice(["cvssMetricV31", "cvssMetricV30", "cvssMetricV2"]): [
                {
                    "cvssData": {
                        "baseSeverity": rng.choice(["HIGH", "critical", None, ""]),
                        "baseScore": rng.choice([9.8, 0, None]),
                    }
                }
            ]
        }
    vuln: object = {"cve": cve} if rng.random() < 0.9 else _rand_value(rng)
    data: object = {"vulnerabilities": [vuln] if rng.random() < 0.9 else _rand_value(rng)}
    if rng.random() < 0.1:
        data = _rand_value(rng)
    return data


def test_extract_cve_summary_matches_oracle_random() -> None:
    rng = random.Random(_SEED)
    for _ in range(3000):
        data = _gen_cve(rng)
        assert _extract_cve_summary(data) == _oracle(data), data


def test_extract_cve_summary_non_dict_and_empty() -> None:
    assert _extract_cve_summary(None) == {}
    assert _extract_cve_summary("x") == {}
    assert _extract_cve_summary({}) == {}
    assert _extract_cve_summary({"vulnerabilities": []}) == {}
    assert _extract_cve_summary({"vulnerabilities": "notalist"}) == {}
    assert _extract_cve_summary({"vulnerabilities": [42]}) == {}
    assert _extract_cve_summary({"vulnerabilities": [{"cve": {}}]}) == {}


def test_extract_cve_summary_english_description_preferred() -> None:
    data = {
        "vulnerabilities": [
            {
                "cve": {
                    "id": "CVE-1",
                    "descriptions": [
                        {"lang": "fr", "value": "fr-desc"},
                        {"lang": "en", "value": "en-desc"},
                    ],
                }
            }
        ]
    }
    assert _extract_cve_summary(data)["description"] == "en-desc"


def test_extract_cve_summary_description_fallback_to_first() -> None:
    data = {
        "vulnerabilities": [
            {"cve": {"id": "CVE-1", "descriptions": [{"lang": "fr", "value": "fr-desc"}]}}
        ]
    }
    assert _extract_cve_summary(data)["description"] == "fr-desc"


def test_extract_cve_summary_cvss_metric_priority() -> None:
    def _wrap(metrics: dict[str, object]) -> dict[str, object]:
        return {"vulnerabilities": [{"cve": {"id": "CVE-1", "metrics": metrics}}]}

    v31 = {"cvssMetricV31": [{"cvssData": {"baseSeverity": "high", "baseScore": 7.0}}]}
    v30 = {"cvssMetricV30": [{"cvssData": {"baseSeverity": "low", "baseScore": 2.0}}]}
    v2 = {"cvssMetricV2": [{"cvssData": {"baseSeverity": "critical", "baseScore": 9.0}}]}
    # v3.1 wins over v3.0 and v2.
    summary = _extract_cve_summary(_wrap({**v31, **v30, **v2}))
    assert summary["severity"] == "HIGH"
    assert summary["score"] == 7.0
    # v3.0 wins over v2 when v3.1 absent.
    summary = _extract_cve_summary(_wrap({**v30, **v2}))
    assert summary["severity"] == "LOW"
    assert summary["score"] == 2.0


def test_extract_cve_summary_severity_uppercased_and_none_when_missing() -> None:
    data = {
        "vulnerabilities": [
            {"cve": {"id": "CVE-1", "metrics": {"cvssMetricV31": [{"cvssData": {"baseSeverity": "critical"}}]}}}
        ]
    }
    assert _extract_cve_summary(data)["severity"] == "CRITICAL"
    data2 = {"vulnerabilities": [{"cve": {"id": "CVE-1", "metrics": {}}}]}
    assert _extract_cve_summary(data2)["severity"] is None


def test_extract_cve_summary_references_filtered() -> None:
    data = {
        "vulnerabilities": [
            {
                "cve": {
                    "id": "CVE-1",
                    "references": [
                        {"url": "http://a"},
                        {"nodurl": "x"},
                        "notadict",
                        {"url": ""},
                        {"url": "http://b"},
                    ],
                }
            }
        ]
    }
    assert _extract_cve_summary(data)["references"] == ["http://a", "http://b"]


def test_extract_cve_summary_first_vulnerability_only() -> None:
    data = {
        "vulnerabilities": [
            {"cve": {"id": "CVE-FIRST"}},
            {"cve": {"id": "CVE-SECOND"}},
        ]
    }
    assert _extract_cve_summary(data)["id"] == "CVE-FIRST"