"""Property tests locking the ``jwt`` pure parsers ``parse_jwt`` / ``run_jwt``.

``parse_jwt`` and ``run_jwt`` are pure, exported helpers (no network, no
signature verification) that decode an untrusted JWT: a dot-separated token
whose header/payload segments are base64url-encoded JSON objects. The existing
``test_jwt*`` tests only exercise fixed examples; there is no independent-oracle
property test for the parsers.

These tests use an independent from-scratch base64url/JSON encoder and a
spec-based oracle (never calling any ``ethscan`` helper) to assert that:

* ``parse_jwt`` round-trips a freshly encoded token back to the exact
  header/payload dicts and segment metadata for any JSON-safe input;
* ``run_jwt`` produces exactly the dict the spec oracle computes from the
  high-level header/payload spec (algorithm classification, standard/other claim
  split, exp/nbf/iat status, long-lived detection, and finding list/order);
* malformed structures (1 part, 4+ parts, empty) are reported, never raised;
* hostile random tokens and every truncation of a valid token never raise and
  always return the documented key set.
"""

from __future__ import annotations

import base64
import json
import math
import random
from typing import cast

import pytest

from ethscan.jwt import parse_jwt, run_jwt

_PROPERTY_SEED = 20261201

# Independent copies of the module contract (deliberately not imported from
# ethscan.jwt so a change to the constants is caught here).
_KNOWN_ALGORITHMS = {
    "none": "none",
    "HS256": "symmetric",
    "HS384": "symmetric",
    "HS512": "symmetric",
    "RS256": "asymmetric",
    "RS384": "asymmetric",
    "RS512": "asymmetric",
    "ES256": "asymmetric",
    "ES384": "asymmetric",
    "ES512": "asymmetric",
    "PS256": "asymmetric",
    "PS384": "asymmetric",
    "PS512": "asymmetric",
    "EdDSA": "asymmetric",
}
_STANDARD_CLAIMS = ("iss", "sub", "aud", "exp", "iat", "nbf", "jti")
_LONG_LIVED_THRESHOLD_SECONDS = 365 * 24 * 3600

_RUN_JWT_KEYS = {
    "valid_structure",
    "segment_count",
    "has_signature",
    "token_length",
    "algorithm",
    "algorithm_type",
    "token_type",
    "header",
    "claims",
    "standard_claims",
    "other_claims",
    "exp_status",
    "nbf_status",
    "iat_status",
    "findings",
    "finding_count",
    "notes",
}

_PARSE_JWT_KEYS = {
    "valid_structure",
    "parts",
    "header",
    "payload",
    "has_signature",
}


def _b64url(data: bytes) -> str:
    """Independent base64url encoder (no ethscan helper)."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _encode_segment(obj: object) -> str:
    return _b64url(json.dumps(obj).encode("utf-8"))


def _make_token(header: object, payload: object, signature: str | None) -> str:
    """Build a token string; ``signature is None`` -> 2 parts, else 3 parts."""
    token = _encode_segment(header) + "." + _encode_segment(payload)
    if signature is not None:
        token += "." + signature
    return token


def _deep_equal(a: object, b: object) -> bool:
    """NaN-aware deep equality (NaN != NaN under ``==``)."""
    if isinstance(a, float) and isinstance(b, float):
        if math.isnan(a) and math.isnan(b):
            return True
        return a == b
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            return False
        return all(_deep_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(
            _deep_equal(x, y) for x, y in zip(a, b, strict=False)
        )
    return a == b


def _oracle_is_numeric(value: object) -> bool:
    """Independent NumericDate predicate (bool is not a number)."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _oracle_parse(header: object, payload: object, signature: str | None) -> dict[str, object]:
    parts = 2 if signature is None else 3
    return {
        "valid_structure": True,
        "parts": parts,
        "header": header,
        "payload": payload,
        "has_signature": bool(signature) if signature is not None else False,
    }


def _oracle_run(
    header: dict[str, object],
    payload: dict[str, object],
    signature: str | None,
    now: float,
) -> dict[str, object]:
    """Spec-based oracle for ``run_jwt`` (never re-parses the encoded token)."""
    has_signature = bool(signature) if signature is not None else False
    segment_count = 2 if signature is None else 3
    token_len = len(_make_token(header, payload, signature).strip())

    findings: list[str] = []
    algorithm: object = None
    algorithm_type: object = None
    token_type: object = None
    exp_status: object = None
    nbf_status: object = None
    iat_status: object = None
    standard_claims: dict[str, object] = {}
    other_claims: dict[str, object] = {}

    if not has_signature:
        findings.append("Token has no signature segment (unsigned token)")

    alg = header.get("alg")
    algorithm = alg
    token_type = header.get("typ")
    if alg == "none":
        algorithm_type = "none"
        findings.append("Unsigned token (alg=none): signature verification is impossible")
    elif isinstance(alg, str) and alg in _KNOWN_ALGORITHMS:
        algorithm_type = _KNOWN_ALGORITHMS[alg]
    elif alg is None:
        findings.append("Header has no alg claim")
    else:
        algorithm_type = "unknown"
        findings.append(f"Unknown algorithm: {alg}")

    for key in _STANDARD_CLAIMS:
        if key in payload:
            standard_claims[key] = payload[key]
    for key, value in payload.items():
        if key not in _STANDARD_CLAIMS:
            other_claims[key] = value

    exp = payload.get("exp")
    if _oracle_is_numeric(exp):
        exp_status = "expired" if exp < now else "valid"  # type: ignore[operator]
        if exp < now:  # type: ignore[operator]
            findings.append("Token is expired")
    elif "exp" in payload:
        findings.append("Expiration (exp) claim is not a number")
    else:
        findings.append("Token has no expiration (exp) claim")

    nbf = payload.get("nbf")
    if _oracle_is_numeric(nbf):
        nbf_status = "not-yet-valid" if nbf > now else "valid"  # type: ignore[operator]
        if nbf > now:  # type: ignore[operator]
            findings.append("Token is not yet valid (nbf is in the future)")
    elif "nbf" in payload:
        findings.append("Not-before (nbf) claim is not a number")

    iat = payload.get("iat")
    if _oracle_is_numeric(iat):
        iat_status = "not-yet-valid" if iat > now else "valid"  # type: ignore[operator]
        if iat > now:  # type: ignore[operator]
            findings.append("Issued-at (iat) is in the future")
        if _oracle_is_numeric(exp) and exp - iat > _LONG_LIVED_THRESHOLD_SECONDS:  # type: ignore[operator]
            findings.append("Long-lived token (lifetime exceeds 1 year)")
    elif "iat" in payload:
        findings.append("Issued-at (iat) claim is not a number")

    return {
        "valid_structure": True,
        "segment_count": segment_count,
        "has_signature": has_signature,
        "token_length": token_len,
        "algorithm": algorithm,
        "algorithm_type": algorithm_type,
        "token_type": token_type,
        "header": header,
        "claims": payload,
        "standard_claims": standard_claims,
        "other_claims": other_claims,
        "exp_status": exp_status,
        "nbf_status": nbf_status,
        "iat_status": iat_status,
        "findings": findings,
        "finding_count": len(findings),
        "notes": [],
    }


def _random_scalar(rng: random.Random) -> object:
    choice = rng.randrange(7)
    if choice == 0:
        return None
    if choice == 1:
        return rng.choice([True, False])
    if choice == 2:
        return rng.randint(-(10**6), 10**6)
    if choice == 3:
        return round(rng.uniform(-1e6, 1e6), 6)
    if choice == 4:
        return "".join(rng.choice("abcXYZ 019_-|") for _ in range(rng.randrange(8)))
    if choice == 5:
        return [rng.randint(-9, 9) for _ in range(rng.randrange(4))]
    return {f"k{i}": rng.randint(-9, 9) for i in range(rng.randrange(3))}


def _random_object(rng: random.Random) -> dict[str, object]:
    return {f"field{i}": _random_scalar(rng) for i in range(rng.randrange(6))}


def _random_time_value(rng: random.Random, now: float) -> tuple[str, object]:
    """Return (key, value) for a time claim spanning numeric/non-numeric/absent."""
    kind = rng.randrange(6)
    if kind == 0:
        return "absent", None
    if kind == 1:
        return "int", int(now) + rng.randint(-10_000, 10_000)
    if kind == 2:
        return "float", now + rng.uniform(-10_000, 10_000)
    if kind == 3:
        return "bool", rng.choice([True, False])
    if kind == 4:
        return "str", str(int(now) + rng.randint(-100, 100))
    return "nonfinite", rng.choice([float("inf"), float("-inf"), float("nan")])


def _random_payload(rng: random.Random, now: float) -> dict[str, object]:
    payload: dict[str, object] = _random_object(rng)
    for key in ("exp", "nbf", "iat"):
        slot, value = _random_time_value(rng, now)
        if slot != "absent":
            payload[key] = value
    return payload


def _random_header(rng: random.Random) -> dict[str, object]:
    header: dict[str, object] = _random_object(rng)
    alg_kind = rng.randrange(5)
    if alg_kind == 0:
        pass
    elif alg_kind == 1:
        header["alg"] = "none"
    elif alg_kind == 2:
        header["alg"] = rng.choice(sorted(_KNOWN_ALGORITHMS))
    elif alg_kind == 3:
        header["alg"] = rng.choice(["XYZ999", "", "hs256", 123, None, ["HS256"]])
    else:
        header["alg"] = rng.choice(["HS256", "RS256", "ES512", "EdDSA"])
    if rng.random() < 0.5:
        header["typ"] = rng.choice(["JWT", "at+jwt", "", 42])
    if rng.random() < 0.3:
        header["kid"] = f"key-{rng.randrange(1000)}"
    return header


def test_parse_jwt_round_trip_random() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(2000):
        header = _random_object(rng)
        payload = _random_object(rng)
        signature = rng.choice([None, "", "sig", _b64url(b"fake-signature")])
        token = _make_token(header, payload, signature)
        assert parse_jwt(token) == _oracle_parse(header, payload, signature)


def test_parse_jwt_round_trip_with_time_claims() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    now = 1_700_000_000.0
    for _ in range(2000):
        header = _random_header(rng)
        payload = _random_payload(rng, now)
        signature = rng.choice([None, "", "sig"])
        token = _make_token(header, payload, signature)
        assert _deep_equal(parse_jwt(token), _oracle_parse(header, payload, signature))


@pytest.mark.parametrize("token", ["", "   ", "only-one", "a.b.c.d", "a.b.c.d.e"])
def test_parse_jwt_invalid_structure(token: str) -> None:
    parsed = parse_jwt(token)
    stripped = token.strip()
    parts = len(stripped.split("."))
    assert parsed == {
        "valid_structure": False,
        "parts": parts,
        "header": None,
        "payload": None,
        "has_signature": False,
    }


def test_parse_jwt_empty_signature_is_unsigned() -> None:
    token = _make_token({"alg": "none"}, {"sub": "u"}, "")
    parsed = parse_jwt(token)
    assert parsed["valid_structure"] is True
    assert parsed["parts"] == 3
    assert parsed["has_signature"] is False


def test_parse_jwt_strips_surrounding_whitespace() -> None:
    token = "  " + _make_token({"alg": "HS256"}, {"sub": "u"}, "sig") + "  "
    parsed = parse_jwt(token)
    assert parsed["valid_structure"] is True
    assert parsed["header"] == {"alg": "HS256"}
    assert parsed["payload"] == {"sub": "u"}


def test_run_jwt_matches_oracle_random() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    now = 1_700_000_000.0
    for _ in range(2000):
        header = _random_header(rng)
        payload = _random_payload(rng, now)
        signature = rng.choice([None, "", "sig", _b64url(b"fake-signature")])
        token = _make_token(header, payload, signature)
        expected = _oracle_run(header, payload, signature, now)
        actual = run_jwt(token, now=now)
        assert set(actual) == _RUN_JWT_KEYS
        assert _deep_equal(actual, expected)


def test_run_jwt_invalid_structure_matches_oracle() -> None:
    now = 1_700_000_000.0
    for token in ["", "only-one", "a.b.c.d", "a.b.c.d.e"]:
        data = run_jwt(token, now=now)
        assert set(data) == _RUN_JWT_KEYS | {"error"}
        assert data["valid_structure"] is False
        assert data["segment_count"] == len(token.strip().split("."))
        assert data["finding_count"] == 1
        assert data["error"] == "Invalid JWT structure"
        assert data["findings"] == [
            "Invalid JWT structure: expected 2 or 3 dot-separated base64url segments"
        ]


def test_run_jwt_undecodable_segments_never_raise() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    now = 1_700_000_000.0
    alphabet = "ABCDEFghij0189_-=!@#"
    for _ in range(4000):
        seg0 = "".join(rng.choice(alphabet) for _ in range(rng.randrange(20)))
        seg1 = "".join(rng.choice(alphabet) for _ in range(rng.randrange(20)))
        seg2 = "".join(rng.choice(alphabet) for _ in range(rng.randrange(20)))
        token = f"{seg0}.{seg1}.{seg2}"
        data = run_jwt(token, now=now)
        assert set(data) == _RUN_JWT_KEYS
        assert data["valid_structure"] is True


def test_run_jwt_hostile_raw_token_fuzz_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 4)
    now = 1_700_000_000.0
    alphabet = "ABab01_-=.!@# \t\n"
    for _ in range(4000):
        token = "".join(rng.choice(alphabet) for _ in range(rng.randrange(48)))
        data = run_jwt(token, now=now)
        assert _RUN_JWT_KEYS <= set(data) <= _RUN_JWT_KEYS | {"error"}
        parsed = parse_jwt(token)
        assert set(parsed) == _PARSE_JWT_KEYS


def test_parse_jwt_truncation_sweep_never_raises() -> None:
    token = _make_token(
        {"alg": "HS256", "typ": "JWT", "kid": "k1"},
        {"sub": "user", "exp": 1_700_000_500, "role": "admin"},
        "signature",
    )
    for end in range(len(token) + 1):
        parsed = parse_jwt(token[:end])
        assert set(parsed) == _PARSE_JWT_KEYS


def test_run_jwt_truncation_sweep_never_raises() -> None:
    now = 1_700_000_000.0
    token = _make_token(
        {"alg": "HS256", "typ": "JWT"},
        {"sub": "user", "exp": now + 60, "iat": now - 60},
        "signature",
    )
    for end in range(len(token) + 1):
        data = run_jwt(token[:end], now=now)
        assert _RUN_JWT_KEYS <= set(data) <= _RUN_JWT_KEYS | {"error"}


def test_run_jwt_long_lived_boundary() -> None:
    now = 1_700_000_000.0
    header: dict[str, object] = {"alg": "HS256"}
    at_threshold: dict[str, object] = {
        "iat": now,
        "exp": now + _LONG_LIVED_THRESHOLD_SECONDS,
    }
    over_threshold: dict[str, object] = {
        "iat": now,
        "exp": now + _LONG_LIVED_THRESHOLD_SECONDS + 1,
    }
    assert _deep_equal(
        run_jwt(_make_token(header, at_threshold, "s"), now=now),
        _oracle_run(header, at_threshold, "s", now),
    )
    assert _deep_equal(
        run_jwt(_make_token(header, over_threshold, "s"), now=now),
        _oracle_run(header, over_threshold, "s", now),
    )
    findings = cast(
        list[str], run_jwt(_make_token(header, over_threshold, "s"), now=now)["findings"]
    )
    assert any("long-lived" in f.lower() for f in findings)