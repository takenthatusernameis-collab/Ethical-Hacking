"""Regression tests for deferred values under ``config --validate``.

``--ports`` and the CIDR options are plain strings, so Click cannot validate
them at parse time; the command bodies check them later. ``config --validate``
must apply those same checks and exit 1, otherwise it reports a config that
its own command refuses with exit 2 as valid.
"""

from pathlib import Path
from typing import Any

import click
import pytest
from click.testing import CliRunner, Result

from ethscan import cli


def _prepare(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str) -> Path:
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(body)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", "")
    return cfg


def _validate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str) -> Result:
    cfg = _prepare(monkeypatch, tmp_path, body)
    return CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg), "--validate", "--format", "json"],
    )


def _run_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str, *args: str
) -> Result:
    cfg = _prepare(monkeypatch, tmp_path, body)
    return CliRunner().invoke(cli.cli, ["--config", str(cfg), *args])


INVALID_CASES = [
    pytest.param(
        "commands:\n  scan:\n    ports: notaport\n",
        "ports",
        "scan",
        "Invalid port number 'notaport'",
        id="scan-ports",
    ),
    pytest.param(
        'commands:\n  scan:\n    ports: ""\n',
        "ports",
        "scan",
        "Empty port token",
        id="scan-empty-ports",
    ),
    pytest.param(
        "commands:\n  report:\n    ports: notaport\n",
        "ports",
        "report",
        "Invalid port number 'notaport'",
        id="report-ports",
    ),
    pytest.param(
        'commands:\n  report:\n    ports: ""\n',
        "ports",
        "report",
        "Empty port token",
        id="report-empty-ports",
    ),
    pytest.param(
        "commands:\n  service:\n    ports: notaport\n",
        "ports",
        "service",
        "Invalid port number 'notaport'",
        id="service-ports",
    ),
    pytest.param(
        "commands:\n  vuln:\n    ports: notaport\n",
        "ports",
        "vuln",
        "Invalid port number 'notaport'",
        id="vuln-ports",
    ),
    pytest.param(
        "commands:\n  cve:\n    ports: notaport\n",
        "ports",
        "cve",
        "Invalid port number 'notaport'",
        id="cve-ports",
    ),
    pytest.param(
        "commands:\n  osdetect:\n    ports: notaport\n",
        "ports",
        "osdetect",
        "Invalid port number 'notaport'",
        id="osdetect-ports",
    ),
    pytest.param(
        "commands:\n  cidr:\n    cidr: notacidr\n",
        "cidr",
        "cidr",
        "does not appear to be an IPv4 or IPv6 network",
        id="cidr-value",
    ),
    pytest.param(
        "commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    diff: notacidr\n",
        "diff",
        "cidr",
        "does not appear to be an IPv4 or IPv6 network",
        id="cidr-diff",
    ),
    pytest.param(
        'commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    diff: ""\n',
        "diff",
        "cidr",
        "Empty CIDR value",
        id="cidr-empty-diff",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: notacidr\n",
        "cidrs_option",
        "radix",
        "does not appear to be an IPv4 or IPv6 network",
        id="radix-cidrs",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: 10.0.0.0/8\n    diff_option: notacidr\n",
        "diff_option",
        "radix",
        "does not appear to be an IPv4 or IPv6 network",
        id="radix-diff",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: 10.0.0.0/8,2001:db8::/32\n",
        "cidrs_option",
        "radix",
        "Cannot mix IPv4 and IPv6",
        id="radix-mixed-family",
    ),
    pytest.param(
        "commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    contains: bogus\n",
        "contains",
        "cidr",
        "does not appear to be an IPv4 or IPv6 address",
        id="cidr-contains-invalid",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: 10.0.0.0/8\n    contains: bogus\n",
        "contains",
        "radix",
        "does not appear to be an IPv4 or IPv6 address",
        id="radix-contains-invalid",
    ),
    pytest.param(
        'commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    contains: ""\n',
        "contains",
        "cidr",
        "does not appear to be an IPv4 or IPv6 address",
        id="cidr-contains-empty",
    ),
]


@pytest.mark.parametrize("body,option,command,detail", INVALID_CASES)
def test_validate_flags_deferred_invalid_values(
    body: str,
    option: str,
    command: str,
    detail: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 1, result.output
    assert f"Invalid value for '{option}' for command '{command}'" in result.output
    assert detail in result.output


VALID_CASES = [
    pytest.param(
        "commands:\n  scan:\n    ports: 80,443,8000-9000\n", id="scan-ports-list"
    ),
    pytest.param("commands:\n  scan:\n    ports: common\n", id="scan-ports-common"),
    pytest.param("commands:\n  scan:\n    ports: all\n", id="scan-ports-all"),
    pytest.param("commands:\n  scan:\n    timeout: 5.0\n", id="scan-timeout"),
    pytest.param('commands:\n  service:\n    ports: ""\n', id="service-empty-ports"),
    pytest.param('commands:\n  vuln:\n    ports: ""\n', id="vuln-empty-ports"),
    pytest.param('commands:\n  cve:\n    ports: ""\n', id="cve-empty-ports"),
    pytest.param('commands:\n  osdetect:\n    ports: ""\n', id="osdetect-empty-ports"),
    pytest.param(
        "commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    diff: 10.0.0.0/24\n",
        id="cidr-valid",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: 10.0.0.0/8,192.168.1.0/24\n"
        "    diff_option: 10.0.0.0/24\n",
        id="radix-valid",
    ),
    pytest.param(
        'commands:\n  radix:\n    cidrs_option: 10.0.0.0/8\n    diff_option: ""\n',
        id="radix-empty-diff",
    ),
    pytest.param(
        "commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    contains: 10.0.0.1\n",
        id="cidr-contains-valid",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: 10.0.0.0/8\n    contains: 2001:db8::1\n",
        id="radix-contains-valid-ipv6",
    ),
    pytest.param(
        "commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    contains:\n",
        id="cidr-contains-null",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: 10.0.0.0/8\n    contains:\n",
        id="radix-contains-null",
    ),
]


@pytest.mark.parametrize("body", VALID_CASES)
def test_validate_accepts_valid_deferred_values(
    body: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 0, result.output


def test_validate_accepts_radix_empty_option_with_cidr_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cidrs = tmp_path / "cidrs.txt"
    cidrs.write_text("10.0.0.0/8\n")
    body = (
        'commands:\n  radix:\n    cidrs_option: ""\n    cidr_file: ' + str(cidrs) + "\n"
    )
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 0, result.output


def test_validate_does_not_flag_validate_command_ports(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    body = "commands:\n  validate:\n    ports: notaport\n"
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize(
    "body,args",
    [
        pytest.param(
            "commands:\n  scan:\n    ports: notaport\n",
            ("scan", "--target", "127.0.0.1"),
            id="scan-ports",
        ),
        pytest.param(
            "commands:\n  cidr:\n    cidr: notacidr\n",
            ("cidr",),
            id="cidr-value",
        ),
        pytest.param(
            "commands:\n  radix:\n    cidrs_option: notacidr\n",
            ("radix",),
            id="radix-cidrs",
        ),
        pytest.param(
            "commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    contains: bogus\n",
            ("cidr",),
            id="cidr-contains",
        ),
        pytest.param(
            "commands:\n  radix:\n    cidrs_option: 10.0.0.0/8\n    contains: bogus\n",
            ("radix",),
            id="radix-contains",
        ),
    ],
)
def test_validate_exit_matches_command_rejection(
    body: str,
    args: tuple[str, ...],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    validate = _validate(monkeypatch, tmp_path, body)
    assert validate.exit_code == 1, validate.output
    command = _run_command(monkeypatch, tmp_path, body, *args)
    assert command.exit_code == 2, command.output


NULL_CONTAINS_PARITY_CASES = [
    pytest.param(
        "commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    contains:\n",
        "cidr",
        id="cidr-contains-null",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: 10.0.0.0/8\n    contains:\n",
        "radix",
        id="radix-contains-null",
    ),
]


@pytest.mark.parametrize("body,command", NULL_CONTAINS_PARITY_CASES)
def test_null_contains_validate_and_command_both_accept(
    body: str,
    command: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    validate = _validate(monkeypatch, tmp_path, body)
    assert validate.exit_code == 0, validate.output
    result = _run_command(monkeypatch, tmp_path, body, command)
    assert result.exit_code == 0, result.output


EXTENSION_INVALID_CASES = [
    pytest.param(
        'commands:\n  web:\n    checks: "bogus"\n',
        "checks",
        "web",
        ("web", "--target", "127.0.0.1"),
        "Unknown checks: bogus",
        id="web-checks-unknown",
    ),
    pytest.param(
        'commands:\n  web:\n    checks: ""\n',
        "checks",
        "web",
        ("web", "--target", "127.0.0.1"),
        "At least one check is required",
        id="web-checks-empty",
    ),
    pytest.param(
        'commands:\n  dns:\n    record_types: "bogus"\n',
        "record_types",
        "dns",
        ("dns", "--target", "127.0.0.1"),
        "Unknown record types: BOGUS",
        id="dns-record-types-unknown",
    ),
    pytest.param(
        'commands:\n  resolve:\n    record_types: "bogus"\n',
        "record_types",
        "resolve",
        ("resolve", "--target", "127.0.0.1"),
        "Unknown record types: BOGUS",
        id="resolve-record-types-unknown",
    ),
    pytest.param(
        'commands:\n  recon:\n    dns_record_types: "bogus"\n',
        "dns_record_types",
        "recon",
        ("recon", "--target", "127.0.0.1"),
        "Unknown record types: BOGUS",
        id="recon-dns-record-types-unknown",
    ),
    pytest.param(
        'commands:\n  recon:\n    modules: "bogus"\n',
        "modules",
        "recon",
        ("recon", "--target", "127.0.0.1"),
        "Unknown modules: bogus",
        id="recon-modules-unknown",
    ),
    pytest.param(
        'commands:\n  redis:\n    probes: "bogus"\n',
        "probes",
        "redis",
        ("redis", "--target", "127.0.0.1"),
        "Unknown probes: bogus",
        id="redis-probes-unknown",
    ),
    pytest.param(
        'commands:\n  mssql:\n    probes: "bogus"\n',
        "probes",
        "mssql",
        ("mssql", "--target", "127.0.0.1"),
        "Unknown probes: bogus",
        id="mssql-probes-unknown",
    ),
    pytest.param(
        'commands:\n  oracle:\n    probes: "bogus"\n',
        "probes",
        "oracle",
        ("oracle", "--target", "127.0.0.1"),
        "Unknown probes: bogus",
        id="oracle-probes-unknown",
    ),
    pytest.param(
        'commands:\n  tls:\n    versions: "bogus"\n',
        "versions",
        "tls",
        ("tls", "--target", "127.0.0.1"),
        "Unknown TLS versions: bogus",
        id="tls-versions-unknown",
    ),
    pytest.param(
        'commands:\n  tls:\n    cipher_option: "bogus"\n',
        "cipher_option",
        "tls",
        ("tls", "--target", "127.0.0.1"),
        "Unknown ciphers: bogus",
        id="tls-ciphers-unknown",
    ),
    pytest.param(
        'commands:\n  dnsbrute:\n    nameservers_option: "bad_host"\n',
        "nameservers_option",
        "dnsbrute",
        ("dnsbrute", "--target", "127.0.0.1"),
        "not a valid WHOIS server hostname",
        id="dnsbrute-nameservers-invalid",
    ),
    pytest.param(
        'commands:\n  s3:\n    region: "bogus"\n',
        "region",
        "s3",
        ("s3", "--target", "127.0.0.1"),
        "is not a known AWS region",
        id="s3-region-unknown",
    ),
    pytest.param(
        'commands:\n  whois:\n    server: "bad_host"\n',
        "server",
        "whois",
        ("whois", "--target", "127.0.0.1"),
        "not a valid WHOIS server hostname",
        id="whois-server-invalid-host",
    ),
    pytest.param(
        'commands:\n  whois:\n    server: ""\n',
        "server",
        "whois",
        ("whois", "--target", "127.0.0.1"),
        "not a valid WHOIS server hostname",
        id="whois-server-empty",
    ),
    pytest.param(
        'commands:\n  recon:\n    whois_server: "bad_host"\n',
        "whois_server",
        "recon",
        ("recon", "--target", "127.0.0.1"),
        "not a valid WHOIS server hostname",
        id="recon-whois-server-invalid-host",
    ),
    pytest.param(
        'commands:\n  recon:\n    whois_server: ""\n',
        "whois_server",
        "recon",
        ("recon", "--target", "127.0.0.1"),
        "not a valid WHOIS server hostname",
        id="recon-whois-server-empty",
    ),
    pytest.param(
        'commands:\n  recon:\n    dns_server: "bogus"\n',
        "dns_server",
        "recon",
        ("recon", "--target", "127.0.0.1"),
        "not a valid IP address or https:// resolver URL",
        id="recon-dns-server-invalid",
    ),
    pytest.param(
        'commands:\n  recon:\n    resolver: "bogus"\n',
        "resolver",
        "recon",
        ("recon", "--target", "127.0.0.1"),
        "not a valid IP address or https:// resolver URL",
        id="recon-resolver-invalid",
    ),
    pytest.param(
        'commands:\n  dns:\n    server: "bogus"\n',
        "server",
        "dns",
        ("dns", "--target", "127.0.0.1"),
        "not a valid IP address or https:// resolver URL",
        id="dns-server-invalid",
    ),
    pytest.param(
        'commands:\n  resolve:\n    server: "bogus"\n',
        "server",
        "resolve",
        ("resolve", "--target", "127.0.0.1"),
        "not a valid IP address or https:// resolver URL",
        id="resolve-server-invalid",
    ),
    pytest.param(
        'commands:\n  dnssec:\n    server: "bogus"\n',
        "server",
        "dnssec",
        ("dnssec", "--target", "127.0.0.1"),
        "not a valid IP address or https:// resolver URL",
        id="dnssec-server-invalid",
    ),
    pytest.param(
        'commands:\n  dnsbrute:\n    resolver: "bogus"\n',
        "resolver",
        "dnsbrute",
        ("dnsbrute", "--target", "127.0.0.1"),
        "not a valid IP address or https:// resolver URL",
        id="dnsbrute-resolver-invalid",
    ),
    pytest.param(
        'commands:\n  subdomains:\n    resolver: "bogus"\n',
        "resolver",
        "subdomains",
        ("subdomains", "--target", "127.0.0.1"),
        "not a valid IP address or https:// resolver URL",
        id="subdomains-resolver-invalid",
    ),
    pytest.param(
        'commands:\n  subtake:\n    resolver: "bogus"\n',
        "resolver",
        "subtake",
        ("subtake", "--target", "127.0.0.1"),
        "not a valid IP address or https:// resolver URL",
        id="subtake-resolver-invalid",
    ),
    pytest.param(
        'commands:\n  recon:\n    geo_api_url: "bogus"\n',
        "geo_api_url",
        "recon",
        ("recon", "--target", "127.0.0.1"),
        "not a valid http/https URL",
        id="recon-geo-api-url-invalid",
    ),
    pytest.param(
        'commands:\n  cert:\n    api_url: "bogus"\n',
        "api_url",
        "cert",
        ("cert", "--target", "127.0.0.1"),
        "not a valid http/https URL",
        id="cert-api-url-invalid",
    ),
    pytest.param(
        'commands:\n  cve:\n    api_url: "bogus"\n',
        "api_url",
        "cve",
        ("cve", "--target", "127.0.0.1"),
        "not a valid http/https URL",
        id="cve-api-url-invalid",
    ),
    pytest.param(
        'commands:\n  mac:\n    api_url: "bogus"\n',
        "api_url",
        "mac",
        ("mac", "--target", "127.0.0.1"),
        "not a valid http/https URL",
        id="mac-api-url-invalid",
    ),
    pytest.param(
        'commands:\n  geo:\n    api_url: "bogus"\n',
        "api_url",
        "geo",
        ("geo", "--target", "127.0.0.1"),
        "not a valid http/https URL",
        id="geo-api-url-invalid",
    ),
    pytest.param(
        "commands:\n  hash:\n    iterations: 10\n",
        "iterations",
        "hash",
        ("hash",),
        "--iterations requires --salt to be supplied.",
        id="hash-iterations-no-salt",
    ),
    pytest.param(
        "commands:\n  hash:\n    iterations: 10\n    salt: \"\"\n",
        "iterations",
        "hash",
        ("hash",),
        "--iterations requires --salt to be supplied.",
        id="hash-iterations-empty-salt",
    ),
]


@pytest.mark.parametrize(
    "body,option,command,args,detail", EXTENSION_INVALID_CASES
)
def test_validate_flags_extended_deferred_values(
    body: str,
    option: str,
    command: str,
    args: tuple[str, ...],
    detail: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 1, result.output
    assert f"Invalid value for '{option}' for command '{command}'" in result.output
    assert detail in result.output


@pytest.mark.parametrize("body,option,command,args,detail", EXTENSION_INVALID_CASES)
def test_extended_rejection_matches_command_rejection(
    body: str,
    option: str,
    command: str,
    args: tuple[str, ...],
    detail: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    validate = _validate(monkeypatch, tmp_path, body)
    assert validate.exit_code == 1, validate.output
    command_result = _run_command(monkeypatch, tmp_path, body, *args)
    assert command_result.exit_code == 2, command_result.output


EXTENSION_VALID_CASES = [
    pytest.param(
        'commands:\n  web:\n    checks: "headers,ssl"\n', id="web-checks-valid"
    ),
    pytest.param(
        'commands:\n  web:\n    checks: " headers , ssl "\n',
        id="web-checks-stripped-valid",
    ),
    pytest.param(
        'commands:\n  dns:\n    record_types: ""\n', id="dns-record-types-empty"
    ),
    pytest.param(
        'commands:\n  dns:\n    record_types: "a,aaaa"\n',
        id="dns-record-types-lowercase-valid",
    ),
    pytest.param(
        'commands:\n  resolve:\n    record_types: ""\n',
        id="resolve-record-types-empty",
    ),
    pytest.param(
        'commands:\n  resolve:\n    record_types: "a,aaaa,ptr"\n',
        id="resolve-record-types-valid",
    ),
    pytest.param(
        'commands:\n  recon:\n    dns_record_types: ""\n',
        id="recon-dns-record-types-empty",
    ),
    pytest.param(
        'commands:\n  recon:\n    dns_record_types: "a,mx"\n',
        id="recon-dns-record-types-valid",
    ),
    pytest.param(
        'commands:\n  recon:\n    modules: ""\n', id="recon-modules-empty"
    ),
    pytest.param(
        'commands:\n  recon:\n    modules: "dns,geo"\n', id="recon-modules-valid"
    ),
    pytest.param(
        'commands:\n  redis:\n    probes: ""\n', id="redis-probes-empty"
    ),
    pytest.param(
        'commands:\n  mssql:\n    probes: ""\n', id="mssql-probes-empty"
    ),
    pytest.param(
        'commands:\n  oracle:\n    probes: ""\n', id="oracle-probes-empty"
    ),
    pytest.param(
        'commands:\n  redis:\n    probes: "ping,info"\n', id="redis-probes-valid"
    ),
    pytest.param(
        'commands:\n  mssql:\n    probes: "prelogin"\n', id="mssql-probes-valid"
    ),
    pytest.param(
        'commands:\n  oracle:\n    probes: "version"\n', id="oracle-probes-valid"
    ),
    pytest.param(
        'commands:\n  tls:\n    versions: ""\n', id="tls-versions-empty"
    ),
    pytest.param(
        'commands:\n  tls:\n    versions: "TLSv1_2,TLSv1_3"\n',
        id="tls-versions-valid",
    ),
    pytest.param(
        'commands:\n  tls:\n    versions: "tls1.2"\n', id="tls-versions-alias-valid"
    ),
    pytest.param(
        'commands:\n  tls:\n    cipher_option: ""\n', id="tls-ciphers-empty"
    ),
    pytest.param(
        'commands:\n  tls:\n    cipher_option: "AES128-GCM-SHA256"\n',
        id="tls-ciphers-valid",
    ),
    pytest.param(
        'commands:\n  dnsbrute:\n    nameservers_option: ""\n',
        id="dnsbrute-nameservers-empty",
    ),
    pytest.param(
        'commands:\n  dnsbrute:\n    nameservers_option: "1.1.1.1,example.com"\n',
        id="dnsbrute-nameservers-valid",
    ),
    pytest.param(
        'commands:\n  s3:\n    region: ""\n', id="s3-region-empty"
    ),
    pytest.param(
        'commands:\n  s3:\n    region: "us-east-1"\n', id="s3-region-valid"
    ),
    pytest.param(
        'commands:\n  s3:\n    region: "all"\n', id="s3-region-all-valid"
    ),
    pytest.param(
        'commands:\n  whois:\n    server: "1.1.1.1"\n', id="whois-server-ip-valid"
    ),
    pytest.param(
        'commands:\n  whois:\n    server: "example.com"\n',
        id="whois-server-host-valid",
    ),
    pytest.param(
        'commands:\n  recon:\n    whois_server: "1.1.1.1"\n',
        id="recon-whois-server-ip-valid",
    ),
    pytest.param(
        'commands:\n  recon:\n    whois_server: "example.com"\n',
        id="recon-whois-server-host-valid",
    ),
    pytest.param(
        'commands:\n  recon:\n    dns_server: ""\n', id="recon-dns-server-empty"
    ),
    pytest.param(
        'commands:\n  recon:\n    dns_server: "1.1.1.1"\n',
        id="recon-dns-server-ip-valid",
    ),
    pytest.param(
        'commands:\n  recon:\n    resolver: "1.1.1.1"\n',
        id="recon-resolver-ip-valid",
    ),
    pytest.param(
        'commands:\n  dns:\n    server: ""\n', id="dns-server-empty"
    ),
    pytest.param(
        'commands:\n  dns:\n    server: "1.1.1.1"\n', id="dns-server-ip-valid"
    ),
    pytest.param(
        'commands:\n  dns:\n    server: "https://dns.example.com"\n',
        id="dns-server-doh-valid",
    ),
    pytest.param(
        'commands:\n  dnssec:\n    server: ""\n', id="dnssec-server-empty"
    ),
    pytest.param(
        'commands:\n  dnssec:\n    server: "1.1.1.1"\n',
        id="dnssec-server-ip-valid",
    ),
    pytest.param(
        'commands:\n  recon:\n    geo_api_url: ""\n', id="recon-geo-api-url-empty"
    ),
    pytest.param(
        'commands:\n  recon:\n    geo_api_url: "https://example.com"\n',
        id="recon-geo-api-url-valid",
    ),
    pytest.param(
        'commands:\n  cert:\n    api_url: ""\n', id="cert-api-url-empty"
    ),
    pytest.param(
        'commands:\n  cert:\n    api_url: "https://example.com"\n',
        id="cert-api-url-valid",
    ),
    pytest.param(
        'commands:\n  cve:\n    api_url: ""\n', id="cve-api-url-empty"
    ),
    pytest.param(
        'commands:\n  mac:\n    api_url: ""\n', id="mac-api-url-empty"
    ),
    pytest.param(
        'commands:\n  geo:\n    api_url: ""\n', id="geo-api-url-empty"
    ),
    pytest.param(
        "commands:\n  hash:\n    iterations: 10\n    salt: abc\n",
        id="hash-iterations-with-salt",
    ),
]


@pytest.mark.parametrize("body", EXTENSION_VALID_CASES)
def test_validate_accepts_extended_valid_deferred_values(
    body: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 0, result.output


DEFAULTS_HASH_CASES = [
    pytest.param(
        "defaults:\n  salt: abc\ncommands:\n  hash:\n    iterations: 10\n",
        0,
        0,
        id="iterations-in-command-salt-in-defaults",
    ),
    pytest.param(
        "defaults:\n  salt: abc\n  iterations: 10\ncommands:\n  hash: {}\n",
        0,
        0,
        id="iterations-and-salt-in-defaults",
    ),
    pytest.param(
        "defaults:\n  iterations: 10\ncommands:\n  hash: {}\n",
        1,
        2,
        id="iterations-in-defaults-no-salt",
    ),
    pytest.param(
        "defaults:\n  salt: abc\n  iterations: 10\ncommands:\n  hash:\n    salt: \"\"\n",
        1,
        2,
        id="empty-command-salt-overrides-defaults",
    ),
    pytest.param(
        "defaults:\n  salt: abc\n  iterations: 10\ncommands:\n  hash:\n    iterations: null\n",
        0,
        0,
        id="null-command-iterations-overrides-defaults",
    ),
]


@pytest.mark.parametrize("body,expected_validate,expected_command", DEFAULTS_HASH_CASES)
def test_validate_hash_defaults_matches_command(
    body: str,
    expected_validate: int,
    expected_command: int,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    validate = _validate(monkeypatch, tmp_path, body)
    assert validate.exit_code == expected_validate, validate.output
    if expected_validate == 1:
        assert "Invalid value for 'iterations' for command 'hash'" in validate.output
    command = _run_command(monkeypatch, tmp_path, body, "hash", "--password", "x")
    assert command.exit_code == expected_command, command.output


DEFAULTS_PORTS_CASES = [
    pytest.param(
        "defaults:\n  ports: notaport\ncommands:\n  scan:\n    target: 127.0.0.1\n",
        1,
        2,
        id="defaults-ports-notaport",
    ),
    pytest.param(
        "defaults:\n  ports: common\ncommands:\n  scan:\n    target: 127.0.0.1\n",
        0,
        0,
        id="defaults-ports-common",
    ),
    pytest.param(
        "defaults:\n  ports: all\ncommands:\n  scan:\n    target: 127.0.0.1\n",
        0,
        0,
        id="defaults-ports-all",
    ),
]


@pytest.mark.parametrize("body,expected_validate,expected_command", DEFAULTS_PORTS_CASES)
def test_validate_ports_defaults_matches_command(
    body: str,
    expected_validate: int,
    expected_command: int,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    validate = _validate(monkeypatch, tmp_path, body)
    assert validate.exit_code == expected_validate, validate.output
    if expected_validate == 1:
        assert "Invalid value for 'ports' in global defaults" in validate.output
    command = _run_command(
        monkeypatch, tmp_path, body, "scan", "--target", "127.0.0.1"
    )
    assert command.exit_code == expected_command, command.output


def test_validate_flags_defaults_value_failing_option_type_check(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # ``workers`` is an IntRange(min=1); ``0`` is rejected at option type-check
    # time by every command that has it, so the deferred check is not reached
    # and the value must still be flagged by ``--validate``.
    body = "defaults:\n  workers: 0\ncommands:\n  scan:\n    target: 127.0.0.1\n"
    validate = _validate(monkeypatch, tmp_path, body)
    assert validate.exit_code == 1, validate.output
    assert "Invalid value for 'workers' in global defaults" in validate.output


@pytest.mark.parametrize(
    "opts,defaults,expected",
    [
        (
            {"iterations": 10},
            "not-a-mapping",
            "--iterations requires --salt to be supplied.",
        ),
        ({}, "not-a-mapping", None),
    ],
)
def test_hash_iterations_warning_non_mapping_defaults(
    opts: dict[str, Any],
    defaults: object,
    expected: str | None,
) -> None:
    assert cli._hash_iterations_warning(opts, defaults) == expected


def test_usage_error_detail_falls_back_to_message() -> None:
    assert cli._usage_error_detail(click.UsageError("Unknown thing")) == "Unknown thing"
    assert (
        cli._usage_error_detail(click.UsageError("Invalid value for 'broken"))
        == "Invalid value for 'broken"
    )


RADIX_CIDR_FILE_CONTENT_CASES = [
    pytest.param(
        "bogus\n",
        "does not appear to be an IPv4 or IPv6 network",
        id="radix-cidr-file-invalid-content",
    ),
    pytest.param(
        "10.0.0.0/8\n2001:db8::/32\n",
        "Cannot mix IPv4 and IPv6",
        id="radix-cidr-file-mixed-family",
    ),
    pytest.param(
        "10.0.0.0/33\n",
        "does not appear to be an IPv4 or IPv6 network",
        id="radix-cidr-file-prefix-out-of-range",
    ),
]


@pytest.mark.parametrize("content,detail", RADIX_CIDR_FILE_CONTENT_CASES)
def test_validate_flags_invalid_radix_cidr_file_content(
    content: str,
    detail: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    cidr_file = tmp_path / "cidrs.txt"
    cidr_file.write_text(content)
    body = (
        'commands:\n  radix:\n    cidrs_option: "10.0.0.0/8"\n'
        f'    cidr_file: "{cidr_file}"\n'
    )
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 1, result.output
    assert "Invalid value for 'cidr_file' for command 'radix'" in result.output
    assert detail in result.output
    command = _run_command(monkeypatch, tmp_path, body, "radix")
    assert command.exit_code == 2, command.output


def test_validate_accepts_valid_radix_cidr_file_content(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cidr_file = tmp_path / "cidrs.txt"
    cidr_file.write_text("# comment\n10.0.0.0/8\n\n  # indented\n192.168.1.0/24\n")
    body = (
        'commands:\n  radix:\n    cidrs_option: ""\n    diff_option: ""\n'
        f'    cidr_file: "{cidr_file}"\n'
    )
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 0, result.output
    command = _run_command(monkeypatch, tmp_path, body, "radix")
    assert command.exit_code == 0, command.output


def test_validate_accepts_radix_cidr_file_with_valid_option(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cidr_file = tmp_path / "cidrs.txt"
    cidr_file.write_text("10.0.0.0/8\n")
    body = (
        'commands:\n  radix:\n    cidrs_option: "192.168.1.0/24"\n'
        f'    cidr_file: "{cidr_file}"\n    diff_option: "10.0.0.0/24"\n'
    )
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 0, result.output


def test_deferred_cidr_file_handles_read_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cidr_file = tmp_path / "cidrs.txt"
    cidr_file.write_text("10.0.0.0/8\n")

    def _raise(*args: Any, **kwargs: Any) -> list[str]:
        raise OSError("boom")

    monkeypatch.setattr("ethscan.fileio.read_lines", _raise)
    body = (
        'commands:\n  radix:\n    cidrs_option: "10.0.0.0/8"\n'
        f'    cidr_file: "{cidr_file}"\n'
    )
    result = _validate(monkeypatch, tmp_path, body)
    # The read failure is treated as "not statically checkable" rather than
    # a hard validation error; the value is accepted (the command may still
    # surface the read error at runtime).
    assert result.exit_code == 0, result.output
