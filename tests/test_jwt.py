"""Tests for the ethscan jwt module."""

import base64
import json
import sys
import time
from typing import Any, cast

import pytest

from ethscan.jwt import (
    KNOWN_ALGORITHMS,
    LONG_LIVED_THRESHOLD_SECONDS,
    MAX_SEGMENT_DEPTH,
    STANDARD_CLAIMS,
    _decode_json_segment,
    _format_value,
    format_jwt_report_csv,
    format_jwt_report_json,
    format_jwt_report_markdown,
    parse_jwt,
    run_jwt,
)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _make_token(header: dict[str, Any], payload: dict[str, Any], with_sig: bool = True) -> str:
    token = (
        _b64url(json.dumps(header).encode())
        + "."
        + _b64url(json.dumps(payload).encode())
    )
    if with_sig:
        token += "." + _b64url(b"fake-signature-bytes")
    return token


NOW = 1_700_000_000.0  # 2023-11-14T22:13:20Z


def test_known_algorithms() -> None:
    assert KNOWN_ALGORITHMS["HS256"] == "symmetric"
    assert KNOWN_ALGORITHMS["RS256"] == "asymmetric"
    assert KNOWN_ALGORITHMS["none"] == "none"
    assert KNOWN_ALGORITHMS["EdDSA"] == "asymmetric"


def test_standard_claims_constant() -> None:
    assert "exp" in STANDARD_CLAIMS
    assert "sub" in STANDARD_CLAIMS


def test_b64url_decode_roundtrip() -> None:
    from ethscan.jwt import _b64url_decode

    raw = b'{"alg":"HS256"}'
    encoded = _b64url(raw)
    assert _b64url_decode(encoded) == raw


def test_b64url_decode_empty() -> None:
    from ethscan.jwt import _b64url_decode

    assert _b64url_decode("") is None


def test_b64url_decode_invalid() -> None:
    from ethscan.jwt import _b64url_decode

    assert _b64url_decode("!!!not-base64!!!") is None


def test_parse_jwt_three_part() -> None:
    token = _make_token({"alg": "HS256", "typ": "JWT"}, {"sub": "user1"})
    parsed = parse_jwt(token)
    assert parsed["valid_structure"] is True
    assert parsed["parts"] == 3
    assert parsed["header"] == {"alg": "HS256", "typ": "JWT"}
    assert parsed["payload"] == {"sub": "user1"}
    assert parsed["has_signature"] is True


def test_parse_jwt_two_part_unsigned() -> None:
    token = _make_token({"alg": "none"}, {"sub": "user1"}, with_sig=False)
    parsed = parse_jwt(token)
    assert parsed["valid_structure"] is True
    assert parsed["parts"] == 2
    assert parsed["has_signature"] is False


def test_parse_jwt_invalid_segment_count() -> None:
    parsed = parse_jwt("only-one-segment")
    assert parsed["valid_structure"] is False
    assert parsed["parts"] == 1


def test_parse_jwt_too_many_segments() -> None:
    parsed = parse_jwt("a.b.c.d")
    assert parsed["valid_structure"] is False
    assert parsed["parts"] == 4


def test_parse_jwt_empty() -> None:
    parsed = parse_jwt("")
    assert parsed["valid_structure"] is False


def test_parse_jwt_garbage_segments() -> None:
    parsed = parse_jwt("!!!.@@@.###")
    assert parsed["valid_structure"] is True
    assert parsed["header"] is None
    assert parsed["payload"] is None


def test_parse_jwt_non_object_segment() -> None:
    token = _b64url(b"[1,2,3]") + "." + _b64url(b"{}") + "." + _b64url(b"")
    parsed = parse_jwt(token)
    assert parsed["valid_structure"] is True
    assert parsed["header"] is None


def test_parse_jwt_segment_that_nests_too_deeply() -> None:
    """A segment whose JSON nests too deeply is unreadable, not a crash.

    The JSON parser raises a ``RecursionError`` for such a segment, which is
    neither a ``UnicodeDecodeError`` nor a ``json.JSONDecodeError``: the
    segment is reported as a segment that cannot be read.
    """
    token = _b64url(b"{}") + "." + _b64url(b"[" * 20000 + b"]" * 20000) + "." + _b64url(b"")
    parsed = parse_jwt(token)
    assert parsed["valid_structure"] is True
    assert parsed["payload"] is None


@pytest.mark.skipif(sys.version_info < (3, 11), reason="no int-to-str digit limit before 3.11")
def test_parse_jwt_segment_with_huge_int_claim() -> None:
    token = (
        _b64url(b"{}")
        + "."
        + _b64url(b'{"exp":' + b"9" * 5000 + b"}")
        + "."
        + _b64url(b"")
    )
    parsed = parse_jwt(token)
    assert parsed["valid_structure"] is True
    assert parsed["payload"] is None


def _nested_payload_token(lists: int) -> str:
    payload = b'{"x":' + b"[" * lists + b"]" * lists + b"}"
    return _b64url(b'{"alg":"HS256"}') + "." + _b64url(payload) + "." + _b64url(b"sig")


def test_parse_jwt_segment_nesting_past_max_depth_is_unreadable() -> None:
    """A payload nesting ~2000 deep parses but cannot be rendered.

    The C JSON scanner accepts it, then the recursive formatters raise
    ``RecursionError`` (CLI exit 1). Over-deep segments are unreadable,
    like invalid JSON, so every formatter renders the token normally.
    """
    token = _nested_payload_token(2000)
    parsed = parse_jwt(token)
    assert parsed["valid_structure"] is True
    assert parsed["payload"] is None
    data = run_jwt(token, now=NOW)
    assert data["claims"] is None
    findings = cast(list[str], data["findings"])
    assert any("Could not decode payload segment" in f for f in findings)
    report = json.loads(format_jwt_report_json(data))
    assert report["claims"] is None
    assert "JWT Inspection Report" in format_jwt_report_markdown(data)
    assert "field,value" in format_jwt_report_csv(data)


def test_parse_jwt_segment_nesting_at_max_depth_still_decodes() -> None:
    """Nesting within ``MAX_SEGMENT_DEPTH`` (top object is depth 1) decodes."""
    accepted = _nested_payload_token(MAX_SEGMENT_DEPTH - 1)
    assert parse_jwt(accepted)["payload"] is not None
    json.loads(format_jwt_report_json(run_jwt(accepted, now=NOW)))
    rejected = _nested_payload_token(MAX_SEGMENT_DEPTH)
    assert parse_jwt(rejected)["payload"] is None


def test_parse_jwt_segment_brackets_inside_string_do_not_count_as_nesting() -> None:
    payload = b'{"x":"' + b"[" * 2000 + b'"}'
    token = _b64url(b'{"alg":"HS256"}') + "." + _b64url(payload) + "." + _b64url(b"sig")
    parsed = parse_jwt(token)
    assert parsed["payload"] == {"x": "[" * 2000}


def test_parse_jwt_deeply_nested_header_is_unreadable() -> None:
    header = b'{"alg":"HS256","x":' + b"[" * 2000 + b"]" * 2000 + b"}"
    token = _b64url(header) + "." + _b64url(b'{"sub":"user1"}') + "." + _b64url(b"sig")
    parsed = parse_jwt(token)
    assert parsed["valid_structure"] is True
    assert parsed["header"] is None
    assert parsed["payload"] == {"sub": "user1"}


def test_run_jwt_hs256_full_claims() -> None:
    token = _make_token(
        {"alg": "HS256", "typ": "JWT"},
        {
            "iss": "example.com",
            "sub": "user1",
            "aud": "api.example.com",
            "exp": NOW + 3600,
            "iat": NOW - 60,
            "jti": "abc-123",
        },
    )
    data = run_jwt(token, now=NOW)
    assert data["valid_structure"] is True
    assert data["algorithm"] == "HS256"
    assert data["algorithm_type"] == "symmetric"
    assert data["token_type"] == "JWT"
    assert data["has_signature"] is True
    standard_claims = cast(dict[str, object], data["standard_claims"])
    assert standard_claims["iss"] == "example.com"
    assert standard_claims["sub"] == "user1"
    assert data["exp_status"] == "valid"
    assert data["iat_status"] == "valid"
    assert data["finding_count"] == 0
    assert data["findings"] == []


def test_run_jwt_none_algorithm() -> None:
    token = _make_token({"alg": "none", "typ": "JWT"}, {"sub": "user1"}, with_sig=False)
    data = run_jwt(token, now=NOW)
    assert data["algorithm"] == "none"
    assert data["algorithm_type"] == "none"
    assert data["has_signature"] is False
    findings = cast(list[str], data["findings"])
    assert any("alg=none" in f for f in findings)
    assert any("no signature segment" in f for f in findings)


def test_run_jwt_expired() -> None:
    token = _make_token(
        {"alg": "HS256"},
        {"exp": NOW - 10, "iat": NOW - 7200},
    )
    data = run_jwt(token, now=NOW)
    assert data["exp_status"] == "expired"
    findings = cast(list[str], data["findings"])
    assert any("expired" in f.lower() for f in findings)


def test_run_jwt_missing_exp() -> None:
    token = _make_token({"alg": "HS256"}, {"sub": "user1"})
    data = run_jwt(token, now=NOW)
    findings = cast(list[str], data["findings"])
    assert any("expiration" in f.lower() for f in findings)


def test_run_jwt_not_yet_valid() -> None:
    token = _make_token(
        {"alg": "RS256"},
        {"nbf": NOW + 3600, "exp": NOW + 7200},
    )
    data = run_jwt(token, now=NOW)
    assert data["nbf_status"] == "not-yet-valid"
    findings = cast(list[str], data["findings"])
    assert any("not yet valid" in f.lower() for f in findings)


def test_run_jwt_iat_in_future() -> None:
    token = _make_token(
        {"alg": "HS256"},
        {"iat": NOW + 3600, "exp": NOW + 7200},
    )
    data = run_jwt(token, now=NOW)
    assert data["iat_status"] == "not-yet-valid"
    findings = cast(list[str], data["findings"])
    assert any("issued-at" in f.lower() for f in findings)


def test_run_jwt_long_lived() -> None:
    token = _make_token(
        {"alg": "HS256"},
        {"iat": NOW, "exp": NOW + LONG_LIVED_THRESHOLD_SECONDS + 60},
    )
    data = run_jwt(token, now=NOW)
    findings = cast(list[str], data["findings"])
    assert any("long-lived" in f.lower() for f in findings)


def test_run_jwt_unknown_algorithm() -> None:
    token = _make_token({"alg": "XYZ999"}, {"sub": "user1"})
    data = run_jwt(token, now=NOW)
    assert data["algorithm_type"] == "unknown"
    findings = cast(list[str], data["findings"])
    assert any("unknown algorithm" in f.lower() for f in findings)


def test_run_jwt_missing_alg() -> None:
    token = _make_token({"typ": "JWT"}, {"sub": "user1"})
    data = run_jwt(token, now=NOW)
    assert data["algorithm"] is None
    findings = cast(list[str], data["findings"])
    assert any("no alg claim" in f.lower() for f in findings)


def test_run_jwt_invalid_structure() -> None:
    data = run_jwt("not-a-jwt", now=NOW)
    assert data["valid_structure"] is False
    assert data["segment_count"] == 1
    assert data["finding_count"] == 1
    assert "error" in data


def test_run_jwt_undecodable_segments() -> None:
    data = run_jwt("!!!.@@@.###", now=NOW)
    assert data["valid_structure"] is True
    assert data["header"] is None
    assert data["claims"] is None
    findings = cast(list[str], data["findings"])
    assert any("header" in f.lower() for f in findings)
    assert any("payload" in f.lower() for f in findings)


def test_run_jwt_other_claims() -> None:
    token = _make_token(
        {"alg": "HS256"},
        {"sub": "user1", "exp": NOW + 60, "custom_role": "admin", "scope": ["read", "write"]},
    )
    data = run_jwt(token, now=NOW)
    other_claims = cast(dict[str, object], data["other_claims"])
    standard_claims = cast(dict[str, object], data["standard_claims"])
    assert other_claims["custom_role"] == "admin"
    assert other_claims["scope"] == ["read", "write"]
    assert "custom_role" not in standard_claims


def test_run_jwt_kid_header() -> None:
    token = _make_token(
        {"alg": "RS256", "kid": "key-2023", "typ": "JWT"},
        {"sub": "user1", "exp": NOW + 60},
    )
    data = run_jwt(token, now=NOW)
    header = cast(dict[str, object], data["header"])
    assert header["kid"] == "key-2023"
    assert data["algorithm_type"] == "asymmetric"


def test_format_jwt_report_json() -> None:
    token = _make_token(
        {"alg": "HS256", "typ": "JWT"},
        {"iss": "example.com", "sub": "user1", "exp": NOW + 3600},
    )
    data = run_jwt(token, now=NOW)
    output = format_jwt_report_json(data)
    parsed = json.loads(output)
    assert parsed["valid_structure"] is True
    assert parsed["algorithm"] == "HS256"
    assert parsed["claims"]["sub"] == "user1"
    assert "example.com" in output


def test_format_jwt_report_markdown() -> None:
    token = _make_token(
        {"alg": "HS256", "typ": "JWT", "kid": "key-1"},
        {
            "iss": "example.com",
            "sub": "user1",
            "aud": "api",
            "exp": NOW + 3600,
            "iat": NOW - 60,
            "jti": "abc",
            "role": "admin",
        },
    )
    data = run_jwt(token, now=NOW)
    output = format_jwt_report_markdown(data)
    assert "# ethscan JWT Inspection Report" in output
    assert "## Header" in output
    assert "**Algorithm:** HS256" in output
    assert "**Algorithm Type:** symmetric" in output
    assert "**Key ID:** key-1" in output
    assert "## Claims" in output
    assert "**Issuer (iss):** example.com" in output
    assert "**Subject (sub):** user1" in output
    assert "**Audience (aud):** api" in output
    assert "**JWT ID (jti):** abc" in output
    assert "(valid)" in output
    assert "## Other Claims" in output
    assert "role" in output
    assert "admin" in output
    assert "## Findings" in output
    assert "No issues detected" in output


def test_format_jwt_report_markdown_invalid() -> None:
    data = run_jwt("garbage", now=NOW)
    output = format_jwt_report_markdown(data)
    assert "# ethscan JWT Inspection Report" in output
    assert "**Valid Structure:** No" in output
    assert "Invalid JWT structure" in output


def test_format_jwt_report_markdown_findings_listed() -> None:
    token = _make_token({"alg": "none"}, {"sub": "user1"}, with_sig=False)
    data = run_jwt(token, now=NOW)
    output = format_jwt_report_markdown(data)
    assert "alg=none" in output
    assert "unsigned token" in output.lower()


def test_format_jwt_report_markdown_pipe_escape() -> None:
    token = _make_token(
        {"alg": "HS256"},
        {"sub": "user1", "exp": NOW + 60, "note": "a|b|c"},
    )
    data = run_jwt(token, now=NOW)
    output = format_jwt_report_markdown(data)
    assert "a\\|b\\|c" in output


def test_format_jwt_report_json_invalid_structure() -> None:
    data = run_jwt("x.y.z.w", now=NOW)
    output = format_jwt_report_json(data)
    parsed = json.loads(output)
    assert parsed["valid_structure"] is False


def test_run_jwt_default_now() -> None:
    token = _make_token(
        {"alg": "HS256"},
        {"exp": int(time.time()) + 3600},
    )
    data = run_jwt(token)
    assert data["exp_status"] == "valid"


# ---------------------------------------------------------------------------
# CSV formatter
# ---------------------------------------------------------------------------


def test_format_jwt_report_csv_basic() -> None:
    data = {
        "valid_structure": True,
        "segment_count": 3,
        "has_signature": True,
        "token_length": 100,
        "algorithm": "HS256",
        "algorithm_type": "HMAC",
        "token_type": "JWT",
        "standard_claims": {"iss": "example.com", "sub": "user123"},
        "other_claim": {"role": "admin"},
        "findings": ["Algorithm 'none' detected"],
    }
    output = format_jwt_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "valid_structure,true" in lines
    assert "algorithm,HS256" in lines
    assert "iss,example.com" in lines
    assert "sub,user123" in lines
    assert "finding" in lines
    assert "Algorithm 'none' detected" in lines


def test_format_jwt_report_csv_empty() -> None:
    data = {"valid_structure": False, "segment_count": 1, "token_length": 5}
    output = format_jwt_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "valid_structure,false" in lines
    assert "segment_count,1" in lines


def test_format_jwt_report_csv_missing_fields() -> None:
    data: dict[str, object] = {}
    output = format_jwt_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "valid_structure,false" in lines


def test_format_jwt_report_csv_escaping() -> None:
    data = {
        "valid_structure": True,
        "standard_claims": {"iss": "Hello, World"},
        "findings": ["Issue with, comma"],
    }
    output = format_jwt_report_csv(data)
    assert '"Hello, World"' in output
    assert '"Issue with, comma"' in output


def test_format_value_list_dict() -> None:
    assert _format_value({"a": 1}) == '{"a": 1}'
    assert _format_value([1, 2]) == '[1, 2]'
    assert _format_value(5) == "5"


def test_markdown_header_others_and_nbf() -> None:
    token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCIsImtpZCI6IjEiLCJ4LWZvbyI6MX0.eyJzdWIiOiIxMjMiLCJuYmYiOjEwMC4wLCJleHAiOjIwMC4wfQ.sig"
    data = run_jwt(token, now=150.0)
    md = format_jwt_report_markdown(data)
    assert "x-foo" in md
    assert "Not Before (nbf)" in md


def test_b64url_decode_bad_segment() -> None:
    assert _decode_json_segment("@@@notbase64@@@") is None
    assert _decode_json_segment("AAAA") is None  # valid b64 but not JSON object


def test_csv_error_and_other_claims() -> None:
    data: dict[str, object] = {
        "valid_structure": False,
        "segment_count": 2,
        "has_signature": False,
        "token_length": 5,
        "algorithm": None,
        "algorithm_type": None,
        "token_type": None,
        "error": "boom",
        "standard_claims": {},
        "other_claims": {"foo": "bar"},
        "findings": [],
    }
    csv_out = format_jwt_report_csv(data)
    assert "error,boom" in csv_out
    assert "other_claim,value" in csv_out
    assert "foo,bar" in csv_out


@pytest.mark.parametrize(
    "timestamp",
    [
        10**30,
        -(10**30),
    ],
)
def test_format_jwt_report_markdown_handles_unrepresentable_timestamps(
    timestamp: float,
) -> None:
    """Crafted exp/iat/nbf values must not crash the Markdown formatter."""
    token = _make_token(
        {"alg": "HS256"},
        {"exp": timestamp, "iat": timestamp, "nbf": timestamp},
    )
    data = run_jwt(token)
    md = format_jwt_report_markdown(data)
    assert "JWT Inspection Report" in md
    assert "Expiration (exp)" in md
    assert "<out-of-range" in md


@pytest.mark.parametrize(
    "timestamp",
    [
        float("inf"),
        float("-inf"),
        float("nan"),
    ],
)
def test_run_jwt_non_finite_time_claim_is_not_a_timestamp(timestamp: float) -> None:
    """Non-finite exp/iat/nbf values must be rejected, not silently accepted.

    Python's ``json`` module emits/reads the non-standard ``Infinity`` and
    ``NaN`` tokens, but RFC 7519 NumericDate values are finite JSON numbers.
    A ``NaN`` compares False against every bound, so accepting it would report
    a malformed ``exp``/``nbf``/``iat`` as ``valid`` with no finding. These
    claims must be flagged as "not a number" and must not crash the Markdown
    formatter.
    """
    token = _make_token(
        {"alg": "HS256"},
        {"exp": timestamp, "iat": timestamp, "nbf": timestamp},
    )
    data = run_jwt(token, now=NOW)
    assert data["exp_status"] is None
    assert data["iat_status"] is None
    assert data["nbf_status"] is None
    findings = cast(list[str], data["findings"])
    assert any("expiration (exp) claim is not a number" in f.lower() for f in findings)
    assert any("issued-at (iat) claim is not a number" in f.lower() for f in findings)
    assert any("not-before (nbf) claim is not a number" in f.lower() for f in findings)
    assert not any("expired" in f.lower() for f in findings)
    assert not any("not yet valid" in f.lower() for f in findings)
    md = format_jwt_report_markdown(data)
    assert "JWT Inspection Report" in md
    assert "<out-of-range" not in md


def _strict_json_loads(text: str) -> Any:
    """Parse JSON rejecting the non-standard ``NaN``/``Infinity`` tokens.

    Python's default parser accepts those bare literals, which no strict
    JSON reader (``JSON.parse``, jq, ...) accepts, so the default parser
    cannot tell a valid JSON report from an invalid one.
    """

    def _reject(constant: str) -> Any:
        raise AssertionError(f"non-standard JSON constant: {constant}")

    return json.loads(text, parse_constant=_reject)


@pytest.mark.parametrize(
    "timestamp,expected",
    [
        (float("inf"), "Infinity"),
        (float("-inf"), "-Infinity"),
        (float("nan"), "NaN"),
    ],
)
def test_format_jwt_report_json_nonfinite_claims_are_valid_json(
    timestamp: float, expected: str
) -> None:
    """The JSON report must be strict JSON even for non-finite claims.

    Python's ``json`` accepts ``Infinity``/``NaN`` tokens (and overflows
    ``1e999`` to infinity), but emitting them verbatim makes the report
    unparsable by strict JSON readers. Non-finite floats are emitted as
    strings instead; finite claims stay numeric.
    """
    token = _make_token(
        {"alg": "HS256"},
        {
            "exp": timestamp,
            "sub": "user1",
            "ratio": 1.5,
            "custom": [timestamp, {"nested": timestamp}],
        },
    )
    report = _strict_json_loads(format_jwt_report_json(run_jwt(token, now=NOW)))
    assert report["claims"]["exp"] == expected
    assert report["standard_claims"]["exp"] == expected
    assert report["other_claims"]["custom"] == [expected, {"nested": expected}]
    assert report["claims"]["sub"] == "user1"
    assert report["claims"]["ratio"] == 1.5
    assert report["exp_status"] is None
    assert any(
        "expiration (exp) claim is not a number" in f.lower()
        for f in report["findings"]
    )


def test_format_jwt_report_json_overflowing_number_claim_is_valid_json() -> None:
    """A raw ``1e999`` number claim overflows to infinity; keep JSON valid."""
    token = (
        _b64url(json.dumps({"alg": "HS256"}).encode())
        + "."
        + _b64url(b'{"exp":1e999,"sub":"user1"}')
        + "."
        + _b64url(b"fake-signature-bytes")
    )
    report = _strict_json_loads(format_jwt_report_json(run_jwt(token, now=NOW)))
    assert report["claims"]["exp"] == "Infinity"
    assert report["claims"]["sub"] == "user1"


def test_format_jwt_report_json_sanitizes_direct_data_without_mutating() -> None:
    """Direct formatter calls sanitize nested non-finite values in place."""
    data: dict[str, Any] = {
        "claims": {
            "exp": float("inf"),
            "tags": [float("nan"), {"score": float("-inf")}],
            "ratio": 2.5,
        },
        "pair": (float("inf"), 1),
    }
    report = _strict_json_loads(format_jwt_report_json(data))
    assert report["claims"]["exp"] == "Infinity"
    assert report["claims"]["tags"] == ["NaN", {"score": "-Infinity"}]
    assert report["claims"]["ratio"] == 2.5
    assert report["pair"] == ["Infinity", 1]
    # Sanitizing must not mutate the caller's data.
    assert isinstance(data["claims"]["exp"], float)
    assert isinstance(data["pair"][0], float)
    # A bare non-finite top-level value is valid JSON too.
    assert _strict_json_loads(format_jwt_report_json(cast(Any, float("inf")))) == "Infinity"


def test_format_jwt_report_markdown_finite_timestamp_still_iso() -> None:
    token = _make_token({"alg": "HS256"}, {"exp": NOW})
    md = format_jwt_report_markdown(run_jwt(token, now=NOW))
    assert "2023-11-14T22:13:20Z" in md
    assert "<out-of-range" not in md


@pytest.mark.parametrize("claim", ["exp", "nbf", "iat"])
def test_run_jwt_boolean_time_claim_is_not_a_timestamp(claim: str) -> None:
    """A JSON boolean time claim must not be read as the timestamp 1.

    ``bool`` subclasses ``int``, so ``{"exp": True}`` would otherwise be
    treated as ``exp == 1`` and reported as expired.
    """
    token = _make_token({"alg": "HS256"}, {claim: True})
    data = run_jwt(token, now=NOW)
    assert data[f"{claim}_status"] is None
    findings = cast(list[str], data["findings"])
    assert not any("expired" in f.lower() for f in findings)
    assert not any("not yet valid" in f.lower() for f in findings)
    assert not any("in the future" in f.lower() for f in findings)
    assert any("not a number" in f.lower() for f in findings)


def test_run_jwt_false_boolean_exp_not_expired() -> None:
    token = _make_token({"alg": "HS256"}, {"exp": False})
    data = run_jwt(token, now=NOW)
    assert data["exp_status"] is None
    findings = cast(list[str], data["findings"])
    assert not any("expired" in f.lower() for f in findings)


def test_run_jwt_numeric_string_time_claim_is_not_a_timestamp() -> None:
    token = _make_token({"alg": "HS256"}, {"exp": str(int(NOW) + 3600)})
    data = run_jwt(token, now=NOW)
    assert data["exp_status"] is None
    findings = cast(list[str], data["findings"])
    assert any("not a number" in f.lower() for f in findings)


def test_run_jwt_numeric_time_claim_still_evaluated() -> None:
    token = _make_token(
        {"alg": "HS256"},
        {"exp": NOW + 60, "iat": NOW - 60, "nbf": NOW - 60},
    )
    data = run_jwt(token, now=NOW)
    assert data["exp_status"] == "valid"
    assert data["iat_status"] == "valid"
    assert data["nbf_status"] == "valid"


def test_format_jwt_report_csv_sanitizes_formula_claim_value() -> None:
    import csv as _csv
    import io as _io

    data = {
        "valid_structure": True,
        "segment_count": 3,
        "has_signature": True,
        "token_length": 100,
        "algorithm": "HS256",
        "algorithm_type": "HMAC",
        "token_type": "JWT",
        "standard_claims": {},
        "other_claims": {"evil": "=cmd|' /C calc'!A0", "sum": "@SUM(A1:A2)"},
        "findings": [],
    }
    output = format_jwt_report_csv(data)
    reader = list(_csv.reader(_io.StringIO(output)))
    rows = {r[0]: r[1] for r in reader if len(r) >= 2}
    assert rows["evil"] == "'=cmd|' /C calc'!A0"
    assert rows["sum"] == "'@SUM(A1:A2)"


def test_format_jwt_report_markdown_non_dict() -> None:
    # Non-dict input should be normalized to empty dict (line 262)
    output = format_jwt_report_markdown(cast(Any, "not a dict"))
    assert "JWT Inspection Report" in output


def test_format_jwt_report_markdown_invalid_findings_non_list() -> None:
    # Invalid structure with non-list findings (lines 275->279, 277->276)
    data = {
        "valid_structure": False,
        "error": "bad token",
        "findings": "not a list",
    }
    output = format_jwt_report_markdown(data)
    assert "JWT Inspection Report" in output


def test_format_jwt_report_markdown_invalid_findings_bad_items() -> None:
    # Invalid structure with list containing non-scalar items (line 277->276)
    data = {
        "valid_structure": False,
        "error": "bad token",
        "findings": ["valid", {"dict": "bad"}, ["list", "bad"], 42],
    }
    output = format_jwt_report_markdown(data)
    assert "JWT Inspection Report" in output
    assert "- valid" in output
    # non-scalar items should be skipped


def test_format_jwt_report_markdown_valid_findings_bad_items() -> None:
    # Valid structure with list containing non-scalar items (line 339->338)
    data = {
        "valid_structure": True,
        "segment_count": 3,
        "has_signature": True,
        "token_length": 100,
        "algorithm": "HS256",
        "algorithm_type": "symmetric",
        "token_type": "JWT",
        "header": {"alg": "HS256"},
        "claims": {"sub": "user1", "exp": 1000000000},
        "standard_claims": {},
        "other_claims": {},
        "exp_status": "valid",
        "nbf_status": None,
        "iat_status": None,
        "findings": ["valid", {"dict": "bad"}, ["list", "bad"], 42],
        "finding_count": 1,
        "notes": [],
    }
    output = format_jwt_report_markdown(data)
    assert "JWT Inspection Report" in output
    assert "- valid" in output


def test_format_jwt_report_csv_non_dict() -> None:
    # Non-dict input should return only header (line 355)
    output = format_jwt_report_csv(cast(Any, "not a dict"))
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert len(lines) == 1


def test_format_jwt_report_csv_findings_bad_items() -> None:
    # CSV with findings containing non-scalar items (line 388->387)
    data = {
        "valid_structure": True,
        "segment_count": 3,
        "has_signature": True,
        "token_length": 100,
        "algorithm": "HS256",
        "algorithm_type": "symmetric",
        "token_type": "JWT",
        "standard_claims": {},
        "other_claims": {},
        "findings": ["valid", {"dict": "bad"}, ["list", "bad"], 42],
    }
    output = format_jwt_report_csv(data)
    # Only scalar items should be written
    assert "valid" in output
    assert "bad" not in output  # non-scalar items skipped
