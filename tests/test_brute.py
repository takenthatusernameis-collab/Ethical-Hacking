"""Tests for the ethscan brute module."""

import types
from pathlib import Path
from typing import Any, cast

import pytest

from ethscan.brute import (
    DEFAULT_FTP_PORT,
    DEFAULT_PROTOCOL,
    DEFAULT_SSH_PORT,
    DEFAULT_TIMEOUT,
    _attempt_ftp,
    _attempt_ssh,
    _normalize_host,
    format_brute_report_csv,
    format_brute_report_json,
    format_brute_report_markdown,
    load_wordlist,
    run_brute,
)


class _LoginFailed(Exception):
    """Test-only login failure raised by fake FTP/SSH doubles."""


def test_defaults() -> None:
    assert DEFAULT_PROTOCOL == "ftp"
    assert DEFAULT_FTP_PORT == 21
    assert DEFAULT_SSH_PORT == 22
    assert DEFAULT_TIMEOUT == 5.0


def test_normalize_host_bare() -> None:
    assert _normalize_host("ftp.example.com") == "ftp.example.com"
    assert _normalize_host("FTP.EXAMPLE.COM") == "ftp.example.com"


def test_normalize_host_url() -> None:
    assert _normalize_host("ftp://ftp.example.com/path") == "ftp.example.com"
    assert _normalize_host("ssh://user@ssh.example.com:2222/") == "ssh.example.com"


def test_normalize_host_rejects_empty_target() -> None:
    from ethscan.target import TargetSpecError

    for bad in ("", "   ", "https://"):
        try:
            _normalize_host(bad)
        except TargetSpecError as exc:
            assert "Could not parse host from target" in str(exc)
        else:
            raise AssertionError(f"Expected TargetSpecError for {bad!r}")


def test_load_wordlist(tmp_path: Path) -> None:
    wordlist = tmp_path / "users.txt"
    wordlist.write_text("# comment\nadmin\n\nroot\n")
    assert load_wordlist(str(wordlist)) == ["admin", "root"]


def test_attempt_ftp_success(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeFTP:
        def __init__(self) -> None:
            self.logged_in = False

        def connect(self, host: str, port: int, timeout: float | None = None) -> None:
            self.host = host
            self.port = port

        def login(self, username: str, password: str) -> str:
            if username == "admin" and password == "secret":
                self.logged_in = True
                return "230 Login successful"
            raise _LoginFailed("530 Login incorrect")

        def close(self) -> None:
            self.logged_in = False

    monkeypatch.setattr("ethscan.brute.FTP", _FakeFTP)

    result = _attempt_ftp("localhost", 21, "admin", "secret", 1.0)
    assert result["username"] == "admin"
    assert result["password"] == "secret"
    assert result["success"] is True
    assert result["error"] is None


def test_attempt_ftp_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeFTP:
        def connect(self, host: str, port: int, timeout: float | None = None) -> None:
            pass

        def login(self, username: str, password: str) -> str:
            raise _LoginFailed("530 Login incorrect")

        def close(self) -> None:
            pass

    monkeypatch.setattr("ethscan.brute.FTP", _FakeFTP)

    result = _attempt_ftp("localhost", 21, "admin", "wrong", 1.0)
    assert result["success"] is False
    assert "530 Login incorrect" in cast("str", result["error"])


def test_attempt_ftp_connect_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeFTP:
        def connect(self, host: str, port: int, timeout: float | None = None) -> None:
            raise ConnectionRefusedError("connection refused")

        def login(self, username: str, password: str) -> str:
            raise _LoginFailed("530 Login incorrect")

    monkeypatch.setattr("ethscan.brute.FTP", _FakeFTP)

    result = _attempt_ftp("localhost", 21, "admin", "secret", 1.0)
    assert result["success"] is False
    assert "connection refused" in cast("str", result["error"])


def test_attempt_ssh_without_paramiko(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.brute.PARAMIKO_AVAILABLE", False)

    result = _attempt_ssh("localhost", 22, "root", "secret", 1.0)
    assert result["success"] is False
    assert "paramiko is required" in cast("str", result["error"])


def test_attempt_ssh_with_paramiko(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeSSHClient:
        def __init__(self) -> None:
            self.closed = False

        def set_missing_host_key_policy(self, policy: Any) -> None:
            pass

        def connect(
            self,
            host: str,
            port: int | None = None,
            username: str | None = None,
            password: str | None = None,
            **kwargs: Any,
        ) -> None:
            if password != "secret":
                raise _LoginFailed("Authentication failed")

        def close(self) -> None:
            self.closed = True

    fake_paramiko = types.ModuleType("paramiko")
    cast(Any, fake_paramiko).SSHClient = _FakeSSHClient
    cast(Any, fake_paramiko).AutoAddPolicy = lambda: None

    monkeypatch.setattr("ethscan.brute.paramiko", fake_paramiko, raising=False)
    monkeypatch.setattr("ethscan.brute.PARAMIKO_AVAILABLE", True)

    result = _attempt_ssh("localhost", 22, "root", "secret", 1.0)
    assert result["success"] is True
    assert result["error"] is None


def test_attempt_ssh_with_paramiko_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeSSHClient:
        def set_missing_host_key_policy(self, policy: Any) -> None:
            pass

        def connect(
            self,
            host: str,
            port: int | None = None,
            username: str | None = None,
            password: str | None = None,
            **kwargs: Any,
        ) -> None:
            raise _LoginFailed("Authentication failed")

        def close(self) -> None:
            pass

    fake_paramiko = types.ModuleType("paramiko")
    cast(Any, fake_paramiko).SSHClient = _FakeSSHClient
    cast(Any, fake_paramiko).AutoAddPolicy = lambda: None

    monkeypatch.setattr("ethscan.brute.paramiko", fake_paramiko, raising=False)
    monkeypatch.setattr("ethscan.brute.PARAMIKO_AVAILABLE", True)

    result = _attempt_ssh("localhost", 22, "root", "wrong", 1.0)
    assert result["success"] is False
    assert "Authentication failed" in cast("str", result["error"])


def test_run_brute_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_attempt(host: str, port: int, username: str, password: str, timeout: float) -> dict[str, Any]:
        success = username == "admin" and password == "password"
        return {
            "username": username,
            "password": password,
            "success": success,
            "error": None if success else "530 Login incorrect",
        }

    monkeypatch.setattr("ethscan.brute._attempt_ftp", mock_attempt)

    result = run_brute(
        "ftp.example.com",
        protocol="ftp",
        usernames=["admin"],
        passwords=["password", "wrong"],
        timeout=1.0,
    )

    assert result["target"] == "ftp.example.com"
    assert result["host"] == "ftp.example.com"
    assert result["protocol"] == "ftp"
    assert result["port"] == DEFAULT_FTP_PORT
    assert result["usernames_tested"] == 1
    assert result["passwords_tested"] == 2
    assert result["attempts"] == 2
    assert result["successful_count"] == 1
    successful = cast("list[dict[str, object]]", result["successful"])
    assert successful[0]["username"] == "admin"
    assert successful[0]["password"] == "password"
    assert len(cast("list[dict[str, object]]", result["results"])) == 2


def test_run_brute_ssh_default_port(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_attempt(host: str, port: int, username: str, password: str, timeout: float) -> dict[str, Any]:
        return {
            "username": username,
            "password": password,
            "success": False,
            "error": "Authentication failed",
        }

    monkeypatch.setattr("ethscan.brute._attempt_ssh", mock_attempt)

    result = run_brute(
        "ssh.example.com",
        protocol="ssh",
        usernames=["root"],
        passwords=["wrong"],
        timeout=1.0,
    )

    assert result["protocol"] == "ssh"
    assert result["port"] == DEFAULT_SSH_PORT
    assert result["attempts"] == 1
    assert result["successful_count"] == 0


def test_run_brute_custom_port(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_attempt(host: str, port: int, username: str, password: str, timeout: float) -> dict[str, Any]:
        return {
            "username": username,
            "password": password,
            "success": False,
            "error": None,
        }

    monkeypatch.setattr("ethscan.brute._attempt_ftp", mock_attempt)

    result = run_brute(
        "ftp.example.com",
        protocol="ftp",
        usernames=["admin"],
        passwords=["password"],
        port=2121,
        timeout=1.0,
    )

    assert result["port"] == 2121


def test_run_brute_invalid_max_workers_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_attempt(host: str, port: int, username: str, password: str, timeout: float) -> dict[str, Any]:
        return {
            "username": username,
            "password": password,
            "success": False,
            "error": None,
        }

    monkeypatch.setattr("ethscan.brute._attempt_ftp", mock_attempt)

    # Non-integer max_workers should fall back to DEFAULT_WORKERS
    result = run_brute(
        "ftp.example.com",
        protocol="ftp",
        usernames=["admin"],
        passwords=["password", "wrong"],
        timeout=1.0,
        max_workers="not-an-int",  # type: ignore[arg-type]
    )
    # Should not crash, should fall back to DEFAULT_WORKERS (10)
    assert result["attempts"] == 2

    # None max_workers should fall back
    result = run_brute(
        "ftp.example.com",
        protocol="ftp",
        usernames=["admin"],
        passwords=["password", "wrong"],
        timeout=1.0,
        max_workers=None,  # type: ignore[arg-type]
    )
    assert result["attempts"] == 2

    # Float that overflows int
    result = run_brute(
        "ftp.example.com",
        protocol="ftp",
        usernames=["admin"],
        passwords=["password", "wrong"],
        timeout=1.0,
        max_workers=1e100,  # type: ignore[arg-type]
    )
    assert result["attempts"] == 2


def test_run_brute_unknown_protocol() -> None:
    with pytest.raises(ValueError):
        run_brute("example.com", protocol="smtp")


def test_run_brute_target_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_attempt(host: str, port: int, username: str, password: str, timeout: float) -> dict[str, Any]:
        return {
            "username": username,
            "password": password,
            "success": False,
            "error": None,
        }

    monkeypatch.setattr("ethscan.brute._attempt_ftp", mock_attempt)

    result = run_brute(
        "ftp://FTP.Example.com/path",
        protocol="ftp",
        usernames=["admin"],
        passwords=["password"],
        timeout=1.0,
    )

    assert result["host"] == "ftp.example.com"


def test_format_brute_report_json() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "protocol": "ftp",
        "port": 21,
        "timeout": 5.0,
        "usernames_tested": 1,
        "passwords_tested": 1,
        "attempts": 1,
        "successful_count": 1,
        "successful": [
            {
                "username": "admin",
                "password": "secret",
                "success": True,
                "error": None,
            }
        ],
        "results": [
            {
                "username": "admin",
                "password": "secret",
                "success": True,
                "error": None,
            }
        ],
    }
    output = format_brute_report_json(data)
    assert "ftp.example.com" in output
    assert "admin" in output
    assert "secret" in output
    assert '"success": true' in output


def test_format_brute_report_json_error() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "protocol": "ftp",
        "port": 21,
        "timeout": 5.0,
        "usernames_tested": 1,
        "passwords_tested": 1,
        "attempts": 1,
        "successful_count": 0,
        "successful": [],
        "results": [
            {
                "username": "admin",
                "password": "wrong",
                "success": False,
                "error": "connection refused",
            }
        ],
    }
    output = format_brute_report_json(data)
    assert "connection refused" in output


def test_format_brute_report_markdown() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "protocol": "ftp",
        "port": 21,
        "timeout": 5.0,
        "usernames_tested": 1,
        "passwords_tested": 2,
        "attempts": 2,
        "successful_count": 1,
        "successful": [
            {
                "username": "admin",
                "password": "secret",
                "success": True,
                "error": None,
            }
        ],
        "results": [
            {
                "username": "admin",
                "password": "secret",
                "success": True,
                "error": None,
            },
            {
                "username": "admin",
                "password": "wrong",
                "success": False,
                "error": "530 Login incorrect",
            },
        ],
    }
    output = format_brute_report_markdown(data)
    assert "# ethscan Brute Force Report" in output
    assert "ftp.example.com" in output
    assert "**Protocol:** ftp" in output
    assert "**Port:** 21" in output
    assert "**Attempts:** 2" in output
    assert "**Successful Logins:** 1" in output
    assert "## Successful Logins" in output
    assert "| admin | secret |" in output
    assert "## All Attempts" in output
    assert "530 Login incorrect" in output


def test_format_brute_report_markdown_no_success() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "protocol": "ftp",
        "port": 21,
        "timeout": 5.0,
        "usernames_tested": 1,
        "passwords_tested": 1,
        "attempts": 1,
        "successful_count": 0,
        "successful": [],
        "results": [
            {
                "username": "admin",
                "password": "wrong",
                "success": False,
                "error": "connection refused",
            }
        ],
    }
    output = format_brute_report_markdown(data)
    assert "*No successful logins.*" in output
    assert "connection refused" in output


def test_format_brute_report_csv_basic() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "protocol": "ftp",
        "port": 21,
        "timeout": 5.0,
        "usernames_tested": 1,
        "passwords_tested": 2,
        "attempts": 2,
        "successful_count": 1,
        "successful": [
            {
                "username": "admin",
                "password": "secret",
                "success": True,
                "error": None,
            }
        ],
        "results": [
            {
                "username": "admin",
                "password": "secret",
                "success": True,
                "error": None,
            },
            {
                "username": "admin",
                "password": "wrong",
                "success": False,
                "error": "530 Login incorrect",
            },
        ],
    }
    output = format_brute_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "username,password,success,error"
    assert "admin,secret,true," in lines[1]
    assert "admin,wrong,false,530 Login incorrect" in lines[2]


def test_format_brute_report_csv_empty() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "protocol": "ftp",
        "port": 21,
        "timeout": 5.0,
        "usernames_tested": 0,
        "passwords_tested": 0,
        "attempts": 0,
        "successful_count": 0,
        "successful": [],
        "results": [],
    }
    output = format_brute_report_csv(data)
    assert output == "username,password,success,error"


def test_format_brute_report_csv_pipe_escaping() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "protocol": "ftp",
        "port": 21,
        "timeout": 5.0,
        "usernames_tested": 1,
        "passwords_tested": 1,
        "attempts": 1,
        "successful_count": 0,
        "successful": [],
        "results": [
            {
                "username": "ad|min",
                "password": "pass,word",
                "success": False,
                "error": "530 \"Login incorrect\"",
            }
        ],
    }
    output = format_brute_report_csv(data)
    lines = output.splitlines()
    # CSV writer quotes fields containing commas and double-quotes
    assert lines[1] == 'ad|min,"pass,word",false,"530 ""Login incorrect"""'

def test_paramiko_import_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that PARAMIKO_AVAILABLE is False when paramiko cannot be imported."""
    import sys
    from importlib import reload

    # Simulate paramiko not being importable
    original = sys.modules.get("paramiko")
    monkeypatch.setitem(sys.modules, "paramiko", None)
    sys.modules.pop("ethscan.brute", None)

    try:
        import ethscan.brute as brute  # noqa: PLR0402 - reload() needs the module object
        reload(brute)
        assert brute.PARAMIKO_AVAILABLE is False
    finally:
        # Restore original state
        if original is not None:
            sys.modules["paramiko"] = original
        else:
            sys.modules.pop("paramiko", None)
        sys.modules.pop("ethscan.brute", None)
        import ethscan.brute  # noqa: F401 - restore module cache


def test_paramiko_import_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that PARAMIKO_AVAILABLE is True when paramiko is importable."""
    import sys
    from importlib import reload

    # Simulate paramiko being importable
    fake_paramiko = type(sys)("paramiko")
    original = sys.modules.get("paramiko")
    monkeypatch.setitem(sys.modules, "paramiko", fake_paramiko)
    sys.modules.pop("ethscan.brute", None)

    try:
        import ethscan.brute as brute  # noqa: PLR0402 - reload() needs the module object
        reload(brute)
        assert brute.PARAMIKO_AVAILABLE is True
        assert brute.paramiko is fake_paramiko
    finally:
        if original is not None:
            sys.modules["paramiko"] = original
        else:
            sys.modules.pop("paramiko", None)
        sys.modules.pop("ethscan.brute", None)
        import ethscan.brute  # noqa: F401 - restore module cache


def test_format_brute_report_json_non_dict() -> None:
    """Test format_brute_report_json handles non-dict input."""
    output = format_brute_report_json("not a dict")
    assert '"not a dict"' in output


def test_format_brute_report_markdown_non_dict() -> None:
    """Test format_brute_report_markdown handles non-dict input."""
    output = format_brute_report_markdown("not a dict")
    assert "# ethscan Brute Force Report" in output
    assert "**Target:**" in output


def test_format_brute_report_csv_non_dict() -> None:
    """Test format_brute_report_csv handles non-dict input."""
    output = format_brute_report_csv("not a dict")
    assert output == "username,password,success,error"


def test_format_brute_report_csv_non_dict_results() -> None:
    """Test format_brute_report_csv handles non-dict results list items."""
    data = {
        "results": [
            {"username": "admin", "password": "secret", "success": True, "error": None},
            "not a dict",
            123,
        ]
    }
    output = format_brute_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "username,password,success,error"
    assert "admin,secret,true," in lines[1]


def test_format_brute_report_markdown_non_dict_successful() -> None:
    """Test format_brute_report_markdown handles non-dict successful list items."""
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "protocol": "ftp",
        "port": 21,
        "attempts": 1,
        "successful_count": 1,
        "successful": [
            {"username": "admin", "password": "secret", "success": True, "error": None},
            "not a dict",
        ],
        "results": [],
    }
    output = format_brute_report_markdown(data)
    assert "# ethscan Brute Force Report" in output
    assert "| admin | secret |" in output


def test_format_brute_report_markdown_non_dict_results() -> None:
    """Test format_brute_report_markdown handles non-dict results list items."""
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "protocol": "ftp",
        "port": 21,
        "attempts": 1,
        "successful_count": 0,
        "successful": [],
        "results": [
            {"username": "admin", "password": "secret", "success": True, "error": None},
            "not a dict",
        ],
    }
    output = format_brute_report_markdown(data)
    assert "# ethscan Brute Force Report" in output
    assert "## All Attempts" in output
