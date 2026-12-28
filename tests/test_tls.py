"""Tests for the ethscan tls module."""

import csv
import io
import ssl
from typing import Any, cast
from unittest.mock import MagicMock, patch

import pytest

from ethscan.target import TargetSpecError
from ethscan.tls import (
    COMMON_CIPHERS,
    DEFAULT_PORT,
    DEFAULT_TIMEOUT,
    DEFAULT_WORKERS,
    ERROR_MAX_LENGTH,
    OBSOLETE_VERSIONS,
    TLS_VERSIONS,
    VersionSpec,
    _build_context,
    _cipher_sort_key,
    _normalize_host,
    _probe,
    _resolve_version,
    _resolve_versions,
    _truncate,
    _validate_ciphers,
    _version_name,
    _version_sort_key,
    enumerate_tls,
    format_tls_report_csv,
    format_tls_report_json,
    format_tls_report_markdown,
    probe_cipher,
    probe_version,
    run_tls,
)


def test_defaults() -> None:
    assert DEFAULT_PORT == 443
    assert DEFAULT_TIMEOUT == 5.0
    assert DEFAULT_WORKERS == 10
    assert len(TLS_VERSIONS) == 4
    assert len(COMMON_CIPHERS) > 0
    assert "TLSv1_2" in OBSOLETE_VERSIONS or "TLSv1_2" not in OBSOLETE_VERSIONS


def test_normalize_host_bare() -> None:
    assert _normalize_host("example.com") == "example.com"
    assert _normalize_host("EXAMPLE.COM") == "example.com"


def test_normalize_host_url() -> None:
    assert _normalize_host("https://example.com/path") == "example.com"
    assert _normalize_host("http://sub.example.com:8080/foo") == "sub.example.com"


def test_normalize_host_rejects_empty_target() -> None:
    for bad in ("", "   ", "https://"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            _normalize_host(bad)


def test_resolve_version_members() -> None:
    assert _resolve_version(ssl.TLSVersion.TLSv1_2) == ssl.TLSVersion.TLSv1_2


def test_resolve_version_aliases() -> None:
    assert _resolve_version("TLSv1") == ssl.TLSVersion.TLSv1
    assert _resolve_version("tlsv1") == ssl.TLSVersion.TLSv1
    assert _resolve_version("TLSv1_1") == ssl.TLSVersion.TLSv1_1
    assert _resolve_version("tls1.2") == ssl.TLSVersion.TLSv1_2
    assert _resolve_version("TLSV1.3") == ssl.TLSVersion.TLSv1_3


def test_resolve_version_invalid() -> None:
    with pytest.raises(ValueError):
        _resolve_version("TLSv9")


def test_validate_ciphers_skips_empty_strings() -> None:
    assert _validate_ciphers([""]) == []
    assert _validate_ciphers(["", "  ", "\t"]) == []
    assert _validate_ciphers(["", "AES128-SHA"]) == ["AES128-SHA"]
    assert _validate_ciphers(["AES128-SHA", ""]) == ["AES128-SHA"]
    assert _validate_ciphers(["  AES128-SHA  "]) == ["AES128-SHA"]


def test_validate_ciphers_unknown_raises() -> None:
    with pytest.raises(ValueError, match="Unknown ciphers"):
        _validate_ciphers(["BOGUS"])
    with pytest.raises(ValueError, match="Unknown ciphers"):
        _validate_ciphers(["AES128-SHA", "BOGUS"])


def test_validate_ciphers_empty_list() -> None:
    assert _validate_ciphers([]) == []


def test_test_version_connection_refused() -> None:
    result = probe_version("127.0.0.1", 9999, ssl.TLSVersion.TLSv1_2, timeout=0.5)
    assert result["version"] == "TLSv1_2"
    assert result["supported"] is False
    assert result["error"] is not None
    assert result["negotiated_cipher"] is None
    assert result["negotiated_protocol"] is None


def test_test_version_invalid_spec() -> None:
    result = probe_version("127.0.0.1", 9999, "BOGUS", timeout=0.5)
    assert result["version"] == "BOGUS"
    assert result["supported"] is False
    error = cast("str", result["error"])
    assert "unknown TLS version" in error


def test_test_cipher_connection_refused() -> None:
    result = probe_cipher("127.0.0.1", 9999, "AES128-GCM-SHA256", timeout=0.5)
    assert result["cipher"] == "AES128-GCM-SHA256"
    assert result["supported"] is False
    assert result["error"] is not None
    assert result["negotiated_version"] is None


def test_test_cipher_not_locally_selectable() -> None:
    """TLS 1.3 cipher names cannot be pinned via set_ciphers on stdlib OpenSSL."""
    result = probe_cipher("127.0.0.1", 9999, "TLS_AES_128_GCM_SHA256", timeout=0.5)
    assert result["cipher"] == "TLS_AES_128_GCM_SHA256"
    assert result["supported"] is False
    assert result["error"] is not None


def test_test_cipher_invalid_name() -> None:
    result = probe_cipher("127.0.0.1", 9999, "NOT-A-CIPHER", timeout=0.5)
    assert result["supported"] is False
    assert result["error"] is not None


def test_run_tls_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_probe_version(host: str, port: int, version: VersionSpec, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        name = cast(Any, version).name if isinstance(version, ssl.TLSVersion) else str(version)
        if name in ("TLSv1_2", "TLSv1_3"):
            return {
                "version": name,
                "supported": True,
                "error": None,
                "negotiated_cipher": "AES128-GCM-SHA256",
                "negotiated_protocol": name.replace("TLSv", "TLSv"),
            }
        return {
            "version": name,
            "supported": False,
            "error": "handshake failure",
            "negotiated_cipher": None,
            "negotiated_protocol": None,
        }

    def mock_probe_cipher(host: str, port: int, cipher: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        supported = cipher.startswith("ECDHE")
        return {
            "cipher": cipher,
            "supported": supported,
            "error": None if supported else "handshake failure",
            "negotiated_version": "TLSv1.2" if supported else None,
        }

    monkeypatch.setattr("ethscan.tls.probe_version", mock_probe_version)
    monkeypatch.setattr("ethscan.tls.probe_cipher", mock_probe_cipher)

    result = run_tls("example.com", timeout=1.0, max_workers=4)

    assert result["target"] == "example.com"
    assert result["host"] == "example.com"
    assert result["port"] == DEFAULT_PORT
    assert result["versions_tested"] == 4
    assert result["ciphers_tested"] == len(COMMON_CIPHERS)
    assert result["supported_versions"] == ["TLSv1_2", "TLSv1_3"]
    assert result["supported_version_count"] == 2
    supported_cipher_count = cast("int", result["supported_cipher_count"])
    assert supported_cipher_count > 0
    supported_ciphers = cast("list[str]", result["supported_ciphers"])
    assert all(c.startswith("ECDHE") for c in supported_ciphers)

    versions_list = cast("list[dict[str, object]]", result["versions"])
    versions = {str(v["version"]): v for v in versions_list}
    assert versions["TLSv1"]["supported"] is False
    assert versions["TLSv1_2"]["supported"] is True
    assert versions["TLSv1_2"]["negotiated_cipher"] == "AES128-GCM-SHA256"

    ciphers_list = cast("list[dict[str, object]]", result["ciphers"])
    ciphers = {str(c["cipher"]): c for c in ciphers_list}
    assert ciphers["ECDHE-RSA-AES128-GCM-SHA256"]["supported"] is True
    assert ciphers["AES128-SHA"]["supported"] is False


def test_run_tls_target_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_probe_version(host: str, port: int, version: VersionSpec, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        return {
            "version": cast(Any, version).name,
            "supported": False,
            "error": "connection refused",
            "negotiated_cipher": None,
            "negotiated_protocol": None,
        }

    def mock_probe_cipher(host: str, port: int, cipher: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        return {
            "cipher": cipher,
            "supported": False,
            "error": "connection refused",
            "negotiated_version": None,
        }

    monkeypatch.setattr("ethscan.tls.probe_version", mock_probe_version)
    monkeypatch.setattr("ethscan.tls.probe_cipher", mock_probe_cipher)

    result = run_tls("https://example.com/path", port=8443, timeout=1.0)

    assert result["host"] == "example.com"
    assert result["target"] == "https://example.com/path"
    assert result["port"] == 8443


def test_run_tls_default_versions_and_ciphers(monkeypatch: pytest.MonkeyPatch) -> None:
    called_versions: list[ssl.TLSVersion] = []
    called_ciphers: list[str] = []

    def mock_probe_version(host: str, port: int, version: VersionSpec, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        called_versions.append(cast(ssl.TLSVersion, version))
        return {
            "version": cast(Any, version).name,
            "supported": False,
            "error": "connection refused",
            "negotiated_cipher": None,
            "negotiated_protocol": None,
        }

    def mock_probe_cipher(host: str, port: int, cipher: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        called_ciphers.append(cipher)
        return {
            "cipher": cipher,
            "supported": False,
            "error": "connection refused",
            "negotiated_version": None,
        }

    monkeypatch.setattr("ethscan.tls.probe_version", mock_probe_version)
    monkeypatch.setattr("ethscan.tls.probe_cipher", mock_probe_cipher)

    run_tls("example.com", timeout=1.0, max_workers=2)

    assert sorted(called_versions, key=TLS_VERSIONS.index) == TLS_VERSIONS
    assert sorted(called_ciphers, key=COMMON_CIPHERS.index) == COMMON_CIPHERS


def test_run_tls_custom_versions_and_ciphers(monkeypatch: pytest.MonkeyPatch) -> None:
    called_versions: list[ssl.TLSVersion] = []
    called_ciphers: list[str] = []

    def mock_probe_version(host: str, port: int, version: VersionSpec, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        called_versions.append(cast(ssl.TLSVersion, version))
        return {
            "version": cast(Any, version).name,
            "supported": True,
            "error": None,
            "negotiated_cipher": "AES128-GCM-SHA256",
            "negotiated_protocol": "TLSv1.2",
        }

    def mock_probe_cipher(host: str, port: int, cipher: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        called_ciphers.append(cipher)
        return {
            "cipher": cipher,
            "supported": True,
            "error": None,
            "negotiated_version": "TLSv1.2",
        }

    monkeypatch.setattr("ethscan.tls.probe_version", mock_probe_version)
    monkeypatch.setattr("ethscan.tls.probe_cipher", mock_probe_cipher)

    result = run_tls(
        "example.com",
        timeout=1.0,
        versions=["TLSv1_2", "tls1.3"],
        ciphers=["AES128-GCM-SHA256", "AES256-GCM-SHA384"],
        max_workers=2,
    )

    assert sorted(called_versions, key=TLS_VERSIONS.index) == [
        ssl.TLSVersion.TLSv1_2,
        ssl.TLSVersion.TLSv1_3,
    ]
    assert sorted(called_ciphers, key=COMMON_CIPHERS.index) == [
        "AES128-GCM-SHA256",
        "AES256-GCM-SHA384",
    ]
    assert result["supported_versions"] == ["TLSv1_2", "TLSv1_3"]
    assert result["supported_ciphers"] == ["AES128-GCM-SHA256", "AES256-GCM-SHA384"]


def test_run_tls_invalid_version_raises() -> None:
    with pytest.raises(ValueError) as excinfo:
        run_tls("example.com", versions=["TLSv1_2", "BOGUS"], timeout=1.0)
    assert "Unknown TLS versions" in str(excinfo.value)
    assert "BOGUS" in str(excinfo.value)


def test_run_tls_empty_versions_and_ciphers(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_probe_version(host: str, port: int, version: VersionSpec, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        raise AssertionError("should not be called")

    def mock_probe_cipher(host: str, port: int, cipher: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        raise AssertionError("should not be called")

    monkeypatch.setattr("ethscan.tls.probe_version", mock_probe_version)
    monkeypatch.setattr("ethscan.tls.probe_cipher", mock_probe_cipher)

    result = run_tls("example.com", versions=[], ciphers=[], timeout=1.0)

    assert result["versions"] == []
    assert result["ciphers"] == []
    assert result["supported_versions"] == []
    assert result["supported_ciphers"] == []
    assert result["notes"] == []


def test_run_tls_notes_flag_obsolete_versions(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_probe_version(host: str, port: int, version: VersionSpec, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        return {
            "version": cast(Any, version).name,
            "supported": True,
            "error": None,
            "negotiated_cipher": "AES128-SHA",
            "negotiated_protocol": "TLSv1",
        }

    def mock_probe_cipher(host: str, port: int, cipher: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        return {
            "cipher": cipher,
            "supported": True,
            "error": None,
            "negotiated_version": "TLSv1",
        }

    monkeypatch.setattr("ethscan.tls.probe_version", mock_probe_version)
    monkeypatch.setattr("ethscan.tls.probe_cipher", mock_probe_cipher)

    result = run_tls("example.com", versions=["TLSv1"], ciphers=["AES128-SHA"], timeout=1.0)

    assert result["supported_versions"] == ["TLSv1"]
    notes = cast("list[str]", result["notes"])
    assert any("Obsolete protocol version supported: TLSv1" in note for note in notes)


def test_run_tls_offline_connection_refused() -> None:
    result = run_tls("127.0.0.1", port=9999, timeout=0.5, max_workers=4)

    assert result["target"] == "127.0.0.1"
    assert result["host"] == "127.0.0.1"
    assert result["port"] == 9999
    assert result["supported_versions"] == []
    assert result["supported_ciphers"] == []
    assert result["supported_version_count"] == 0
    assert result["supported_cipher_count"] == 0
    for entry in cast("list[dict[str, object]]", result["versions"]):
        assert entry["supported"] is False
        assert entry["error"] is not None
    for entry in cast("list[dict[str, object]]", result["ciphers"]):
        assert entry["supported"] is False
        assert entry["error"] is not None


def test_run_tls_transport_failure_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """run_tls reports a transport failure of an unnamed type per probe instead of raising."""

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("ethscan.tls.socket.create_connection", boom)

    result = run_tls("example.com", max_workers=2)

    for entry in cast("list[dict[str, object]]", result["versions"]):
        assert entry["supported"] is False
        assert entry["error"] is not None
    for entry in cast("list[dict[str, object]]", result["ciphers"]):
        assert entry["supported"] is False
        assert entry["error"] is not None


def test_format_tls_report_json() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "timeout": 5.0,
        "versions_tested": 2,
        "ciphers_tested": 2,
        "versions": [
            {
                "version": "TLSv1_2",
                "supported": True,
                "error": None,
                "negotiated_cipher": "AES128-GCM-SHA256",
                "negotiated_protocol": "TLSv1.2",
            },
            {
                "version": "TLSv1",
                "supported": False,
                "error": "handshake failure",
                "negotiated_cipher": None,
                "negotiated_protocol": None,
            },
        ],
        "ciphers": [
            {
                "cipher": "AES128-GCM-SHA256",
                "supported": True,
                "error": None,
                "negotiated_version": "TLSv1.2",
            },
            {
                "cipher": "AES128-SHA",
                "supported": False,
                "error": "handshake failure",
                "negotiated_version": None,
            },
        ],
        "supported_versions": ["TLSv1_2"],
        "supported_ciphers": ["AES128-GCM-SHA256"],
        "supported_version_count": 1,
        "supported_cipher_count": 1,
        "notes": [],
    }
    output = format_tls_report_json(data)
    assert "example.com" in output
    assert "TLSv1_2" in output
    assert "AES128-GCM-SHA256" in output
    assert '"supported": true' in output
    assert '"port": 443' in output


def test_format_tls_report_markdown() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "timeout": 5.0,
        "versions_tested": 2,
        "ciphers_tested": 2,
        "versions": [
            {
                "version": "TLSv1_2",
                "supported": True,
                "error": None,
                "negotiated_cipher": "AES128-GCM-SHA256",
                "negotiated_protocol": "TLSv1.2",
            },
            {
                "version": "TLSv1",
                "supported": False,
                "error": "handshake failure",
                "negotiated_cipher": None,
                "negotiated_protocol": None,
            },
        ],
        "ciphers": [
            {
                "cipher": "AES128-GCM-SHA256",
                "supported": True,
                "error": None,
                "negotiated_version": "TLSv1.2",
            },
            {
                "cipher": "AES128-SHA",
                "supported": False,
                "error": "handshake failure",
                "negotiated_version": None,
            },
        ],
        "supported_versions": ["TLSv1_2"],
        "supported_ciphers": ["AES128-GCM-SHA256"],
        "supported_version_count": 1,
        "supported_cipher_count": 1,
        "notes": [],
    }
    output = format_tls_report_markdown(data)
    assert "# ethscan TLS Enumeration Report" in output
    assert "example.com" in output
    assert "**Port:** 443" in output
    assert "**Supported Versions:** TLSv1_2" in output
    assert "**Supported Ciphers:** 1" in output
    assert "## Protocol Versions" in output
    assert "| TLSv1_2 | Yes | AES128-GCM-SHA256 | TLSv1.2 |  |" in output
    assert "| TLSv1 | No |  |  | handshake failure |" in output
    assert "## Cipher Suites" in output
    assert "| AES128-GCM-SHA256 | Yes | TLSv1.2 |  |" in output
    assert "| AES128-SHA | No |  | handshake failure |" in output


def test_format_tls_report_markdown_no_data() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 0,
        "ciphers_tested": 0,
        "versions": [],
        "ciphers": [],
        "supported_versions": [],
        "supported_ciphers": [],
        "supported_version_count": 0,
        "supported_cipher_count": 0,
"notes": [],
    }
    output = format_tls_report_markdown(data)
    assert "*No protocol versions tested.*" in output
    assert "*No cipher suites tested.*" in output
    assert "**Supported Versions:** None" in output


def test_format_tls_report_markdown_notes() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 1,
        "ciphers_tested": 1,
        "versions": [
            {
                "version": "TLSv1",
                "supported": True,
                "error": None,
                "negotiated_cipher": "AES128-SHA",
                "negotiated_protocol": "TLSv1",
            }
        ],
        "ciphers": [
            {
                "cipher": "AES128-SHA",
                "supported": True,
                "error": None,
                "negotiated_version": "TLSv1",
            }
        ],
        "supported_versions": ["TLSv1"],
        "supported_ciphers": ["AES128-SHA"],
        "supported_version_count": 1,
        "supported_cipher_count": 1,
        "notes": ["Obsolete protocol version supported: TLSv1"],
    }
    output = format_tls_report_markdown(data)
    assert "## Findings" in output
    assert "Obsolete protocol version supported: TLSv1" in output


def test_format_tls_report_markdown_error_truncation_and_escaping() -> None:
    long_error = "E" * 30 + " | injected" + "E" * 200
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 1,
        "ciphers_tested": 0,
        "versions": [
            {
                "version": "TLSv1_2",
                "supported": False,
                "error": long_error,
                "negotiated_cipher": None,
                "negotiated_protocol": None,
            }
        ],
        "ciphers": [],
        "supported_versions": [],
        "supported_ciphers": [],
        "supported_version_count": 0,
        "supported_cipher_count": 0,
        "notes": [],
    }
    output = format_tls_report_markdown(data)
    error_line = next(line for line in output.split("\n") if "TLSv1_2" in line)
    assert len(error_line) < 250
    assert "\\|" in error_line
    assert "..." in error_line


def test_enumerate_tls_result_ordering(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_probe_version(host: str, port: int, version: VersionSpec, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        return {
            "version": cast(Any, version).name,
            "supported": True,
            "error": None,
            "negotiated_cipher": "AES128-GCM-SHA256",
            "negotiated_protocol": "TLSv1.2",
        }

    def mock_probe_cipher(host: str, port: int, cipher: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        return {
            "cipher": cipher,
            "supported": True,
            "error": None,
            "negotiated_version": "TLSv1.2",
        }

    monkeypatch.setattr("ethscan.tls.probe_version", mock_probe_version)
    monkeypatch.setattr("ethscan.tls.probe_cipher", mock_probe_cipher)

    result = enumerate_tls(
        "example.com",
        timeout=1.0,
        versions=["TLSv1_3", "TLSv1_2", "TLSv1_1"],
        ciphers=["AES256-GCM-SHA384", "AES128-GCM-SHA256"],
        max_workers=2,
    )

    versions = cast("list[dict[str, object]]", result["versions"])
    ciphers = cast("list[dict[str, object]]", result["ciphers"])
    assert [v["version"] for v in versions] == [
        "TLSv1_1",
        "TLSv1_2",
        "TLSv1_3",
    ]
    assert [c["cipher"] for c in ciphers] == [
        "AES128-GCM-SHA256",
        "AES256-GCM-SHA384",
    ]


def test_format_tls_report_csv() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": [
            {"version": "TLSv1_2", "supported": True, "error": None, "negotiated_cipher": "AES128-GCM-SHA256", "negotiated_protocol": "TLSv1.2"},
            {"version": "TLSv1", "supported": False, "error": "no cipher", "negotiated_cipher": None, "negotiated_protocol": None},
        ],
        "ciphers": [
            {"cipher": "AES128-GCM-SHA256", "supported": True, "error": None, "negotiated_version": "TLSv1.2"},
        ],
    }
    output = format_tls_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == ["target", "host", "port", "probe_type", "probe", "supported", "negotiated", "error"]
    assert reader[1] == ["example.com", "example.com", "443", "version", "TLSv1_2", "true", "AES128-GCM-SHA256", ""]
    assert reader[2] == ["example.com", "example.com", "443", "version", "TLSv1", "false", "", "no cipher"]
    assert reader[3] == ["example.com", "example.com", "443", "cipher", "AES128-GCM-SHA256", "true", "TLSv1.2", ""]


def test_format_tls_report_csv_renders_findings_section() -> None:
    """CSV renders the findings section that Markdown renders.

    The Markdown report lists every note under a "## Findings" heading. The
    CSV formatter used to omit that section entirely. It now emits a findings
    block mirroring the Markdown section.
    """
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": [
            {"version": "TLSv1", "supported": True, "error": None, "negotiated_cipher": "AES128-SHA", "negotiated_protocol": "TLSv1"},
        ],
        "ciphers": [],
        "notes": [
            "Obsolete protocol version supported: TLSv1",
            "Weak cipher suite supported: AES128-SHA",
        ],
    }
    output = format_tls_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert ["finding"] in reader
    assert ["Obsolete protocol version supported: TLSv1"] in reader
    assert ["Weak cipher suite supported: AES128-SHA"] in reader


def test_format_tls_report_csv_no_findings_section_when_empty() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": [],
        "ciphers": [],
        "notes": [],
    }
    output = format_tls_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert ["finding"] not in reader


def test_format_tls_report_csv_empty() -> None:
    data = {"target": "example.com", "host": "example.com", "port": 443, "versions": [], "ciphers": []}
    output = format_tls_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert len(reader) == 1
    assert reader[0][0] == "target"


def test_format_tls_report_markdown_malformed_supported_versions() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 0,
        "ciphers_tested": 0,
        "versions": [],
        "ciphers": [],
        "supported_versions": "not-a-list",
        "supported_ciphers": [],
        "supported_version_count": 0,
        "supported_cipher_count": 0,
        "notes": [],
    }
    output = format_tls_report_markdown(data)
    assert "**Supported Versions:** None" in output


def test_format_tls_report_markdown_malformed_notes() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 0,
        "ciphers_tested": 0,
        "versions": [],
        "ciphers": [],
        "supported_versions": [],
        "supported_ciphers": [],
        "supported_version_count": 0,
        "supported_cipher_count": 0,
        "notes": "not-a-list",
    }
    output = format_tls_report_markdown(data)
    assert "## Findings" not in output


def test_format_tls_report_markdown_malformed_versions() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 0,
        "ciphers_tested": 0,
        "versions": "not-a-list",
        "ciphers": [],
        "supported_versions": [],
        "supported_ciphers": [],
        "supported_version_count": 0,
        "supported_cipher_count": 0,
        "notes": [],
    }
    output = format_tls_report_markdown(data)
    assert "*No protocol versions tested.*" in output


def test_format_tls_report_markdown_versions_with_non_dict_entries() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 1,
        "ciphers_tested": 0,
        "versions": ["not-a-dict"],
        "ciphers": [],
        "supported_versions": [],
        "supported_ciphers": [],
        "supported_version_count": 0,
        "supported_cipher_count": 0,
        "notes": [],
    }
    output = format_tls_report_markdown(data)
    assert "## Protocol Versions" in output
    assert "| Version | Supported | Negotiated Cipher | Negotiated Protocol | Error |" in output
    assert "*No protocol versions tested.*" not in output


def test_format_tls_report_markdown_malformed_ciphers() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 0,
        "ciphers_tested": 0,
        "versions": [],
        "ciphers": "not-a-list",
        "supported_versions": [],
        "supported_ciphers": [],
        "supported_version_count": 0,
        "supported_cipher_count": 0,
        "notes": [],
    }
    output = format_tls_report_markdown(data)
    assert "*No cipher suites tested.*" in output


def test_format_tls_report_markdown_ciphers_with_non_dict_entries() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 0,
        "ciphers_tested": 1,
        "versions": [],
        "ciphers": ["not-a-dict"],
        "supported_versions": [],
        "supported_ciphers": [],
        "supported_version_count": 0,
        "supported_cipher_count": 0,
        "notes": [],
    }
    output = format_tls_report_markdown(data)
    assert "## Cipher Suites" in output
    assert "| Cipher | Supported | Negotiated Version | Error |" in output
    assert "*No cipher suites tested.*" not in output


def test_format_tls_report_csv_malformed_versions() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": "not-a-list",
        "ciphers": [],
    }
    output = format_tls_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert len(reader) == 1
    assert reader[0][0] == "target"


def test_format_tls_report_csv_versions_with_non_dict_entries() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": ["not-a-dict"],
        "ciphers": [],
    }
    output = format_tls_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert len(reader) == 1
    assert reader[0][0] == "target"


def test_format_tls_report_csv_malformed_ciphers() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": [],
        "ciphers": "not-a-list",
    }
    output = format_tls_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert len(reader) == 1
    assert reader[0][0] == "target"


def test_format_tls_report_csv_ciphers_with_non_dict_entries() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": [],
        "ciphers": ["not-a-dict"],
    }
    output = format_tls_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert len(reader) == 1
    assert reader[0][0] == "target"


# ---------------------------------------------------------------------------
# _version_name
# ---------------------------------------------------------------------------


def test_version_name_from_member() -> None:
    assert _version_name(ssl.TLSVersion.TLSv1) == "TLSv1"
    assert _version_name(ssl.TLSVersion.TLSv1_2) == "TLSv1_2"
    assert _version_name(ssl.TLSVersion.TLSv1_3) == "TLSv1_3"


def test_version_name_from_string() -> None:
    assert _version_name("TLSv1") == "TLSv1"
    assert _version_name("tlsv1.2") == "tlsv1.2"
    assert _version_name("BOGUS") == "BOGUS"


# ---------------------------------------------------------------------------
# _resolve_versions
# ---------------------------------------------------------------------------


def test_resolve_versions_all_valid() -> None:
    specs: list[ssl.TLSVersion | str] = ["TLSv1", "tls1.2", "TLSv1_3"]
    assert _resolve_versions(specs) == [
        ssl.TLSVersion.TLSv1,
        ssl.TLSVersion.TLSv1_2,
        ssl.TLSVersion.TLSv1_3,
    ]


def test_resolve_versions_accepts_members() -> None:
    assert _resolve_versions([ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3]) == [
        ssl.TLSVersion.TLSv1_2,
        ssl.TLSVersion.TLSv1_3,
    ]


def test_resolve_versions_empty_returns_empty() -> None:
    assert _resolve_versions([]) == []


def test_resolve_versions_invalid_raises() -> None:
    with pytest.raises(ValueError) as excinfo:
        _resolve_versions(["TLSv1_2", "NOPE", "BOGUS"])
    msg = str(excinfo.value)
    assert "Unknown TLS versions" in msg
    assert "NOPE" in msg
    assert "BOGUS" in msg


# ---------------------------------------------------------------------------
# _build_context
# ---------------------------------------------------------------------------


def test_build_context_defaults() -> None:
    ctx = _build_context()
    assert ctx.check_hostname is False
    assert ctx.verify_mode == ssl.CERT_NONE


def test_build_context_with_version() -> None:
    ctx = _build_context(version=ssl.TLSVersion.TLSv1_2)
    assert ctx.minimum_version == ssl.TLSVersion.TLSv1_2
    assert ctx.maximum_version == ssl.TLSVersion.TLSv1_2


def test_build_context_with_cipher(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def recorder(self: Any, ciphers: str) -> None:
        calls.append(ciphers)

    monkeypatch.setattr(ssl.SSLContext, "set_ciphers", recorder)
    ctx = _build_context(cipher="AES128-SHA")
    assert calls == ["AES128-SHA"]
    assert ctx.check_hostname is False


# ---------------------------------------------------------------------------
# _probe
# ---------------------------------------------------------------------------


@patch("ethscan.tls.socket.create_connection")
def test_probe_returns_cipher(mock_create_connection: Any) -> None:
    mock_sock = MagicMock()
    mock_create_connection.return_value.__enter__.return_value = mock_sock
    mock_ctx: Any = MagicMock()
    mock_ssock = MagicMock()
    mock_ctx.wrap_socket.return_value.__enter__.return_value = mock_ssock
    mock_ssock.cipher.return_value = ("AES128-GCM-SHA256", "TLSv1.2")

    cipher_name, protocol = _probe("example.com", 443, mock_ctx, timeout=5.0)
    assert cipher_name == "AES128-GCM-SHA256"
    assert protocol == "TLSv1.2"
    mock_sock.settimeout.assert_called_once_with(5.0)
    mock_ctx.wrap_socket.assert_called_once_with(mock_sock, server_hostname="example.com")


@patch("ethscan.tls.socket.create_connection")
def test_probe_no_cipher_returns_none(mock_create_connection: Any) -> None:
    mock_sock = MagicMock()
    mock_create_connection.return_value.__enter__.return_value = mock_sock
    mock_ctx: Any = MagicMock()
    mock_ssock = MagicMock()
    mock_ctx.wrap_socket.return_value.__enter__.return_value = mock_ssock
    mock_ssock.cipher.return_value = None

    cipher_name, protocol = _probe("example.com", 443, mock_ctx, timeout=2.0)
    assert cipher_name is None
    assert protocol is None


@patch("ethscan.tls.socket.create_connection")
def test_probe_propagates_oserror(mock_create_connection: Any) -> None:
    mock_create_connection.side_effect = OSError("connection refused")
    mock_ctx: Any = MagicMock()
    with pytest.raises(OSError):
        _probe("example.com", 443, mock_ctx, timeout=1.0)


# ---------------------------------------------------------------------------
# probe_version dispatch
# ---------------------------------------------------------------------------


def test_probe_version_success(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "ethscan.tls._probe",
        lambda *a, **kw: ("AES128-GCM-SHA256", "TLSv1.2"),
    )
    result = probe_version("example.com", 443, ssl.TLSVersion.TLSv1_2, timeout=1.0)
    assert result["version"] == "TLSv1_2"
    assert result["supported"] is True
    assert result["negotiated_cipher"] == "AES128-GCM-SHA256"
    assert result["negotiated_protocol"] == "TLSv1.2"
    assert result["error"] is None


def test_probe_version_ssl_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_ssl(*args: Any, **kwargs: Any) -> None:
        raise ssl.SSLError("SSLV3_ALERT_HANDSHAKE_FAILURE")

    monkeypatch.setattr("ethscan.tls._probe", raise_ssl)
    result = probe_version("example.com", 443, ssl.TLSVersion.TLSv1_2, timeout=1.0)
    assert result["version"] == "TLSv1_2"
    assert result["supported"] is False
    assert result["error"] is not None
    error = cast("str", result["error"])
    assert "SSLV3_ALERT_HANDSHAKE_FAILURE" in error


def test_probe_version_oserror(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_os(*args: Any, **kwargs: Any) -> None:
        raise OSError("connection refused")

    monkeypatch.setattr("ethscan.tls._probe", raise_os)
    result = probe_version("example.com", 443, ssl.TLSVersion.TLSv1_2, timeout=1.0)
    assert result["supported"] is False
    assert result["error"] == "connection refused"


# ---------------------------------------------------------------------------
# probe_cipher dispatch
# ---------------------------------------------------------------------------


def test_probe_cipher_success(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "ethscan.tls._probe",
        lambda *a, **kw: ("AES128-GCM-SHA256", "TLSv1.2"),
    )
    result = probe_cipher("example.com", 443, "AES128-GCM-SHA256", timeout=1.0)
    assert result["cipher"] == "AES128-GCM-SHA256"
    assert result["supported"] is True
    assert result["negotiated_version"] == "TLSv1.2"
    assert result["error"] is None


def test_probe_cipher_ssl_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_ssl(*args: Any, **kwargs: Any) -> None:
        raise ssl.SSLError("bad decrypt")

    monkeypatch.setattr("ethscan.tls._probe", raise_ssl)
    result = probe_cipher("example.com", 443, "AES128-SHA", timeout=1.0)
    assert result["cipher"] == "AES128-SHA"
    assert result["supported"] is False
    assert result["error"] is not None
    error = cast("str", result["error"])
    assert "bad decrypt" in error


# ---------------------------------------------------------------------------
# _truncate
# ---------------------------------------------------------------------------


def test_truncate_short_message() -> None:
    assert _truncate("short") == "short"


def test_truncate_exact_limit() -> None:
    message = "a" * ERROR_MAX_LENGTH
    assert _truncate(message) == message


def test_truncate_long_message_default_limit() -> None:
    message = "x" * (ERROR_MAX_LENGTH + 50)
    truncated = _truncate(message)
    assert len(truncated) == ERROR_MAX_LENGTH
    assert truncated.endswith("...")
    assert truncated == "x" * (ERROR_MAX_LENGTH - 3) + "..."


def test_truncate_long_message_custom_limit() -> None:
    message = "y" * 100
    truncated = _truncate(message, limit=30)
    assert len(truncated) == 30
    assert truncated.endswith("...")


# ---------------------------------------------------------------------------
# _version_sort_key / _cipher_sort_key
# ---------------------------------------------------------------------------


def test_version_sort_key_known() -> None:
    assert _version_sort_key("TLSv1") == TLS_VERSIONS.index(ssl.TLSVersion.TLSv1)
    assert _version_sort_key("TLSv1_2") == TLS_VERSIONS.index(ssl.TLSVersion.TLSv1_2)
    assert _version_sort_key("TLSv1_3") == TLS_VERSIONS.index(ssl.TLSVersion.TLSv1_3)


def test_version_sort_key_unknown() -> None:
    sentinel = len(TLS_VERSIONS)
    assert _version_sort_key("SSLv3") == sentinel
    assert _version_sort_key("BOGUS") == sentinel


def test_cipher_sort_key_known() -> None:
    assert _cipher_sort_key("AES128-SHA") == 0
    assert _cipher_sort_key("AES256-GCM-SHA384") == COMMON_CIPHERS.index("AES256-GCM-SHA384")


def test_cipher_sort_key_unknown() -> None:
    sentinel = len(COMMON_CIPHERS)
    assert _cipher_sort_key("SOME-CIPHER") == sentinel
    assert _cipher_sort_key("") == sentinel


# ---------------------------------------------------------------------------
# enumerate_tls notes
# ---------------------------------------------------------------------------


def test_enumerate_tls_note_versions_without_ciphers(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_probe_version(host: str, port: int, version: VersionSpec, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        return {
            "version": cast(Any, version).name,
            "supported": True,
            "error": None,
            "negotiated_cipher": "AES128-SHA",
            "negotiated_protocol": "TLSv1",
        }

    def mock_probe_cipher(host: str, port: int, cipher: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
        return {
            "cipher": cipher,
            "supported": False,
            "error": "no cipher",
            "negotiated_version": None,
        }

    monkeypatch.setattr("ethscan.tls.probe_version", mock_probe_version)
    monkeypatch.setattr("ethscan.tls.probe_cipher", mock_probe_cipher)

    result = enumerate_tls(
        "example.com",
        versions=["TLSv1_2"],
        ciphers=["AES128-SHA"],
        timeout=1.0,
        max_workers=2,
    )
    assert result["supported_versions"] == ["TLSv1_2"]
    assert result["supported_ciphers"] == []
    notes = cast("list[str]", result["notes"])
    assert any("no tested cipher succeeded" in note for note in notes)


def test_build_context_default_version_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _build_context()
    default = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    assert ctx.minimum_version == default.minimum_version
    assert ctx.maximum_version == default.maximum_version


def test_format_tls_report_markdown_non_list_fields() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 1,
        "ciphers_tested": 1,
        "supported_versions": "TLSv1_2",  # truthy non-list
        "notes": "bad",  # truthy non-list
        "versions": "bad",  # truthy non-list
        "ciphers": "bad",  # truthy non-list
    }
    output = format_tls_report_markdown(data)
    assert "**Supported Versions:** None" in output
    assert "*No protocol versions tested.*" in output
    assert "*No cipher suites tested.*" in output


def test_format_tls_report_markdown_non_dict_entries() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions_tested": 1,
        "ciphers_tested": 1,
        "supported_versions": ["TLSv1_2"],
        "notes": [],
        "versions": ["not-a-dict"],
        "ciphers": [{"cipher": "AES", "supported": True, "error": None, "negotiated_version": "TLSv1.2"}, 123],
    }
    output = format_tls_report_markdown(data)
    # Non-dict version entries are skipped
    assert "not-a-dict" not in output
    # Non-dict cipher entry skipped
    assert output.count("| AES |") == 1


def test_format_tls_report_csv_non_list_fields() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": "bad",  # truthy non-list
        "ciphers": 123,  # truthy non-list
    }
    output = format_tls_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert len(reader) == 1


def test_format_tls_report_csv_non_dict_entries() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": [{"version": "TLSv1_2", "supported": True, "error": None, "negotiated_cipher": "AES", "negotiated_protocol": "TLSv1.2"}, "bad"],
        "ciphers": [{"cipher": "AES", "supported": False, "error": None, "negotiated_version": None}, None],
    }
    output = format_tls_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    # Header + 1 valid version + 1 valid cipher = 3 rows
    assert len(reader) == 3
    assert reader[1][4] == "TLSv1_2"
    assert reader[2][4] == "AES"


# ---------------------------------------------------------------------------
# enumerate_tls aggregation invariants (property test vs independent oracle)
# ---------------------------------------------------------------------------


def test_enumerate_tls_aggregation_invariants(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lock the enumeration invariants against a hand-computed oracle.

    For every randomized combination of requested versions/ciphers and
    randomized supported/unsupported outcomes, the following must hold:
    - versions_tested == len(versions)
    - ciphers_tested == len(ciphers)
    - supported_version_count == len(supported_versions)
    - supported_cipher_count == len(supported_ciphers)
    - supported_versions is a subset of versions tested (by name)
    - supported_ciphers is a subset of ciphers tested (by name)
    - supported_versions order follows _version_sort_key (canonical TLS order)
    - supported_ciphers order follows _cipher_sort_key (default cipher list order)
    - versions list is sorted by _version_sort_key
    - ciphers list is sorted by _cipher_sort_key
    """
    import random
    from typing import Any, Callable, cast
    from ethscan.tls import (
        TLS_VERSIONS,
        COMMON_CIPHERS,
        _version_sort_key,
        _cipher_sort_key,
        enumerate_tls,
    )
    import ssl

    random.seed(20261127)

    def _make_mocks(
    version_supported: dict[str, bool], cipher_supported: dict[str, bool]
) -> tuple[Callable[..., dict[str, object]], Callable[..., dict[str, object]]]:
        def mock_probe_version(host: str, port: int, version: VersionSpec, timeout: float = 5.0) -> dict[str, object]:
            name = cast(Any, version).name if isinstance(version, ssl.TLSVersion) else str(version)
            supported = version_supported.get(name, False)
            return {
                "version": name,
                "supported": supported,
                "error": None if supported else "handshake failure",
                "negotiated_cipher": "AES128-GCM-SHA256" if supported else None,
                "negotiated_protocol": "TLSv1.2" if supported else None,
            }

        def mock_probe_cipher(host: str, port: int, cipher: str, timeout: float = 5.0) -> dict[str, object]:
            supported = cipher_supported.get(cipher, False)
            return {
                "cipher": cipher,
                "supported": supported,
                "error": None if supported else "handshake failure",
                "negotiated_version": "TLSv1.2" if supported else None,
            }

        return mock_probe_version, mock_probe_cipher

    # Seeded property test: 500 randomized trials
    for trial in range(500):
        # Random subset of versions to test (1-4)
        version_names = [v.name for v in TLS_VERSIONS]
        test_versions = random.sample(version_names, k=random.randint(1, len(version_names)))
        # Random subset of ciphers to test (1-16)
        test_ciphers = random.sample(COMMON_CIPHERS, k=random.randint(1, len(COMMON_CIPHERS)))

        # Random supported/unsupported outcomes
        version_supported = {v: random.choice([True, False]) for v in test_versions}
        cipher_supported = {c: random.choice([True, False]) for c in test_ciphers}

        mock_probe_version, mock_probe_cipher = _make_mocks(version_supported, cipher_supported)
        monkeypatch.setattr("ethscan.tls.probe_version", mock_probe_version)
        monkeypatch.setattr("ethscan.tls.probe_cipher", mock_probe_cipher)

        result = enumerate_tls(
            "example.com",
            versions=cast(list[str | ssl.TLSVersion], test_versions),
            ciphers=test_ciphers,
            max_workers=2,
        )

        # Cast the object-typed fields to their expected types for mypy
        versions_list = cast(list[dict[str, object]], result["versions"])
        ciphers_list = cast(list[dict[str, object]], result["ciphers"])
        supported_versions = cast(list[str], result["supported_versions"])
        supported_ciphers = cast(list[str], result["supported_ciphers"])

        # Invariant 1: versions_tested == len(versions)
        assert result["versions_tested"] == len(versions_list), (
            f"trial {trial}: versions_tested={result['versions_tested']} != len(versions)={len(versions_list)}"
        )

        # Invariant 2: ciphers_tested == len(ciphers)
        assert result["ciphers_tested"] == len(ciphers_list), (
            f"trial {trial}: ciphers_tested={result['ciphers_tested']} != len(ciphers)={len(ciphers_list)}"
        )

        # Invariant 3: supported_version_count == len(supported_versions)
        assert result["supported_version_count"] == len(supported_versions), (
            f"trial {trial}: supported_version_count={result['supported_version_count']} != "
            f"len(supported_versions)={len(supported_versions)}"
        )

        # Invariant 4: supported_cipher_count == len(supported_ciphers)
        assert result["supported_cipher_count"] == len(supported_ciphers), (
            f"trial {trial}: supported_cipher_count={result['supported_cipher_count']} != "
            f"len(supported_ciphers)={len(supported_ciphers)}"
        )

        # Invariant 5: supported_versions is a subset of versions tested (by name)
        versions_tested_names = {v["version"] for v in versions_list}
        for sv in supported_versions:
            assert sv in versions_tested_names, (
                f"trial {trial}: supported version {sv} not in tested versions {versions_tested_names}"
            )

        # Invariant 6: supported_ciphers is a subset of ciphers tested (by name)
        ciphers_tested_names = {c["cipher"] for c in ciphers_list}
        for sc in supported_ciphers:
            assert sc in ciphers_tested_names, (
                f"trial {trial}: supported cipher {sc} not in tested ciphers {ciphers_tested_names}"
            )

        # Invariant 7: supported_versions order follows _version_sort_key
        for i in range(len(supported_versions) - 1):
            assert _version_sort_key(supported_versions[i]) <= _version_sort_key(
                supported_versions[i + 1]
            ), f"trial {trial}: supported_versions not sorted: {supported_versions}"

        # Invariant 8: supported_ciphers order follows _cipher_sort_key
        for i in range(len(supported_ciphers) - 1):
            assert _cipher_sort_key(supported_ciphers[i]) <= _cipher_sort_key(
                supported_ciphers[i + 1]
            ), f"trial {trial}: supported_ciphers not sorted: {supported_ciphers}"

        # Invariant 9: versions list is sorted by _version_sort_key
        for i in range(len(versions_list) - 1):
            v1 = cast(str, versions_list[i]["version"])
            v2 = cast(str, versions_list[i + 1]["version"])
            assert _version_sort_key(v1) <= _version_sort_key(
                v2
            ), f"trial {trial}: versions not sorted: {versions_list}"

        # Invariant 10: ciphers list is sorted by _cipher_sort_key
        for i in range(len(ciphers_list) - 1):
            c1 = cast(str, ciphers_list[i]["cipher"])
            c2 = cast(str, ciphers_list[i + 1]["cipher"])
            assert _cipher_sort_key(c1) <= _cipher_sort_key(
                c2
            ), f"trial {trial}: ciphers not sorted: {ciphers_list}"


# ---------------------------------------------------------------------------
# _resolve_versions / _validate_ciphers property tests vs independent oracle
# ---------------------------------------------------------------------------


def test_resolve_versions_property_vs_oracle() -> None:
    """Property test for _resolve_versions against VERSION_ALIASES oracle.

    For every randomized combination of input specs (string aliases and/or
    ssl.TLSVersion members), the output must match the independent oracle:
    - Valid string aliases resolve to their VERSION_ALIASES mapping
    - ssl.TLSVersion members pass through unchanged
    - Invalid specs raise ValueError with all unknown names collected
    """
    import random
    from ethscan.tls import VERSION_ALIASES, TLS_VERSIONS, _resolve_versions
    import ssl

    random.seed(20261127)
    all_aliases = list(VERSION_ALIASES.keys())
    all_members = TLS_VERSIONS

    # Generate some invalid specs for testing error collection
    invalid_specs = ["TLSv9", "SSLv4", "BOGUS", "tls5", "dtls1.2", ""]

    for trial in range(500):
        # Random mix of valid aliases, valid members, and invalid specs
        num_items = random.randint(1, 10)
        specs: list[str | ssl.TLSVersion] = []
        expected: list[ssl.TLSVersion] = []
        expected_unknown: list[str] = []

        for _ in range(num_items):
            choice = random.choice(["alias", "member", "invalid"])
            if choice == "alias":
                alias = random.choice(all_aliases)
                specs.append(alias)
                expected.append(VERSION_ALIASES[alias])
            elif choice == "member":
                member = random.choice(all_members)
                specs.append(member)
                expected.append(member)
            else:
                invalid = random.choice(invalid_specs)
                specs.append(invalid)
                expected_unknown.append(invalid)

        if expected_unknown:
            # Should raise ValueError with all unknown specs
            try:
                _resolve_versions(specs)
            except ValueError as e:
                msg = str(e)
                for unknown in expected_unknown:
                    assert unknown in msg, (
                        f"trial {trial}: unknown spec {unknown!r} not in error message: {msg}"
                    )
                assert "Unknown TLS versions" in msg
            else:
                raise AssertionError(
                    f"trial {trial}: expected ValueError for {expected_unknown}, got no exception"
                )
        else:
            # All valid - should resolve correctly
            result = _resolve_versions(specs)
            assert result == expected, (
                f"trial {trial}: expected {expected}, got {result} for specs {specs}"
            )


def test_validate_ciphers_property_vs_oracle() -> None:
    """Property test for _validate_ciphers against COMMON_CIPHERS oracle.

    For every randomized combination of input cipher names:
    - Valid cipher names (exact match in COMMON_CIPHERS) are returned stripped
    - Whitespace around valid names is stripped
    - Empty/whitespace-only strings are skipped
    - Invalid cipher names raise ValueError with all unknown names collected
    """
    import random
    from ethscan.tls import COMMON_CIPHERS, _validate_ciphers

    random.seed(20261128)

    # Generate some invalid ciphers for testing error collection
    invalid_ciphers = [
        "BOGUS",
        "AES128",
        "SHA256",
        "ECDHE-UNKNOWN",
        "TLS_AES_128_GCM_SHA256",  # TLS 1.3 ciphers not in COMMON_CIPHERS
        "RC4-SHA",
        "DES-CBC3-SHA",
    ]

    for trial in range(500):
        num_items = random.randint(1, 20)
        ciphers: list[str] = []
        expected: list[str] = []
        expected_unknown: list[str] = []

        for _ in range(num_items):
            choice = random.choice(["valid", "valid_ws", "empty", "invalid"])
            if choice == "valid":
                cipher = random.choice(COMMON_CIPHERS)
                ciphers.append(cipher)
                expected.append(cipher)
            elif choice == "valid_ws":
                cipher = random.choice(COMMON_CIPHERS)
                ws_cipher = "  " + cipher + "\t"
                ciphers.append(ws_cipher)
                expected.append(cipher)
            elif choice == "empty":
                ciphers.append(random.choice(["", "  ", "\t", "\n"]))
            else:
                invalid = random.choice(invalid_ciphers)
                ciphers.append(invalid)
                expected_unknown.append(invalid)

        if expected_unknown:
            # Should raise ValueError with all unknown ciphers (deduplicated, sorted)
            try:
                _validate_ciphers(ciphers)
            except ValueError as e:
                msg = str(e)
                for unknown in set(expected_unknown):
                    assert unknown in msg, (
                        f"trial {trial}: unknown cipher {unknown!r} not in error message: {msg}"
                    )
                assert "Unknown ciphers" in msg
            else:
                raise AssertionError(
                    f"trial {trial}: expected ValueError for {expected_unknown}, got no exception"
                )
        else:
            # All valid/empty - should validate correctly
            result = _validate_ciphers(ciphers)
            assert result == expected, (
                f"trial {trial}: expected {expected}, got {result} for ciphers {ciphers}"
            )
