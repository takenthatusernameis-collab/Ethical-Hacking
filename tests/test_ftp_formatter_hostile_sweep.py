"""Permanent sweep test: hostile ftp formatter inputs are rendered, never raised.

Covers ``format_ftp_report_markdown``, ``format_ftp_report_csv`` and
``format_ftp_report_json`` against hostile top-level shapes and hostile
nested values in the key report sections (``findings``).
Every shape yields a string and never raises, and the JSON formatter always
emits parseable JSON.
"""
from __future__ import annotations

import json
from typing import Any, Callable, cast

import pytest

from ethscan.ftp import (
    format_ftp_report_csv,
    format_ftp_report_json,
    format_ftp_report_markdown,
)

FTP_FORMATTERS: list[Callable[[Any], str]] = [
    format_ftp_report_markdown,
    format_ftp_report_csv,
    format_ftp_report_json,
]

NON_MAPPING_TOP_LEVEL: list[object] = [None, 1, 0, True, "text", [1, 2], 3.14, b"bytes"]

HOSTILE_TOP_LEVEL_FIELDS: list[tuple[str, object]] = [
    ("target", "x"),
    ("target", None),
    ("target", []),
    ("host", "x"),
    ("host", None),
    ("host", []),
    ("port", "x"),
    ("port", None),
    ("port", []),
    ("port", 1.5),
    ("port", {}),
    ("connected", "x"),
    ("connected", None),
    ("connected", []),
    ("connected", 1),
    ("banner", "x"),
    ("banner", None),
    ("banner", []),
    ("welcome_message", "x"),
    ("welcome_message", None),
    ("welcome_message", []),
    ("anonymous_login", "x"),
    ("anonymous_login", None),
    ("anonymous_login", []),
    ("anonymous_login", 1),
    ("anonymous_login", {}),
    ("anonymous_message", "x"),
    ("anonymous_message", None),
    ("anonymous_message", []),
    ("check_anonymous", "x"),
    ("check_anonymous", None),
    ("check_anonymous", []),
    ("findings", "x"),
    ("findings", None),
    ("findings", {}),
    ("findings", 1),
    ("error", "x"),
    ("error", None),
    ("error", []),
    ("error", 1),
    ("error", {}),
]

HOSTILE_FINDINGS: list[object] = [
    None,
    1,
    "x",
    {},
    {"finding": None},
    {"finding": 1},
    {"finding": []},
    [None, 1, {}, "not-a-string", []],
]

HOSTILE_LIST: list[object] = [
    None,
    1,
    "x",
    {},
    [None, 1, {}, "not-a-string", []],
]

WELL_FORMED = {
    "target": "ftp.example.com",
    "host": "ftp.example.com",
    "port": 21,
    "connected": True,
    "banner": "220 (vsFTPd 3.0.3)",
    "welcome_message": "220 (vsFTPd 3.0.3)",
    "anonymous_login": False,
    "anonymous_message": "530 Login incorrect",
    "check_anonymous": True,
    "findings": [
        "FTP server version: 3.0.3",
    ],
    "error": None,
}

WELL_FORMED_ANONYMOUS_ALLOWED = {
    "target": "ftp.example.com",
    "host": "ftp.example.com",
    "port": 21,
    "connected": True,
    "banner": "220 ProFTPD 1.3.5 Server",
    "welcome_message": "220 ProFTPD 1.3.5 Server",
    "anonymous_login": True,
    "anonymous_message": "anonymous login successful",
    "check_anonymous": True,
    "findings": [
        "FTP server version: 1.3.5",
        "Old FTP server version detected (version 1.3.5; out of support, may lack security updates)",
    ],
    "error": None,
}

WELL_FORMED_ERROR = {
    "target": "ftp.example.com",
    "host": "ftp.example.com",
    "port": 21,
    "connected": False,
    "banner": None,
    "welcome_message": None,
    "anonymous_login": None,
    "anonymous_message": None,
    "check_anonymous": True,
    "findings": [],
    "error": "connection failed: timed out",
}


def _formatter_id(value: object) -> str:
    return getattr(value, "__name__", str(value))


@pytest.mark.parametrize("formatter", FTP_FORMATTERS, ids=_formatter_id)
@pytest.mark.parametrize("bad", NON_MAPPING_TOP_LEVEL)
def test_ftp_formatters_tolerate_non_mapping_top_level(
    formatter: Callable[[Any], str], bad: object
) -> None:
    output = formatter(cast(Any, bad))
    assert isinstance(output, str)
    if formatter is format_ftp_report_json:
        json.loads(output)


@pytest.mark.parametrize("formatter", FTP_FORMATTERS, ids=_formatter_id)
@pytest.mark.parametrize("field,val", HOSTILE_TOP_LEVEL_FIELDS)
def test_ftp_formatters_tolerate_hostile_top_level_fields(
    formatter: Callable[[Any], str], field: str, val: object
) -> None:
    output = formatter({field: val})
    assert isinstance(output, str)
    if formatter is format_ftp_report_json:
        json.loads(output)


@pytest.mark.parametrize("formatter", FTP_FORMATTERS, ids=_formatter_id)
@pytest.mark.parametrize("findings", HOSTILE_FINDINGS)
def test_ftp_formatters_tolerate_hostile_findings(
    formatter: Callable[[Any], str], findings: object
) -> None:
    output = formatter({"findings": findings})
    assert isinstance(output, str)
    if formatter is format_ftp_report_json:
        json.loads(output)


@pytest.mark.parametrize("formatter", FTP_FORMATTERS, ids=_formatter_id)
@pytest.mark.parametrize("field", ["findings"])
@pytest.mark.parametrize("lst", HOSTILE_LIST)
def test_ftp_formatters_tolerate_hostile_simple_lists(
    formatter: Callable[[Any], str], field: str, lst: object
) -> None:
    output = formatter({field: lst})
    assert isinstance(output, str)
    if formatter is format_ftp_report_json:
        json.loads(output)


@pytest.mark.parametrize("formatter", FTP_FORMATTERS, ids=_formatter_id)
def test_ftp_formatters_tolerate_hostile_combined(
    formatter: Callable[[Any], str],
) -> None:
    output = formatter(
        {
            "target": "x",
            "host": None,
            "port": "x",
            "connected": [],
            "banner": 1,
            "welcome_message": [],
            "anonymous_login": "x",
            "anonymous_message": {},
            "check_anonymous": 1,
            "findings": [
                None,
                {"finding": 1},
                "bad",
                1,
            ],
            "error": "bad error",
        }
    )
    assert isinstance(output, str)
    if formatter is format_ftp_report_json:
        json.loads(output)


@pytest.mark.parametrize("formatter", FTP_FORMATTERS, ids=_formatter_id)
def test_ftp_formatters_render_well_formed(
    formatter: Callable[[Any], str],
) -> None:
    output = formatter(cast(Any, WELL_FORMED))
    assert isinstance(output, str)
    if formatter is format_ftp_report_markdown:
        assert "# ethscan FTP Report" in output
        assert "**Target:** ftp.example.com" in output
        assert "**Host:** ftp.example.com" in output
        assert "**Port:** 21" in output
        assert "**Connected:** True" in output
        assert "**Banner:** 220 (vsFTPd 3.0.3)" in output
        assert "**Anonymous Login:** disallowed" in output
        assert "**Anonymous Message:** 530 Login incorrect" in output
        assert "## Findings" in output
        assert "- FTP server version: 3.0.3" in output
    elif formatter is format_ftp_report_csv:
        assert "target,host,port,banner,anonymous_login,anonymous_message,error" in output
        assert "ftp.example.com,ftp.example.com,21,220 (vsFTPd 3.0.3),false,530 Login incorrect," in output
    else:
        parsed = json.loads(output)
        assert parsed["target"] == "ftp.example.com"
        assert parsed["host"] == "ftp.example.com"
        assert parsed["port"] == 21
        assert parsed["connected"] is True
        assert parsed["banner"] == "220 (vsFTPd 3.0.3)"
        assert parsed["anonymous_login"] is False
        assert parsed["error"] is None
        assert parsed["findings"] == ["FTP server version: 3.0.3"]


@pytest.mark.parametrize("formatter", FTP_FORMATTERS, ids=_formatter_id)
def test_ftp_formatters_render_well_formed_anonymous_allowed(
    formatter: Callable[[Any], str],
) -> None:
    output = formatter(cast(Any, WELL_FORMED_ANONYMOUS_ALLOWED))
    assert isinstance(output, str)
    if formatter is format_ftp_report_markdown:
        assert "# ethscan FTP Report" in output
        assert "**Anonymous Login:** allowed" in output
        assert "**Anonymous Message:** anonymous login successful" in output
        assert "## Findings" in output
        assert "- FTP server version: 1.3.5" in output
        assert "Old FTP server version detected" in output
    elif formatter is format_ftp_report_csv:
        assert "target,host,port,banner,anonymous_login,anonymous_message,error" in output
        assert "ftp.example.com,ftp.example.com,21,220 ProFTPD 1.3.5 Server,true,anonymous login successful," in output
    else:
        parsed = json.loads(output)
        assert parsed["anonymous_login"] is True
        assert parsed["anonymous_message"] == "anonymous login successful"
        assert len(parsed["findings"]) == 2


@pytest.mark.parametrize("formatter", FTP_FORMATTERS, ids=_formatter_id)
def test_ftp_formatters_render_well_formed_error(
    formatter: Callable[[Any], str],
) -> None:
    output = formatter(cast(Any, WELL_FORMED_ERROR))
    assert isinstance(output, str)
    if formatter is format_ftp_report_markdown:
        assert "# ethscan FTP Report" in output
        assert "**Connected:** False" in output
        assert "- **Error:** connection failed: timed out" in output
    elif formatter is format_ftp_report_csv:
        assert "target,host,port,banner,anonymous_login,anonymous_message,error" in output
        assert "ftp.example.com,ftp.example.com,21,,,,connection failed: timed out" in output
    else:
        parsed = json.loads(output)
        assert parsed["connected"] is False
        assert parsed["error"] == "connection failed: timed out"
