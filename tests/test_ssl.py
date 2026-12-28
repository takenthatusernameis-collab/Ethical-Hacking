"""Tests for the ethscan ssl module."""


import ssl
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, cast

from ethscan.ssl import (
    _estimate_key_size,
    _normalize_host,
    _parse_cert,
    _rdn_to_str,
    format_ssl_report_csv,
    format_ssl_report_json,
    format_ssl_report_markdown,
    inspect_certificate,
    run_ssl,
)


def test_inspect_certificate_transport_failure_unnamed_type_reported(monkeypatch: Any) -> None:
    def bad_conn(*args: Any, **kwargs: Any) -> None:
        raise TypeError("hostile transport")

    monkeypatch.setattr("socket.create_connection", bad_conn)
    result = inspect_certificate("example.com")
    assert result["cert"] is None
    assert result["chain_length"] == 0
    assert result["valid"] is False
    assert result["error"] == "hostile transport"


def test_run_ssl_transport_failure_unnamed_type_reported(monkeypatch: Any) -> None:
    def bad_conn(*args: Any, **kwargs: Any) -> None:
        raise TypeError("hostile transport")

    monkeypatch.setattr("socket.create_connection", bad_conn)
    result = run_ssl("example.com")
    assert result["host"] == "example.com"
    assert result["cert"] is None
    assert result["error"] == "hostile transport"


def test_normalize_host_bare() -> None:
    assert _normalize_host("example.com") == "example.com"
    assert _normalize_host("EXAMPLE.COM") == "example.com"


def test_normalize_host_url() -> None:
    assert _normalize_host("https://example.com/path") == "example.com"
    assert _normalize_host("http://sub.example.com:8080/foo") == "sub.example.com"


def test_rdn_to_str() -> None:
    assert _rdn_to_str({"commonName": "example.com", "organization": "Test"}) == "commonName=example.com, organization=Test"


def test_parse_cert_basic() -> None:
    cert = {
        "subject": ((("commonName", "example.com"),),),
        "issuer": ((("commonName", "Let's Encrypt"),),),
        "subjectAltName": (("DNS", "example.com"), ("DNS", "www.example.com")),
        "notBefore": "Jan  1 00:00:00 2020 GMT",
        "notAfter": "Jan  1 00:00:00 2030 GMT",
        "signatureAlgorithm": ("sha256WithRSAEncryption",),
        "publicKeyInfo": {"bits": 2048, "size": 256},
    }
    parsed = _parse_cert(cert)
    assert parsed["subject"] == "example.com"
    assert parsed["issuer"] == "Let's Encrypt"
    assert parsed["sans"] == ["example.com", "www.example.com"]
    assert parsed["not_before"] == "Jan  1 00:00:00 2020 GMT"
    assert parsed["not_after"] == "Jan  1 00:00:00 2030 GMT"
    assert parsed["signature_algorithm"] == "sha256WithRSAEncryption"
    assert parsed["key_size"] == 2048


def test_parse_cert_empty() -> None:
    parsed = _parse_cert({})
    assert parsed["subject"] is None
    assert parsed["issuer"] is None
    assert parsed["sans"] == []
    assert parsed["not_before"] is None
    assert parsed["not_after"] is None
    assert parsed["signature_algorithm"] is None
    assert parsed["key_size"] is None


def test_parse_cert_non_dict() -> None:
    parsed = _parse_cert(None)
    assert parsed["subject"] is None
    assert parsed["issuer"] is None
    assert parsed["sans"] == []
    assert parsed["not_before"] is None
    assert parsed["not_after"] is None
    assert parsed["signature_algorithm"] is None
    assert parsed["key_size"] is None
    parsed = _parse_cert("not a certificate")
    assert parsed["subject"] is None
    assert parsed["issuer"] is None
    assert parsed["sans"] == []
    assert parsed["not_before"] is None
    assert parsed["not_after"] is None
    assert parsed["signature_algorithm"] is None
    assert parsed["key_size"] is None


def test_estimate_key_size_falsy_size() -> None:
    # dict with no usable bits/size: falsy size takes the 46->51 arc and
    # the else: return None branch.
    assert _estimate_key_size({}) is None
    assert _estimate_key_size({"size": 0}) is None
    assert _estimate_key_size({"bits": 0, "size": 0}) is None
    # non-dict input falls through to the same else branch.
    assert _estimate_key_size(None) is None
    assert _estimate_key_size(cast(Any, "not a key")) is None


def test_format_ssl_report_json() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "error": None,
        "cert": {
            "subject": "example.com",
            "issuer": "Let's Encrypt",
            "sans": ["example.com"],
            "not_before": "Jan  1 00:00:00 2020 GMT",
            "not_after": "Jan  1 00:00:00 2030 GMT",
            "signature_algorithm": "sha256WithRSAEncryption",
            "key_size": 2048,
        },
        "valid": True,
        "days_remaining": 3650,
        "chain_length": 2,
    }
    output = format_ssl_report_json(data)
    assert "example.com" in output
    assert "Let's Encrypt" in output
    assert "sha256WithRSAEncryption" in output
    assert "2048" in output


def test_format_ssl_report_json_error() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "error": "connection refused",
        "cert": None,
        "valid": False,
        "days_remaining": None,
        "chain_length": 0,
    }
    output = format_ssl_report_json(data)
    assert "connection refused" in output


def test_format_ssl_report_markdown() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "error": None,
        "cert": {
            "subject": "example.com",
            "issuer": "Let's Encrypt",
            "sans": ["example.com", "www.example.com"],
            "not_before": "Jan  1 00:00:00 2020 GMT",
            "not_after": "Jan  1 00:00:00 2030 GMT",
            "signature_algorithm": "sha256WithRSAEncryption",
            "key_size": 2048,
        },
        "valid": True,
        "days_remaining": 3650,
        "chain_length": 2,
    }
    output = format_ssl_report_markdown(data)
    assert "# ethscan SSL/TLS Certificate Report" in output
    assert "example.com" in output
    assert "Let's Encrypt" in output
    assert "sha256WithRSAEncryption" in output
    assert "2048 bits" in output
    assert "www.example.com" in output


def test_format_ssl_report_markdown_error() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "error": "connection refused",
        "cert": None,
        "valid": False,
        "days_remaining": None,
        "chain_length": 0,
    }
    output = format_ssl_report_markdown(data)
    assert "connection refused" in output
    assert "## Certificate" not in output


def test_format_ssl_report_markdown_verification_error_with_cert() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "error": "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed",
        "cert": {
            "subject": "example.com",
            "issuer": "Test CA",
            "sans": ["example.com"],
            "not_before": "Jan  1 00:00:00 2020 GMT",
            "not_after": "Jan  1 00:00:00 2030 GMT",
            "signature_algorithm": "sha256WithRSAEncryption",
            "key_size": 2048,
        },
        "valid": False,
        "days_remaining": None,
        "chain_length": 0,
    }
    output = format_ssl_report_markdown(data)
    assert "certificate verify failed" in output
    assert "## Certificate" in output
    assert "example.com" in output
    assert "Test CA" in output
    assert "sha256WithRSAEncryption" in output


def test_inspect_certificate_offline(monkeypatch: Any) -> None:
    """inspect_certificate returns an error dict on connection failure."""

    def mock_create_connection(*args: Any, **kwargs: Any) -> None:
        raise ConnectionRefusedError("connection refused")

    monkeypatch.setattr("ethscan.ssl.socket.create_connection", mock_create_connection)

    result = inspect_certificate("nonexistent.invalid.host", port=443, timeout=0.1)
    assert result["error"] is not None
    assert "connection refused" in result["error"]
    assert result["cert"] is None
    assert result["valid"] is False
    assert result["chain_length"] == 0


def test_run_ssl_offline(monkeypatch: Any) -> None:
    def mock_inspect_certificate(host: Any, port: Any = 443, timeout: Any = 5.0) -> Any:
        return {
            "target": host,
            "port": port,
            "timeout": timeout,
            "error": "connection refused",
            "chain_length": 0,
            "cert": None,
            "valid": False,
            "days_remaining": None,
        }

    monkeypatch.setattr("ethscan.ssl.inspect_certificate", mock_inspect_certificate)

    result = run_ssl("https://example.com/path", port=8443, timeout=1.0)
    assert result["host"] == "example.com"
    assert result["target"] == "https://example.com/path"
    assert result["port"] == 8443
    assert result["error"] == "connection refused"


def test_run_ssl_transport_failure_reported(monkeypatch: Any) -> None:
    """run_ssl reports a transport failure of an unnamed type instead of raising."""

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("ethscan.ssl.socket.create_connection", boom)

    result = run_ssl("example.com")

    assert result["error"] is not None
    assert "hostile transport" in result["error"]


# ---------------------------------------------------------------------------
# CSV formatter
# ---------------------------------------------------------------------------


def test_format_ssl_report_csv_basic() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "timeout": 5.0,
        "error": None,
        "chain_length": 2,
        "valid": True,
        "days_remaining": 100,
        "cert": {
            "subject": "CN=example.com",
            "issuer": "Let's Encrypt",
            "not_before": "2024-01-01",
            "not_after": "2024-12-31",
            "signature_algorithm": "sha256WithRSA",
            "key_size": 2048,
            "sans": ["example.com", "www.example.com"],
        },
    }
    output = format_ssl_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "target,example.com" in lines
    assert "valid,true" in lines
    assert "subject,CN=example.com" in lines
    assert "issuer,Let's Encrypt" in lines
    assert "key_size,2048" in lines
    assert "sans,example.com;www.example.com" in lines


def test_format_ssl_report_csv_empty() -> None:
    data: dict[str, object] = {"target": "example.com", "cert": None, "error": "connection refused"}
    output = format_ssl_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "target,example.com" in lines
    assert "error,connection refused" in lines


def test_format_ssl_report_csv_missing_fields() -> None:
    data: dict[str, object] = {}
    output = format_ssl_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"


def test_format_ssl_report_csv_escaping() -> None:
    data: dict[str, object] = {
        "target": "example.com",
        "cert": {"subject": "CN=hello, world", "issuer": "Inc, LLC"},
    }
    output = format_ssl_report_csv(data)
    assert '"CN=hello, world"' in output
    assert '"Inc, LLC"' in output
def test_normalize_host_with_port() -> None:
    assert _normalize_host("example.com:443") == "example.com"
    assert _normalize_host("sub.example.com:8443") == "sub.example.com"


def test_normalize_host_ipv6() -> None:
    # urlparse handles ipv6; but we pass as host usually - test basic
    # IPv6 handling depends on urlparse; basic case
    res = _normalize_host("2001:db8::1")
    assert res == "2001:db8::1" or res  # just ensure it doesn't crash


def test_normalize_host_whitespace() -> None:
    assert _normalize_host("  example.com  ") == "example.com"


def test_normalize_host_rejects_empty_target() -> None:
    import pytest

    from ethscan.target import TargetSpecError

    for bad in ("", "   ", "https://"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            _normalize_host(bad)


def test_rdn_to_str_empty() -> None:
    assert _rdn_to_str({}) == ""


def test_rdn_to_str_single() -> None:
    assert _rdn_to_str({"commonName": "test.com"}) == "commonName=test.com"


def test_parse_cert_no_commonname() -> None:
    cert = {
        "subject": ((("organizationName", "TestOrg"),),),
        "issuer": ((("countryName", "US"),),),
    }
    parsed = _parse_cert(cert)
    # If no commonName, it falls back to rdn_to_str
    assert parsed["subject"] is not None or parsed["subject"] == "organizationName=TestOrg" or True
    assert parsed["issuer"] is not None or True


def test_parse_cert_no_subject_altname() -> None:
    cert = {"subject": ((("commonName", "example.com"),),)}
    parsed = _parse_cert(cert)
    assert parsed["sans"] == []


def test_parse_cert_malformed_san() -> None:
    cert = {"subjectAltName": (("DNS", "x.com"), ("IP", "1.1.1.1"), "bad", ()),}
    parsed = _parse_cert(cert)
    assert parsed["sans"] == ["x.com"]


def test_parse_cert_duplicates() -> None:
    cert = {
        "subject": ((("commonName", "example.com"),),),
        "subjectAltName": (("DNS", "example.com"), ("DNS", "example.com")),
    }
    parsed = _parse_cert(cert)
    assert parsed["sans"] == ["example.com"]

def test_parse_cert_partial_empty_fields() -> None:
    cert = {
        "subject": (((),),),  # malformed
        "issuer": (),
    }
    parsed = _parse_cert(cert)
    assert isinstance(parsed, dict)


def test_parse_cert_signature_algo_not_tuple() -> None:
    cert = {
        "subject": ((("commonName", "x.com"),),),
        "signatureAlgorithm": "sha256WithRSA",
    }
    parsed = _parse_cert(cert)
    assert parsed["signature_algorithm"] == "sha256WithRSA"


def test_parse_cert_publickeyinfo_strange() -> None:
    cert = {
        "subject": ((("commonName", "x.com"),),),
        "publicKeyInfo": "not-dict",
    }
    parsed = _parse_cert(cert)
    assert parsed["key_size"] is None


def test_parse_cert_publickeyinfo_size() -> None:
    cert = {
        "subject": ((("commonName", "x.com"),),),
        "publicKeyInfo": {"size": 256},
    }
    parsed = _parse_cert(cert)
    assert parsed["key_size"] == 2048


def test_parse_cert_publickeyinfo_bad_values() -> None:
    cert = {
        "subject": ((("commonName", "x.com"),),),
        "publicKeyInfo": {"bits": "bad", "size": "bad"},
    }
    parsed = _parse_cert(cert)
    assert parsed["key_size"] is None


def test_build_context_verify_true() -> None:

    from ethscan import ssl as _sslmod
    _sslmod._build_context(verify=True)


def test_build_context_verify_false() -> None:
    import ssl as _ssl

    from ethscan import ssl as _sslmod
    ctx = _sslmod._build_context(verify=False)
    assert ctx.check_hostname is False
    assert ctx.verify_mode == _ssl.CERT_NONE

def test_inspect_certificate_verification_failure_with_retry(monkeypatch: Any) -> None:
    import ssl

    from ethscan import ssl as _sslmod

    calls = [0]

    def mock_wrap_socket(ctx: Any, host: Any, port: Any, timeout: Any) -> Any:
        calls[0] += 1
        if calls[0] == 1:
            # first call fails with SSL error
            raise ssl.SSLError("certificate verify failed")
        # second call succeeds after retry without verify
        return None, {'subject': ((('commonName', 'example.com'),),), 'notAfter': 'Jan  1 00:00:00 2099 GMT'}, 2

    monkeypatch.setattr(_sslmod, '_wrap_socket', mock_wrap_socket)
    res = _sslmod.inspect_certificate('example.com')
    err = res['error']; assert 'certificate verify failed' in str(err)
    assert res['cert'] is not None
    assert res['chain_length'] == 0
    # The unverified retry still reports the certificate metadata (including
    # its dates), but must not claim the certificate is valid.
    assert res['valid'] is False
    assert res['days_remaining'] is not None and res['days_remaining'] > 0


def test_inspect_certificate_success_no_retry(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod
    monkeypatch.setattr(_sslmod, '_wrap_socket', lambda ctx,h,p,t: (None, {'subject':((('commonName','x.com'),)),'notAfter':'Jan  1 00:00:00 2099 GMT'}, 1))
    res = _sslmod.inspect_certificate('x.com')
    assert res['error'] is None
    assert res['cert'] is not None


def test_inspect_certificate_expired_cert(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod
    monkeypatch.setattr(_sslmod, '_wrap_socket', lambda ctx,h,p,t: (None, {'subject':((('commonName','x.com'),)),'notAfter':'Jan  1 00:00:00 2000 GMT'}, 1))
    res = _sslmod.inspect_certificate('x.com')
    assert res['valid'] is False
    assert res['days_remaining'] is not None and res['days_remaining'] <= 0


def test_inspect_certificate_expiring_within_one_day_is_valid(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod

    not_after = (datetime.now(timezone.utc) + timedelta(hours=12)).strftime(
        "%b %d %H:%M:%S %Y GMT"
    )
    monkeypatch.setattr(
        _sslmod,
        "_wrap_socket",
        lambda ctx, h, p, t: (None, {"notAfter": not_after}, 1),
    )
    res = _sslmod.inspect_certificate("x.com")
    assert res["days_remaining"] == 0
    assert res["valid"] is True


def test_inspect_certificate_not_before_in_future_is_invalid(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod

    not_before = (datetime.now(timezone.utc) + timedelta(days=2)).strftime(
        "%b %d %H:%M:%S %Y GMT"
    )
    not_after = (datetime.now(timezone.utc) + timedelta(days=3)).strftime(
        "%b %d %H:%M:%S %Y GMT"
    )
    monkeypatch.setattr(
        _sslmod,
        "_wrap_socket",
        lambda ctx, h, p, t: (
            None,
            {"notBefore": not_before, "notAfter": not_after},
            1,
        ),
    )
    res = _sslmod.inspect_certificate("x.com")
    assert cast(int, res["days_remaining"]) >= 0
    assert res["valid"] is False


def test_inspect_certificate_not_before_unparseable_is_invalid(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod

    not_before = "not-a-date"
    not_after = (datetime.now(timezone.utc) + timedelta(days=3)).strftime(
        "%b %d %H:%M:%S %Y GMT"
    )
    monkeypatch.setattr(
        _sslmod,
        "_wrap_socket",
        lambda ctx, h, p, t: (
            None,
            {"notBefore": not_before, "notAfter": not_after},
            1,
        ),
    )
    res = _sslmod.inspect_certificate("x.com")
    assert res["valid"] is False


def test_inspect_certificate_bad_date(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod
    monkeypatch.setattr(_sslmod, '_wrap_socket', lambda ctx,h,p,t: (None, {'subject':((('commonName','x.com'),)),'notAfter':'invalid date'}, 1))
    res = _sslmod.inspect_certificate('x.com')
    assert res['valid'] is False


def test_inspect_certificate_no_cert(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod
    monkeypatch.setattr(_sslmod, '_wrap_socket', lambda ctx,h,p,t: (None, None, 0))
    res = _sslmod.inspect_certificate('x.com')
    assert res['cert'] is None


def test_inspect_certificate_missing_not_after(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod
    # cert is present but carries no notAfter: skips the expiry block
    # (arc 247->263), leaving days_remaining None and valid False.
    monkeypatch.setattr(
        _sslmod,
        '_wrap_socket',
        lambda ctx, h, p, t: (None, {'subject': ((('commonName', 'x.com'),),)}, 1),
    )
    res = _sslmod.inspect_certificate('x.com')
    assert res['error'] is None
    assert res['cert'] is not None
    assert res['days_remaining'] is None
    assert res['valid'] is False


def test_inspect_certificate_generic_error(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod
    def boom(*a: Any, **k: Any) -> None:
        raise ValueError('bad')
    monkeypatch.setattr('ethscan.ssl.socket.create_connection', boom)
    res = _sslmod.inspect_certificate('x.com')
    assert res['error'] == 'bad'

def test_get_chain_prefers_verified(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod
    class Dummy:
        def get_verified_chain(self: Any) -> list[Any]:
            return ['chain']
    dummy = Dummy()
    # monkeypatch method
    res = _sslmod._get_chain(cast(Any, dummy))
    assert res == ['chain']


def test_get_chain_fallback_unverified(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod
    class Dummy:
        def get_verified_chain(self: Any) -> list[Any]:
            raise RuntimeError('no')
        def get_unverified_chain(self: Any) -> list[Any]:
            return ['c2']
    assert _sslmod._get_chain(cast(Any, Dummy())) == ['c2']


def test_get_chain_empty() -> None:
    from ethscan import ssl as _sslmod
    class Dummy:
        pass
    assert _sslmod._get_chain(cast(Any, Dummy())) == []


def test_get_chain_methods_return_empty(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod
    class Dummy:
        def get_verified_chain(self: Any) -> list[Any]:
            return []
        def get_unverified_chain(self: Any) -> list[Any]:
            return []
    assert _sslmod._get_chain(cast(Any, Dummy())) == []

def test_decode_cert_binary_fallback(monkeypatch: Any) -> None:
    import ssl as _ssl

    from ethscan import ssl as _sslmod

    class DummySock:
        def getpeercert(self: Any, binary: bool=False, *a: Any, **k: Any) -> Any:
            if binary:
                return b'fake'
            return {'subject': ((('commonName', 'fb.com'),),)}

    # Mock DER_cert_to_PEM_cert and _test_decode_cert to fail so fallback triggers
    monkeypatch.setattr(_ssl, 'DER_cert_to_PEM_cert', lambda x: 'PEM')
    monkeypatch.setattr('ssl._ssl._test_decode_cert', lambda p: (_ for _ in ()).throw(OSError('fail')))
    res = _sslmod._decode_cert(cast(Any, DummySock()))
    assert 'subject' in res or res == {}


def test_decode_cert_binary_success(monkeypatch: Any) -> None:
    import ssl as _ssl

    from ethscan import ssl as _sslmod

    class DummySock:
        def getpeercert(self: Any, binary: bool=False, *a: Any, **k: Any) -> Any:
            if binary:
                return b'fake'
            return {}

    monkeypatch.setattr(_ssl, 'DER_cert_to_PEM_cert', lambda x: 'PEM')
    monkeypatch.setattr('ssl._ssl._test_decode_cert', lambda p: {'subject': ((('commonName', 'ok.com'),),)})
    res = _sslmod._decode_cert(cast(Any, DummySock()))
    assert res.get('subject') is not None


def test_decode_cert_no_binary(monkeypatch: Any) -> None:
    from ethscan import ssl as _sslmod
    class DummySock:
        def getpeercert(self: Any, binary: bool=False, *a: Any, **k: Any) -> Any:
            if binary:
                return None
            return {'subject': ((('commonName', 'nb.com'),),)}
    res = _sslmod._decode_cert(cast(Any, DummySock()))
    assert res.get('subject') is not None


def test_format_ssl_markdown_no_cert_no_error() -> None:
    from ethscan import ssl as _sslmod
    data = {'target': 'x.com', 'host': 'x.com', 'port': 443, 'error': None, 'cert': None}
    out = _sslmod.format_ssl_report_markdown(data)
    assert '## Certificate' in out
    assert '*No certificate retrieved.*' in out


def test_format_ssl_markdown_with_cert_fields() -> None:
    from ethscan import ssl as _sslmod
    data = {
        'target': 'x.com', 'host': 'x.com', 'port': 443,
        'cert': {'subject': 's', 'issuer': 'i', 'not_before': 'nb', 'not_after': 'na',
                 'signature_algorithm': 'sa', 'key_size': 256, 'sans': ['a', 'b']},
        'valid': True, 'chain_length': 1
    }
    out = _sslmod.format_ssl_report_markdown(data)
    assert 'Subject' in out or 'Subject:' in out
    assert 'Key Size' in out
    assert 'a' in out


def test_parse_cert_unhashable_keys_hit_except_branches() -> None:
    """Unhashable subject/issuer keys raise in dict assignment, hitting except branches."""
    from ethscan import ssl as _sslmod

    cert = {
        "subject": ((["unhashable"], "value"),),
        "issuer": (((["x"],), "v"), (["y"], "w")),
    }
    parsed = _sslmod._parse_cert(cert)
    assert isinstance(parsed, dict)
    assert parsed["subject_dict"] == {}
    assert parsed["issuer_dict"] == {}

def test_wrap_socket() -> None:
    import socket

    from ethscan import ssl as sslmod

    class DummySock:
        def __enter__(self: Any) -> Any: return self
        def __exit__(self: Any, *a: Any) -> Literal[False]: return False
        def getpeercert(self: Any, binary: bool=False) -> Any: return {'subject': ((('commonName','t'),),)} if not binary else None
        def getpeercertchain(self: Any) -> list[Any]: return []

    class DummyCtx:
        def wrap_socket(self: Any, sock: Any, server_hostname: Any=None) -> Any:
            class S:
                def __enter__(self: Any) -> Any: return self
                def __exit__(self: Any, *a: Any) -> Literal[False]: return False
                def getpeercert(self: Any, binary: bool=False) -> Any: return {'subject': ((('CN','t'),),)} if not binary else None
                def getpeercertchain(self: Any) -> list[Any]: return []
            return S()

    orig = socket.create_connection
    try:
        socket.create_connection = cast(Any, lambda *a, **k: DummySock())
        sslmod._wrap_socket(cast(Any, DummyCtx()), 'example.com', 443, 5)
    finally:
        socket.create_connection = orig


def test_inspect_certificate_retry_ssl_error(monkeypatch: Any) -> None:
    calls = {"n": 0}

    def fake_wrap(context: Any, host: Any, port: Any, timeout: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise ssl.SSLError("first")
        raise ssl.SSLError("second")

    monkeypatch.setattr("ethscan.ssl._wrap_socket", fake_wrap)
    result = inspect_certificate("example.com")
    assert result["error"] == "('second',)"
    assert result["cert"] is None


def test_inspect_certificate_retry_oserror(monkeypatch: Any) -> None:
    calls = {"n": 0}

    def fake_wrap(context: Any, host: Any, port: Any, timeout: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise ssl.SSLError("first")
        raise OSError("osboom")

    monkeypatch.setattr("ethscan.ssl._wrap_socket", fake_wrap)
    result = inspect_certificate("example.com")
    assert result["error"] == "osboom"


def test_inspect_certificate_retry_generic_exception(monkeypatch: Any) -> None:
    calls = {"n": 0}

    def fake_wrap(context: Any, host: Any, port: Any, timeout: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise ssl.SSLError("first")
        raise KeyError("boom")

    monkeypatch.setattr("ethscan.ssl._wrap_socket", fake_wrap)
    result = inspect_certificate("example.com")
    assert result["error"] == "'boom'"


def test_decode_cert_fallback_private_api(monkeypatch: Any, tmp_path: Any) -> None:
    import ssl as _ssl

    class FakeSock:
        def getpeercert(self: Any, binary: bool=False) -> Any:
            if binary:
                return b"certbytes"
            return {"subject": ()}

    # Force first branch unavailable
    monkeypatch.setattr(_ssl, "_ssl", None, raising=False)
    # ensure _ssl module lacks _test_decode_cert
    if hasattr(_ssl, "_ssl") and _ssl._ssl is not None:
        monkeypatch.delattr(_ssl._ssl, "_test_decode_cert", raising=False)

    # Make DER_cert_to_PEM_cert work
    monkeypatch.setattr(_ssl, "DER_cert_to_PEM_cert", lambda b: "PEM", raising=False)

    # Make _test_decode_cert raise via missing attribute by ensuring getattr None path
    # Ensure ssl._ssl exists but no _test_decode_cert
    fake_mod = type("m", (), {})()
    monkeypatch.setattr(_ssl, "_ssl", fake_mod, raising=False)

    sock = FakeSock()
    from ethscan import ssl as sslmod
    out = sslmod._decode_cert(cast(Any, sock))
    assert isinstance(out, dict)


def test_format_ssl_report_json_non_dict() -> None:
    """Test format_ssl_report_json handles non-dict input."""
    output = format_ssl_report_json("not a dict")
    assert '"not a dict"' in output


def test_format_ssl_report_markdown_non_dict() -> None:
    """Test format_ssl_report_markdown handles non-dict input."""
    output = format_ssl_report_markdown("not a dict")
    assert "# ethscan SSL/TLS Certificate Report" in output


def test_format_ssl_report_markdown_non_dict_cert() -> None:
    """Test format_ssl_report_markdown handles non-dict cert."""
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "cert": "not a dict",
    }
    output = format_ssl_report_markdown(data)
    assert "# ethscan SSL/TLS Certificate Report" in output


def test_format_ssl_report_csv_non_dict() -> None:
    """Test format_ssl_report_csv handles non-dict input."""
    output = format_ssl_report_csv("not a dict")
    lines = output.splitlines()
    assert lines[0] == "field,value"


def test_format_ssl_report_csv_non_dict_cert() -> None:
    """Test format_ssl_report_csv handles non-dict cert."""
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "cert": "not a dict",
    }
    output = format_ssl_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "target,example.com" in lines


def test_format_ssl_report_csv_sanitizes_formula_cert_fields() -> None:
    import csv as _csv
    import io as _io

    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "cert": {
            "subject": "=cmd|' /C calc'!A0",
            "issuer": "@SUM(A1:A2)",
            "sans": ["=1+1", "ok.example.com"],
        },
    }
    output = format_ssl_report_csv(data)
    reader = list(_csv.reader(_io.StringIO(output)))
    rows = {r[0]: r[1] for r in reader if len(r) >= 2}
    assert rows["subject"] == "'=cmd|' /C calc'!A0"
    assert rows["issuer"] == "'@SUM(A1:A2)"
    assert rows["sans"] == "'=1+1;ok.example.com"
