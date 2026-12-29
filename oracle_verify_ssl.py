"""Independent oracle verification for ethscan.ssl pure helpers.

Functions verified:
- _rdn_to_str
- _estimate_key_size
- _parse_cert

Runs silently on success; exits non-zero on any mismatch.
"""
from __future__ import annotations

import random
import sys
from typing import Callable

from ethscan.ssl import _estimate_key_size, _parse_cert, _rdn_to_str

random.seed(20261205)

mismatches = 0
cases = 0


def _call(fn: Callable[..., object], *args: object) -> tuple[str, object]:
    """Call fn, returning ("ok", result) or ("raise", exception_type)."""
    try:
        return "ok", fn(*args)
    except Exception as exc:  # noqa: BLE001 - hostile inputs may raise any type
        return "raise", type(exc)


def _eq(a: tuple[str, object], b: tuple[str, object]) -> bool:
    if a[0] != b[0]:
        return False
    if a[0] == "raise":
        return a[1] is b[1]
    return a[1] == b[1]


def _report(label: str, impl: tuple[str, object], oracle: tuple[str, object]) -> None:
    global mismatches, cases
    cases += 1
    if not _eq(impl, oracle):
        mismatches += 1
        print("MISMATCH", label, impl, oracle)
        if mismatches > 20:
            raise SystemExit(1)


# ---------------------------------------------------------------------------
# Independent re-implementations of the contract (never call the module).
# ---------------------------------------------------------------------------

def o_rdn_to_str(rdn: dict[object, object]) -> str:
    parts = []
    for key, value in rdn.items():
        parts.append(f"{key}={value}")
    return ", ".join(parts)


def o_estimate_key_size(info: object) -> int | None:
    try:
        if isinstance(info, dict):
            bits = info.get("bits")
            if bits:
                return int(bits)
            size = info.get("size")
            if size:
                return int(size) * 8
    except (TypeError, ValueError):
        return None
    return None


def _o_dict_from_items(items: object) -> dict[object, object]:
    result: dict[object, object] = {}
    if not isinstance(items, (tuple, list)):
        return result
    for item in items:
        try:
            if isinstance(item, tuple) and len(item) >= 1 and isinstance(item[0], tuple):
                result[item[0][0]] = item[0][1]
            elif isinstance(item, tuple) and len(item) == 2:
                result[item[0]] = item[1]
        except Exception:  # noqa: BLE001, S110 - unhashable keys etc. are skipped
            pass
    return result


def o_parse_cert(cert: object) -> dict[str, object]:
    if not isinstance(cert, dict):
        cert = {}
    subject_dict = _o_dict_from_items(cert.get("subject"))
    issuer_dict = _o_dict_from_items(cert.get("issuer"))
    subject = subject_dict.get("commonName") or o_rdn_to_str(subject_dict) or None
    issuer = issuer_dict.get("commonName") or o_rdn_to_str(issuer_dict) or None
    san_list = []
    san_items = cert.get("subjectAltName")
    if isinstance(san_items, (tuple, list)):
        for ext in san_items:
            if isinstance(ext, tuple) and len(ext) == 2 and ext[0] == "DNS":
                san_list.append(ext[1])
    not_before = cert.get("notBefore")
    not_after = cert.get("notAfter")
    signature_algorithm = cert.get("signatureAlgorithm")
    if signature_algorithm and isinstance(signature_algorithm, tuple):
        signature_algorithm = signature_algorithm[0] if signature_algorithm else None
    key_size = o_estimate_key_size(cert.get("publicKeyInfo"))
    return {
        "subject": subject,
        "subject_dict": subject_dict,
        "issuer": issuer,
        "issuer_dict": issuer_dict,
        "sans": sorted(set(san_list)),
        "not_before": not_before,
        "not_after": not_after,
        "signature_algorithm": signature_algorithm,
        "key_size": key_size,
    }


# ---------------------------------------------------------------------------
# _rdn_to_str
# ---------------------------------------------------------------------------
rdn_cases = [
    {},
    {"commonName": "example.com"},
    {"countryName": "US", "organizationName": "Example"},
    {"commonName": "", "organizationName": "Example"},
    {"a": 1, "b": "x", "c": None},
]
rdn_dup = {"commonName": "x"}
rdn_dup["commonName"] = "y"
rdn_cases.append(rdn_dup)
for rdn in rdn_cases:
    cases += 1
    _report("rdn", _call(_rdn_to_str, rdn), _call(o_rdn_to_str, rdn))

# ---------------------------------------------------------------------------
# _estimate_key_size
# ---------------------------------------------------------------------------
key_cases = [
    {},
    {"bits": 2048},
    {"size": 256},
    {"bits": 0, "size": 256},
    {"bits": "4096"},
    {"size": "abc"},
    {"bits": [1, 2]},
    {"bits": 2048, "size": 256},
    {"bits": 0},
    {"size": 0},
    {"bits": True},
    None,
    "notdict",
    42,
    ["bits"],
]
for info in key_cases:
    cases += 1
    _report("keysize", _call(_estimate_key_size, info), _call(o_estimate_key_size, info))

# ---------------------------------------------------------------------------
# _parse_cert curated
# ---------------------------------------------------------------------------
cert_cases: list[object] = [
    {},
    None,
    [],
    "x",
    42,
    {"subject": (("commonName", "example.com"),)},
    {"subject": [("commonName", "example.com")]},
    {"subject": [(("commonName", "example.com"), "extra")]},
    {"subject": [(("commonName", ""),), (("organizationName", "Example"),)]},
    {"subject": [("commonName", "first"), ("commonName", "second")]},
    {"subject": [("not-a-tuple",), 42, None, "str"]},
    {"subject": [(["unhashable"], "value"), (("commonName", "ok"),)]},
    {"issuer": ((("commonName", "CA"),),)},
    {"issuer": [("commonName", "CA")]},
    {"issuer": "notalist"},
    {
        "subject": (("commonName", "example.com"),),
        "issuer": (("commonName", "Example CA"),),
        "subjectAltName": [("DNS", "a.com"), ("DNS", "b.com"), ("DNS", "a.com")],
    },
    {
        "subjectAltName": [("IP Address", "1.2.3.4"), ("DNS", "only.dns"), ("DNS",)],
        "subject": (("commonName", "x"),),
    },
    {"subjectAltName": [("DNS", ["unhashable"])], "subject": (("commonName", "x"),)},
    {"subjectAltName": "notalist", "subject": (("commonName", "x"),)},
    {
        "subject": (("commonName", "example.com"),),
        "notBefore": "Jan  1 00:00:00 2020 GMT",
        "notAfter": "Jan  1 00:00:00 2030 GMT",
    },
    {"notBefore": 123, "notAfter": {"nested": "dict"}},
    {"signatureAlgorithm": "sha256WithRSAEncryption"},
    {"signatureAlgorithm": ("sha1WithRSAEncryption",)},
    {"signatureAlgorithm": ()},
    {"signatureAlgorithm": 42},
    {"signatureAlgorithm": None},
    {"publicKeyInfo": {"bits": 2048}},
    {"publicKeyInfo": {"size": 256}},
    {"publicKeyInfo": {"bits": 0, "size": 256}},
    {"publicKeyInfo": {"bits": "8192"}},
    {"publicKeyInfo": {"size": "notanint"}},
    {"publicKeyInfo": {"bits": [1]}},
    {"publicKeyInfo": {"size": None}},
    {"publicKeyInfo": "notdict"},
    {
        "subject": (("commonName", "Full"),),
        "issuer": (("commonName", "Root CA"),),
        "subjectAltName": [("DNS", "a.example.com"), ("DNS", "b.example.com")],
        "notBefore": "Jan  1 00:00:00 2020 GMT",
        "notAfter": "Jan  1 00:00:00 2030 GMT",
        "signatureAlgorithm": ("sha256WithRSAEncryption",),
        "publicKeyInfo": {"bits": 2048},
    },
]
for cert in cert_cases:
    cases += 1
    _report("parse_cert", _call(_parse_cert, cert), _call(o_parse_cert, cert))

# ---------------------------------------------------------------------------
# _parse_cert randomized hostile fuzz
# ---------------------------------------------------------------------------
rng = random.Random(20261205 + 1)
common_names = ["Example", "", None, 42, "commonName", "a.com", [1, 2]]
keys = ["commonName", "organizationName", "countryName", "", None, ["k"]]
sans = ["DNS", "IP Address", "emailAddress", None, "dns"]
for _ in range(6000):
    cases += 1
    doc: dict[str, object] = {}
    if rng.random() < 0.85:
        subject_items: list[object] = []
        for _ in range(rng.randint(0, 5)):
            choice = rng.random()
            if choice < 0.4:
                subject_items.append(((rng.choice(keys), rng.choice(common_names)),))
            elif choice < 0.75:
                subject_items.append((rng.choice(keys), rng.choice(common_names)))
            elif choice < 0.9:
                subject_items.append(rng.choice([None, 42, "text", (("a", "b"),), ("a", "b", "c")]))
            else:
                subject_items.append(([rng.choice(["x"])], "v"))
        doc["subject"] = rng.choice([subject_items, tuple(subject_items), None, [], "bad"])
    if rng.random() < 0.85:
        issuer_items: list[object] = []
        for _ in range(rng.randint(0, 5)):
            choice = rng.random()
            if choice < 0.5:
                issuer_items.append((("commonName", rng.choice(common_names)),))
            elif choice < 0.8:
                issuer_items.append((rng.choice(keys), rng.choice(common_names)))
            else:
                issuer_items.append(rng.choice([None, [1], (("x",),)]))
        doc["issuer"] = rng.choice([issuer_items, tuple(issuer_items), None])
    if rng.random() < 0.6:
        san_items: list[object] = []
        for _ in range(rng.randint(0, 5)):
            san_items.append(
                rng.choice([
                    ("DNS", rng.choice(["a.com", "b.com", "", ["u"], None])),
                    ("IP Address", "1.2.3.4"),
                    ("DNS",),
                    ("DNS", "a.com", "extra"),
                    42,
                    None,
                ])
            )
        doc["subjectAltName"] = rng.choice([san_items, tuple(san_items), None, "x"])
    if rng.random() < 0.5:
        doc["notBefore"] = rng.choice(["Jan  1 00:00:00 2020 GMT", None, 7, {}, ["x"]])
    if rng.random() < 0.5:
        doc["notAfter"] = rng.choice(["Jan  1 00:00:00 2030 GMT", None, 7, {}, ["x"]])
    if rng.random() < 0.4:
        doc["signatureAlgorithm"] = rng.choice(
            ["sha256WithRSAEncryption", ("sha1",), (), 42, None, ["x"], {"a": 1}]
        )
    if rng.random() < 0.5:
        doc["publicKeyInfo"] = rng.choice(
            [
                {"bits": rng.choice([2048, 4096, 0, "8192", None, [1], "x"])},
                {"size": rng.choice([256, 0, "512", "abc", None, 2.5])},
                {},
                None,
                "x",
            ]
        )
    extra_keys = rng.choice([[], ["subject", "issuer"], ["notBefore", "notAfter"]])
    for k in extra_keys:
        if k not in doc:
            doc[k] = rng.choice([None, 1, "s", [], {}])
    _report("parse_cert_rand", _call(_parse_cert, doc), _call(o_parse_cert, doc))

print(f"cases={cases} mismatches={mismatches}")
if mismatches == 0:
    print("ALL VERIFICATIONS PASSED")
else:
    raise SystemExit(1)


def main() -> int:
    return 0 if mismatches == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
