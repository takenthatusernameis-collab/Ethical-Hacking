"""Command-line interface for ethscan."""
from __future__ import annotations

import inspect
import math
import os
from typing import Any, cast
from urllib.parse import urlparse

import click
import ipaddress
from click.core import ParameterSource

from ethscan import __version__
from ethscan.brute import (
    format_brute_report_csv,
    format_brute_report_json,
    format_brute_report_markdown,
)
from ethscan.brute import load_wordlist as load_cred_wordlist
from ethscan.cert import (
    format_cert_report_csv,
    format_cert_report_json,
    format_cert_report_markdown,
    run_cert,
)
from ethscan.cidr import (
    CidrSpecError,
    format_cidr_report_csv,
    format_cidr_report_json,
    format_cidr_report_markdown,
    normalize_cidr,
    run_cidr,
)
from ethscan.completion import (
    format_completion_report_csv,
    format_completion_report_json,
    format_completion_report_markdown,
    format_install_report_csv,
    format_install_report_json,
    format_install_report_markdown,
    format_uninstall_report_csv,
    format_uninstall_report_json,
    format_uninstall_report_markdown,
    install_completion,
    run_completion,
)
from ethscan.config import (
    build_default_map,
    config_path_string,
    format_config_report_csv,
    format_config_report_json,
    format_config_report_markdown,
    load_config,
    validate_config,
)
from ethscan.cve import (
    format_cve_report_csv,
    format_cve_report_json,
    format_cve_report_markdown,
    run_cve,
)
from ethscan.dns import (
    format_dns_report_csv,
    format_dns_report_json,
    format_dns_report_markdown,
    run_dns,
)
from ethscan.dnsbrute import (
    format_dnsbrute_report_csv,
    format_dnsbrute_report_json,
    format_dnsbrute_report_markdown,
    run_dnsbrute,
)
from ethscan.dnssec import (
    DNS_PORT,
    format_dnssec_report_csv,
    format_dnssec_report_json,
    format_dnssec_report_markdown,
    run_dnssec,
)
import ethscan.fileio
import ethscan.stale
from ethscan.fileio import is_utf8, load_json
from ethscan.ftp import (
    format_ftp_report_csv,
    format_ftp_report_json,
    format_ftp_report_markdown,
    run_ftp,
)
from ethscan.fuzz import (
    format_fuzz_report_csv,
    format_fuzz_report_json,
    format_fuzz_report_markdown,
    load_wordlist,
    load_wordlist as load_fuzz_wordlist,
    run_fuzz,
)
from ethscan.geo import (
    format_geo_report_csv,
    format_geo_report_json,
    format_geo_report_markdown,
    run_geo,
)
from ethscan.hash import (
    format_check_report_csv,
    format_check_report_json,
    format_check_report_markdown,
    format_hash_report_csv,
    format_hash_report_json,
    format_hash_report_markdown,
    load_passwords_from_file,
    run_check,
    run_hash,
)
from ethscan.headers import (
    format_headers_report_csv,
    format_headers_report_json,
    format_headers_report_markdown,
    run_headers,
)
from ethscan.jwt import (
    format_jwt_report_csv,
    format_jwt_report_json,
    format_jwt_report_markdown,
    run_jwt,
)
from ethscan.ldap import (
    format_ldap_report_csv,
    format_ldap_report_json,
    format_ldap_report_markdown,
    run_ldap,
)
from ethscan.mac import (
    format_mac_report_csv,
    format_mac_report_json,
    format_mac_report_markdown,
    run_mac,
)
from ethscan.memcached import (
    DEFAULT_PROBES as DEFAULT_MEMCACHED_PROBES,
    format_memcached_report_csv,
    format_memcached_report_json,
    format_memcached_report_markdown,
    run_memcached,
)
from ethscan.mongodb import (
    DEFAULT_PROBES as DEFAULT_MONGODB_PROBES,
    format_mongodb_report_csv,
    format_mongodb_report_json,
    format_mongodb_report_markdown,
    run_mongodb,
)
from ethscan.mssql import (
    DEFAULT_PROBES as DEFAULT_MSSQL_PROBES,
    format_mssql_report_csv,
    format_mssql_report_json,
    format_mssql_report_markdown,
    run_mssql,
)
from ethscan.mysql import (
    DEFAULT_PROBES as DEFAULT_MYSQL_PROBES,
    format_mysql_report_csv,
    format_mysql_report_json,
    format_mysql_report_markdown,
    run_mysql,
)
from ethscan.netbios import (
    format_netbios_report_csv,
    format_netbios_report_json,
    format_netbios_report_markdown,
    run_netbios,
)
from ethscan.nmap import (
    NmapParseError,
    format_nmap_report_csv,
    format_nmap_report_json,
    format_nmap_report_markdown,
    run_nmap,
)
from ethscan.ntp import (
    format_ntp_report_csv,
    format_ntp_report_json,
    format_ntp_report_markdown,
    run_ntp,
)
from ethscan.oracle import (
    DEFAULT_PROBES as DEFAULT_ORACLE_PROBES,
    format_oracle_report_csv,
    format_oracle_report_json,
    format_oracle_report_markdown,
    run_oracle,
)
from ethscan.osdetect import (
    format_osdetect_report_csv,
    format_osdetect_report_json,
    format_osdetect_report_markdown,
    run_osdetect,
)
from ethscan.passwords import (
    audit_passwords,
    format_audit_report_csv,
    format_audit_report_json,
    format_audit_report_markdown,
)
from ethscan.ping import (
    format_ping_report_csv,
    format_ping_report_json,
    format_ping_report_markdown,
    run_ping,
)
from ethscan.postgresql import (
    DEFAULT_PROBES as DEFAULT_POSTGRESQL_PROBES,
    format_postgresql_report_csv,
    format_postgresql_report_json,
    format_postgresql_report_markdown,
    run_postgresql,
)
from ethscan.radix import (
    RadixSpecError,
    format_radix_report_csv,
    format_radix_report_json,
    format_radix_report_markdown,
    parse_cidrs,
    run_radix,
)
from ethscan.recon import (
    format_recon_report_csv,
    format_recon_report_json,
    format_recon_report_markdown,
    run_recon,
)
from ethscan.redis import (
    DEFAULT_PROBES,
    format_redis_report_csv,
    format_redis_report_json,
    format_redis_report_markdown,
    run_redis,
)
from ethscan.report import (
    format_report_csv,
    format_report_json,
    format_report_markdown,
    run_report,
)
from ethscan.resolve import (
    format_resolve_report_csv,
    format_resolve_report_json,
    format_resolve_report_markdown,
    run_resolve,
)
from ethscan.s3 import (
    S3_REGIONS,
    format_s3_report_csv,
    format_s3_report_json,
    format_s3_report_markdown,
    run_s3,
)
from ethscan.scanner import (
    PortSpecError,
    format_scan_report_csv,
    format_scan_report_json,
    format_scan_report_markdown,
    get_profile_defaults,
    get_profile_ports,
    resolve_port_list,
    scan_ports,
    scan_ports_with_service,
    scan_udp_ports,
)
from ethscan.service import (
    format_service_report_csv,
    format_service_report_json,
    format_service_report_markdown,
    run_service,
)
from ethscan.smb import (
    format_smb_report_csv,
    format_smb_report_json,
    format_smb_report_markdown,
    run_smb,
)
from ethscan.smtp import (
    format_smtp_report_csv,
    format_smtp_report_json,
    format_smtp_report_markdown,
    run_smtp,
)
from ethscan.snmp import (
    format_snmp_report_csv,
    format_snmp_report_json,
    format_snmp_report_markdown,
    run_snmp,
)
from ethscan.ssh import (
    format_ssh_report_csv,
    format_ssh_report_json,
    format_ssh_report_markdown,
    run_ssh,
)
from ethscan.ssl import (
    format_ssl_report_csv,
    format_ssl_report_json,
    format_ssl_report_markdown,
    run_ssl,
)
from ethscan.stale import (
    DEFAULT_MAX_WORKERS,
    DEFAULT_TIMEOUT,
    MAX_WORKERS,
    format_stale_report_csv,
    format_stale_report_json,
    format_stale_report_markdown,
    run_stale,
)
from ethscan.subdomains import (
    format_subdomains_report_csv,
    format_subdomains_report_json,
    format_subdomains_report_markdown,
    load_subdomain_wordlist,
    run_subdomains,
)
from ethscan.subtake import (
    format_subtake_report_csv,
    format_subtake_report_json,
    format_subtake_report_markdown,
    run_subtake,
)
from ethscan.target import (
    TargetSpecError,
    check_target_host,
    check_target_port,
    ensure_http_url,
    normalize_host,
)
from ethscan.tls import (
    VersionSpec,
    _resolve_versions,
    _validate_ciphers,
    format_tls_report_csv,
    format_tls_report_json,
    format_tls_report_markdown,
    run_tls,
)
from ethscan.trace import (
    format_trace_report_csv,
    format_trace_report_json,
    format_trace_report_markdown,
    run_trace,
)
from ethscan.urlcheck import (
    format_urlcheck_report_csv,
    format_urlcheck_report_json,
    format_urlcheck_report_markdown,
    run_urlcheck,
)
from ethscan.validate import (
    format_validate_report_csv,
    format_validate_report_json,
    format_validate_report_markdown,
    run_validate,
)
from ethscan.vuln import (
    format_vuln_report_csv,
    format_vuln_report_json,
    format_vuln_report_markdown,
    run_vuln,
)
from ethscan.web import (
    format_web_report_csv,
    format_web_report_json,
    format_web_report_markdown,
    run_web_checks,
)
from ethscan.whois import (
    format_whois_report_csv,
    format_whois_report_json,
    format_whois_report_markdown,
    run_whois,
)
from ethscan.wifi import (
    format_wifi_report_csv,
    format_wifi_report_json,
    format_wifi_report_markdown,
    run_wifi,
)


def run_brute(*args: Any, **kwargs: Any) -> Any:
    """Run a brute-force login attempt through the live ethscan.brute module.

    Resolved at call time via importlib, so the CLI honors a reloaded
    ethscan.brute (the test suite reloads it to simulate paramiko being
    present or absent) instead of holding a stale import-time binding.

    Defined before the ``__main__`` guard at the end of this module: the
    guard runs the CLI while the module body is still executing, so every
    name a command uses has to be bound by then.
    """
    import importlib

    return importlib.import_module("ethscan.brute").run_brute(*args, **kwargs)


class _FiniteFloatRange(click.FloatRange):
    """A float range that also refuses non-finite values.

    Click's range check compares with ``<``/``>``, and every comparison
    with NaN is false while ``+inf`` satisfies any lower bound, so
    ``--timeout nan`` and ``--timeout inf`` slipped past the documented
    ``x>=0.001`` bound on every timeout option. They reached the socket
    layer, which reported platform errors such as ``Invalid value NaN
    (not a number)``, and were echoed into JSON reports as the bare
    literals ``NaN``/``Infinity``, which are not valid JSON. Refusing
    non-finite values here makes the command line and config-file values
    (checked through the same converter) a usage error, like any other
    out-of-range timeout.
    """

    def convert(
        self, value: Any, param: click.Parameter | None, ctx: click.Context | None
    ) -> Any:
        converted = super().convert(value, param, ctx)
        if isinstance(converted, float) and not math.isfinite(converted):
            self.fail(f"{converted} is not a finite number.", param, ctx)
        return converted


class _TargetCommand(click.Command):
    """A command that reports an unusable ``--target`` as a click usage error.

    The library raises :class:`~ethscan.target.TargetSpecError` from inside a
    command callback. Translating it here, in the command's own ``invoke``,
    means the resulting :class:`click.BadParameter` carries this command's
    context, so click prints the command's usage and ``--help`` hint exactly
    like it does for a value that click itself rejects. A translation one
    level up (in the group) would lose the sub-command context and print only
    the bare ``Error:`` line.
    """

    def invoke(self, ctx: click.Context) -> Any:
        try:
            return super().invoke(ctx)
        except TargetSpecError as exc:
            error = _invalid_target(exc)
            error.ctx = ctx
            raise error from exc


class _TargetGroup(click.Group):
    """A group that reports an unusable ``--target`` as a click usage error.

    The library raises :class:`~ethscan.target.TargetSpecError` when a target
    string does not contain a usable host or cannot be parsed. Commands that
    treat an unusable target as a failed probe report it inside their own
    output and are unaffected; every other command would otherwise die with a
    raw traceback, so the error becomes a click usage error (exit code 2) at
    the CLI boundary.

    The translation happens in each command (``_TargetCommand``), so the
    error carries the sub-command context and click prints its usage line.
    The ``command_class`` hook covers every command, including one added
    later, without having to opt in. The library modules stay free of click:
    this is the only place where the translation happens.

    Invoking the tool without a subcommand is also a usage error (exit code 2)
    rather than a silent help print: the help is still shown, so the user
    learns what to run, but the exit code says the tool was not asked to do
    anything.
    """

    command_class = _TargetCommand

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        # Click prints the group help and exits 0 when no subcommand is given
        # (``no_args_is_help``). ethscan's contract is that invoking the tool
        # without a subcommand is a usage error (exit code 2): the help is
        # still shown, so the user learns what to run, but the exit code says
        # "you did not ask me to do anything". This used to be click's own
        # behaviour; newer versions changed it, so enforce it here rather than
        # silently accept the new default.
        if not args and self.no_args_is_help and not ctx.resilient_parsing:
            click.echo(ctx.get_help(), color=ctx.color)
            ctx.exit(2)
        return super().parse_args(ctx, args)


@click.group(cls=_TargetGroup)
@click.option(
    "--config",
    "config_path",
    type=click.Path(),
    help="Path to an ethscan.yaml config file (default: ethscan.yaml or ~/.ethscan.yaml).",
)
@click.version_option(__version__, "-v", "-V", "--version")
@click.pass_context
def cli(ctx: click.Context, config_path: str | None) -> None:
    """ethscan: ethical hacking toolkit."""
    if config_path:
        _check_config_path(config_path)
    config = load_config(config_path)
    ctx.obj = {"config": config, "config_path": config_path}
    known_commands = sorted(cli.commands.keys())
    known_options: dict[str, set[str]] = {
        name: {str(param.name) for param in command.params if param.name is not None}
        for name, command in cli.commands.items()
    }
    for warning in validate_config(
        config, known_commands=known_commands, known_options=known_options
    ):
        click.echo(f"Warning: {warning}", err=True)
    default_map: dict[str, dict[str, Any]] = {}
    config_file = config_path_string(config)
    for name, command in cli.commands.items():
        default_map[name] = _CheckedDefaultMap(
            command,
            config_file,
            build_default_map(config, name),
            default_on_error={"fmt", "output_fmt"} if name == "config" else None,
        )
    ctx.default_map = default_map


# A config value is a scalar in YAML: text, a number or a boolean. A mapping
# or a sequence is never a valid value for a single option, and click's own
# converters raise an unhandled TypeError (or AttributeError) for one.
_CONFIG_SCALAR_TYPES = (str, int, float, bool)


def _config_value_error(
    param: click.Parameter,
    detail: str,
    path: str | None,
    ctx: click.Context | None = None,
) -> click.UsageError:
    """Build the usage error reported for a config value that cannot be used."""
    where = f" in the config file {path}" if path else " in the config"
    return click.UsageError(
        f"Invalid value for {param.get_error_hint(cast(click.Context, ctx))}{where}: {detail}"
    )


def _config_value_text(
    param: click.Parameter,
    value: Any,
    path: str | None,
) -> Any:
    """Return a config value as the text click would read from the command line.

    Click only ever sees text on the command line, so the config value is
    turned into text as well. That keeps the two ways of passing a value the
    same: a config value of ``5.5`` for an integer option is refused exactly
    like ``--workers 5.5`` on the command line.
    """
    if param.multiple:
        items = value if isinstance(value, (list, tuple)) else [value]
        texts = []
        for item in items:
            if not isinstance(item, _CONFIG_SCALAR_TYPES):
                raise _config_value_error(
                    param, f"expected a list of text values, got {item!r}.", path
                )
            texts.append(str(item))
        return tuple(texts)
    if not isinstance(value, _CONFIG_SCALAR_TYPES):
        raise _config_value_error(
            param, f"expected a text value, got {value!r}.", path
        )
    return str(value)


def _check_config_value(
    param: click.Parameter,
    value: Any,
    path: str | None,
) -> Any:
    """Return the config value of an option, checked against that option.

    The value is checked the way click checks a value that was typed on the
    command line, so a config value can never be of a type that the option
    does not accept. A value that does not fit is reported as a usage error
    (exit code 2) that names the option and the config file.
    """
    text = _config_value_text(param, value, path)
    try:
        # The context is only used to describe the option in an error
        # message, and the option knows its own name.
        param.type_cast_value(cast(click.Context, None), text)
    except click.UsageError as exc:
        raise _config_value_error(param, exc.message, path) from exc
    return text


class _CheckedDefaultMap(dict[str, Any]):
    """The default map of a command, checking the config values it hands out.

    Click looks a default up only for the options that the command line did
    not fill, so a config value is checked exactly when it is used: a value
    that the command line overrides is none of the command's business.

    Names in ``default_on_error`` fall back to the option's own default when
    their config value cannot be used, instead of raising the usage error.
    Only the ``config`` command uses this, for its own format defaults
    (``defaults.format`` remapped to ``fmt``, and ``output_fmt``):
    ``config`` is the meta-command that inspects and validates
    configuration, so a bogus format must be surfaced by
    ``config --validate`` as an exit-1 value warning instead of dying at
    parse time with exit 2. Handing the raw value through unchecked would
    not achieve that -- Click re-casts defaults returned from the map, so
    a bogus choice still fails there (and a non-scalar raises a
    ``TypeError``) -- hence the fallback to the option's default (``json``
    for ``fmt``, ``None`` -- "use ``fmt``" -- for ``output_fmt``), which the
    command body then reports against. Every other command keeps the
    exit-2 usage error.
    """

    def __init__(
        self,
        command: click.Command,
        path: str | None,
        values: dict[str, Any],
        default_on_error: set[str] | None = None,
    ) -> None:
        super().__init__(values)
        self._command = command
        self._path = path
        self._default_on_error = default_on_error or set()

    def get(self, name: str, default: Any = None) -> Any:
        """Return the config value of an option, checked against the option."""
        value = super().get(name, default)
        if value is None:
            return value
        param = self._param(name)
        if param is None:
            return value  # pragma: no cover - defensive
        try:
            return _check_config_value(param, value, self._path)
        except click.UsageError:
            if name in self._default_on_error:
                return param.default
            raise

    def __getitem__(self, name: str) -> Any:
        """Return a config value, checked against the option.

        Click reads the default map through ``__getitem__`` (its
        ``lookup_default`` and ``_default_map_has`` both index into it), so the
        check has to live here as well. Without it a hostile config value is
        handed to the option's converter unchecked, the same way a value that
        was never put in the map is not checked: only the values that are
        actually used are refused.
        """
        if name not in self:
            raise KeyError(name)
        return self.get(name)

    def _param(self, name: str) -> click.Parameter | None:
        """Return the option a config value belongs to, if there is one."""
        for param in self._command.params:
            if param.name == name:
                return param
        return None  # pragma: no cover - defensive


def _config_value_detail(
    param: click.Parameter, value: Any, path: str | None
) -> str | None:
    """Return why a config value cannot be used for ``param``, or None if it can.

    The value is checked exactly the way ``_check_config_value`` checks it when
    a command actually uses it, so a value reported here is precisely a value
    that command would refuse as a usage error (exit code 2). The returned
    detail drops the ``Invalid value for '--timeout' in the config file ...:``
    prefix that ``_check_config_value`` builds, because the caller adds its
    own ``defaults``/command context to the warning.
    """
    try:
        _check_config_value(param, value, path)
    except click.ClickException as exc:
        message = getattr(exc, "message", str(exc))
        return message.partition(": ")[2] or message
    except (ValueError, TypeError, AttributeError) as exc:
        # A validator must never crash on a hostile config value, whatever
        # conversion a param type attempts on it.
        return str(exc) or exc.__class__.__name__
    return None


_WEB_CHECKS = frozenset({"headers", "info_disclosure", "ssl"})
_DNS_RECORD_TYPES = frozenset({"A", "AAAA", "MX", "NS", "TXT", "CNAME", "SOA"})
_RESOLVE_RECORD_TYPES = frozenset({"A", "AAAA", "CNAME", "PTR"})
_RECON_MODULES = frozenset({"subdomains", "dns", "whois", "geo", "trace"})


def _csv_parts(value: str) -> list[str]:
    """Return the non-empty, stripped comma-separated parts of ``value``."""
    return [part.strip() for part in value.split(",") if part.strip()]


def _usage_error_detail(exc: click.ClickException) -> str:
    """Return a usage error's detail without its option-name prefix."""
    message = getattr(exc, "message", str(exc))
    prefix = "Invalid value for '"
    if message.startswith(prefix):
        end = message.find("': ", len(prefix))
        if end != -1:
            return message[end + 3 :]
    return message


def _deferred_config_value_detail(
    command: click.Command, param: click.Parameter, value: Any
) -> str | None:
    """Validate values a command only checks in its body, not at Click parse time.

    ``--ports``, the CIDR options, and several comma-separated enumerators
    (web checks, DNS record types, recon modules/probes, TLS versions/ciphers)
    and endpoint options (DNS resolvers, WHOIS servers, API URLs, S3 regions)
    are plain strings or unchecked at Click parse time; the command bodies run
    the real check later. ``config --validate`` must apply those same checks so
    it exits 1 for a config that a command would refuse with exit 2.

    A few options are intentionally not validated here: the ``validate``
    command reports bad ports in-band and still exits 0, and an empty
    ``--ports``/``--cidrs``/enumerator value means "not supplied" for commands
    whose body falls back to defaults or to a CIDR file, so it is not itself an
    error. An empty WHOIS server is different: the body rejects it, so it is
    flagged.
    """
    name = param.name
    if name == "ports":
        if command.name == "validate":
            return None
        text = str(value)
        if text == "" and command.name in {"service", "vuln", "cve", "osdetect"}:
            return None
        try:
            resolve_port_list(text)
        except PortSpecError as exc:
            return str(exc)
        return None
    if command.name == "cidr" and name in {"cidr", "diff"}:
        try:
            normalize_cidr(str(value))
        except CidrSpecError as exc:
            return str(exc)
        return None
    if command.name == "radix" and name in {"cidrs_option", "diff_option"}:
        parts = [part.strip() for part in str(value).split(",") if part.strip()]
        if not parts:
            return None
        try:
            parse_cidrs(parts)
        except (CidrSpecError, RadixSpecError) as exc:
            return str(exc)
        return None
    if command.name == "radix" and name == "cidr_file":
        try:
            file_cidrs = ethscan.fileio.read_lines(str(value))
        except (OSError, UnicodeError):
            return None
        try:
            parse_cidrs(file_cidrs)
        except (CidrSpecError, RadixSpecError) as exc:
            return str(exc)
        return None
    if command.name in {"cidr", "radix"} and name == "contains":
        text = str(value).strip()
        try:
            ipaddress.ip_address(text)
        except ValueError as exc:
            return str(exc)
        return None
    if name == "checks" and command.name == "web":
        parts = _csv_parts(str(value))
        if not parts:
            return "At least one check is required (headers, info_disclosure, ssl)."
        unknown = [part for part in parts if part not in _WEB_CHECKS]
        if unknown:
            return (
                f"Unknown checks: {', '.join(unknown)}. "
                f"Valid checks: {', '.join(sorted(_WEB_CHECKS))}"
            )
        return None
    if name == "record_types" and command.name in {"dns", "resolve"}:
        valid_types = (
            _DNS_RECORD_TYPES if command.name == "dns" else _RESOLVE_RECORD_TYPES
        )
        parts = [part.strip().upper() for part in str(value).split(",") if part.strip()]
        unknown = [part for part in parts if part not in valid_types]
        if unknown:
            return (
                f"Unknown record types: {', '.join(unknown)}. "
                f"Valid types: {', '.join(sorted(valid_types))}"
            )
        return None
    if name == "dns_record_types" and command.name == "recon":
        parts = [part.strip().upper() for part in str(value).split(",") if part.strip()]
        unknown = [part for part in parts if part not in _DNS_RECORD_TYPES]
        if unknown:
            return (
                f"Unknown record types: {', '.join(unknown)}. "
                f"Valid types: {', '.join(sorted(_DNS_RECORD_TYPES))}"
            )
        return None
    if name == "modules" and command.name == "recon":
        parts = _csv_parts(str(value))
        if not parts:
            return None
        unknown = [part for part in parts if part not in _RECON_MODULES]
        if unknown:
            return (
                f"Unknown modules: {', '.join(unknown)}. "
                f"Valid modules: {', '.join(sorted(_RECON_MODULES))}"
            )
        return None
    if name == "probes" and command.name in {"redis", "mssql", "oracle"}:
        valid_probes = {
            "redis": DEFAULT_PROBES,
            "mssql": DEFAULT_MSSQL_PROBES,
            "oracle": DEFAULT_ORACLE_PROBES,
        }[command.name]
        parts = [part.strip().lower() for part in str(value).split(",") if part.strip()]
        if not parts:
            return None
        valid = {probe.lower() for probe in valid_probes}
        unknown = [part for part in parts if part not in valid]
        if unknown:
            return (
                f"Unknown probes: {', '.join(unknown)}. "
                f"Valid probes: {', '.join(valid_probes)}"
            )
        return None
    if name == "versions" and command.name == "tls":
        try:
            _resolve_versions(_csv_parts(str(value)))
        except ValueError as exc:
            return str(exc)
        return None
    if name == "cipher_option" and command.name == "tls":
        try:
            _validate_ciphers(_csv_parts(str(value)))
        except ValueError as exc:
            return str(exc)
        return None
    if name == "nameservers_option" and command.name == "dnsbrute":
        for nameserver in _csv_parts(str(value)):
            try:
                _validate_whois_server(nameserver, "--ns")
            except click.UsageError as exc:
                return _usage_error_detail(exc)
        return None
    if name == "region" and command.name == "s3":
        try:
            _validate_s3_region(str(value))
        except click.UsageError as exc:
            return _usage_error_detail(exc)
        return None
    if name == "server" and command.name == "whois":
        try:
            _validate_whois_server(str(value), "--server")
        except click.UsageError as exc:
            return _usage_error_detail(exc)
        return None
    if name == "whois_server" and command.name == "recon":
        try:
            _validate_whois_server(str(value), "--whois-server")
        except click.UsageError as exc:
            return _usage_error_detail(exc)
        return None
    if name == "dns_server" and command.name == "recon":
        try:
            _validate_dns_resolver(str(value), "--dns-server")
        except click.UsageError as exc:
            return _usage_error_detail(exc)
        return None
    if name == "resolver" and command.name in {
        "recon",
        "dnsbrute",
        "subdomains",
        "subtake",
    }:
        try:
            _validate_dns_resolver(str(value), "--resolver")
        except click.UsageError as exc:
            return _usage_error_detail(exc)
        return None
    if name == "server" and command.name in {"dns", "resolve", "dnssec"}:
        try:
            _validate_dns_resolver(str(value), "--server")
        except click.UsageError as exc:
            return _usage_error_detail(exc)
        return None
    if name == "geo_api_url" and command.name == "recon":
        try:
            _validate_api_url(str(value), "--geo-api-url")
        except click.UsageError as exc:
            return _usage_error_detail(exc)
        return None
    if name == "api_url" and command.name in {"cert", "cve", "mac", "geo"}:
        try:
            _validate_api_url(str(value), "--api-url")
        except click.UsageError as exc:
            return _usage_error_detail(exc)
        return None
    return None


def _hash_iterations_warning(opts: dict[str, Any], defaults: object) -> str | None:
    """Return a warning when the hash command's effective settings are unusable.

    Command-level values override global defaults, including explicit nulls;
    keys absent from the command override fall back to the global defaults.
    ``--iterations`` requires a non-empty ``--salt``, so an effective iteration
    count with a missing or empty salt is unusable.
    """
    if isinstance(defaults, dict):
        effective_iterations: Any = defaults.get("iterations")
        effective_salt: Any = defaults.get("salt")
    else:
        effective_iterations = None
        effective_salt = None
    if "iterations" in opts:
        effective_iterations = opts["iterations"]
    if "salt" in opts:
        effective_salt = opts["salt"]
    if effective_iterations is None:
        return None
    if effective_salt is None or effective_salt == "":
        return "--iterations requires --salt to be supplied."
    return None


def _config_value_warnings(config: dict[str, Any]) -> list[str]:
    """Return warnings for configured values that no command can accept.

    ``validate_config`` checks the config's structure and option names, but
    not their values: a ``defaults.timeout`` of ``notanumber`` passes
    ``config --validate`` (exit 0) and only fails later, as a usage error, in
    every command that uses it. Checking the values here -- with the same
    conversion ``_check_config_value`` applies lazily at command time --
    makes ``--validate`` report them (and exit 1) before any command runs.

    Global defaults follow the same union semantics as the unknown-option
    check: a value that at least one command accepts for that option is not
    warned about, because the commands that would refuse it may never read
    it. A ``None`` value is skipped, mirroring ``_CheckedDefaultMap``, which
    hands ``None`` through unchecked. The documented ``format`` key is
    checked against the ``fmt`` dest it is remapped to, like
    ``build_default_map`` does.
    """
    warnings: list[str] = []
    path = config_path_string(config)

    defaults = config.get("defaults")
    if isinstance(defaults, dict):
        for key, value in defaults.items():
            if value is None:
                continue
            dest = "fmt" if key == "format" else key
            params = [
                (cmd, param)
                for cmd in cli.commands.values()
                if cmd.name != "validate"
                for param in cmd.params
                if param.name == dest
            ]
            if not params:
                continue
            detail: str | None = None
            for cmd, param in params:
                param_detail = _config_value_detail(param, value, path)
                if param_detail is None:
                    # The option's type check passes; the command body may still
                    # refuse the value (e.g. ``--ports``), so apply the deferred
                    # check the same way the per-command path does.
                    param_detail = _deferred_config_value_detail(
                        cmd, param, value
                    )
                if param_detail is None:
                    # At least one command accepts the value: per the documented
                    # union rule, a default another command can use is not flagged.
                    detail = None
                    break
                if detail is None:
                    detail = param_detail
            if detail is not None:
                warnings.append(
                    f"Invalid value for '{key}' in global defaults: {detail}"
                )

    commands = config.get("commands")
    if isinstance(commands, dict):
        for cmd_name, opts in commands.items():
            if not isinstance(opts, dict):
                continue
            command = cli.commands.get(cmd_name) if isinstance(cmd_name, str) else None
            if command is None:
                continue
            params_by_dest = {
                str(param.name): param
                for param in command.params
                if param.name is not None
            }
            for key, value in opts.items():
                if value is None:
                    continue
                dest = "fmt" if key == "format" else key
                if not isinstance(dest, str):
                    continue
                matched_param = params_by_dest.get(dest)
                if matched_param is None:
                    continue
                detail = _config_value_detail(matched_param, value, path)
                if detail is None:
                    detail = _deferred_config_value_detail(
                        command, matched_param, value
                    )
                if detail is not None:
                    warnings.append(
                        f"Invalid value for '{key}' for command '{cmd_name}': {detail}"
                    )
    if isinstance(commands, dict):
        hash_opts = commands.get("hash")
        if not isinstance(hash_opts, dict):
            hash_opts = {}
        detail = _hash_iterations_warning(hash_opts, defaults)
        if detail is not None:
            warnings.append(
                f"Invalid value for 'iterations' for command 'hash': {detail}"
            )
    return warnings


def _invalid_ports(exc: ValueError) -> click.BadParameter:
    """Build the click usage error reported for an invalid ``--ports`` value."""
    return click.BadParameter(str(exc), param_hint="'--ports'")


def _resolve_ports(ports: str, profile: str | None = None) -> list[int]:
    """Resolve a ``--ports`` specification into a list of ports.

    An invalid specification is reported as a click usage error (exit code 2)
    instead of an unhandled ``ValueError`` traceback. Every port-consuming
    command funnels its ``--ports`` value through this helper so the
    behaviour is identical everywhere.
    """
    try:
        return resolve_port_list(ports, profile=profile)
    except PortSpecError as exc:
        raise _invalid_ports(exc) from exc


def _invalid_cidr(exc: ValueError, param: str) -> click.BadParameter:
    """Build the click usage error reported for an invalid CIDR value."""
    return click.BadParameter(str(exc), param_hint=param)


def _check_cidr(value: str, param: str) -> None:
    """Validate a CIDR specification, reporting failures as a usage error.

    An invalid specification is reported as a click usage error (exit code 2)
    instead of an unhandled ``CidrSpecError`` traceback. ``param`` names the
    option the value came from, so the message points at the right input.
    """
    try:
        normalize_cidr(value)
    except CidrSpecError as exc:
        raise _invalid_cidr(exc, param) from exc


def _check_cidrs(values: list[str], param: str) -> None:
    """Validate a list of CIDR specifications, reporting failures as usage errors.

    Besides invalid values, a list that mixes IPv4 and IPv6 networks is
    rejected: a radix tree is built over a single address family.
    """
    try:
        parse_cidrs(values)
    except (CidrSpecError, RadixSpecError) as exc:
        raise _invalid_cidr(exc, param) from exc


def _check_ip(value: str, param: str) -> str:
    """Validate an ``--contains`` IP address, reporting failures as usage errors.

    The value is stripped first, matching how the command bodies use it; the
    stripped value is returned so callers can pass it straight through. An
    invalid IP is reported as a click usage error (exit code 2) instead of
    silently reporting ``in_network: false``.
    """
    stripped = value.strip()
    try:
        ipaddress.ip_address(stripped)
    except ValueError as exc:
        raise click.BadParameter(str(exc), param_hint=param) from exc
    return stripped


def _invalid_target(exc: ValueError) -> click.BadParameter:
    """Build the click usage error reported for an invalid ``--target`` value."""
    return click.BadParameter(str(exc), param_hint="'--target'")


def _read_stdin_text() -> str:
    """Read the standard input leniently.

    The bytes that are not valid UTF-8 are replaced instead of raising a
    ``UnicodeDecodeError``, which would reach the user as a raw traceback.
    """
    import sys
    data = sys.stdin.buffer.read()
    return data.decode("utf-8", errors="replace")


def _require_utf8(path: str, param_hint: str) -> None:
    """Refuse a credential file that is not valid UTF-8.

    A credential file that holds bytes which are not valid UTF-8 cannot be
    read without changing the credentials it holds, so the command that takes
    one refuses the file instead of auditing or hashing a mangled password.

    Args:
        path: The path of the file.
        param_hint: The option that names the file, e.g. ``"'--file'"``.

    Raises:
        click.BadParameter: If the file is not valid UTF-8.
    """
    if not is_utf8(path):
        raise click.BadParameter(
            "the file is not valid UTF-8", param_hint=param_hint
        )


def _load_json_file(path: str, param_hint: str) -> dict[str, Any]:
    """Load a JSON file that has to hold an object.

    The JSON files of the CLI hold the output of another command, so they are
    read before the command runs. A file that is not valid JSON (or that holds
    something else than an object) is an unusable value for the option, and it
    is reported as a usage error.

    Args:
        path: The path of the file.
        param_hint: The option that names the file, e.g. ``"'--services-file'"``.

    Returns:
        The content of the file.

    Raises:
        click.BadParameter: If the file does not hold a JSON object.
    """
    try:
        data = load_json(path)
    except (OSError, ValueError) as exc:
        raise click.BadParameter(str(exc), param_hint=param_hint) from exc
    if not isinstance(data, dict):
        raise click.BadParameter(
            "the file does not hold a JSON object", param_hint=param_hint
        )
    return data


def _write_output(out_path: str, output: str, message: str | None = None) -> None:
    """Write a report to a file, reporting an unusable path as a usage error.

    The parent directory of ``out_path`` is created when it does not exist, the
    same way ``config --init`` writes its sample file: a report whose directory
    was never created is a path the user meant to use, not a usage error. A
    path that still cannot be written -- a directory, a path whose parent is a
    file, a name the file system refuses -- is reported as a ``--out`` usage
    error instead of reaching the user as a raw traceback.

    Args:
        out_path: The path of the file to write.
        output: The report to write.
        message: The message that confirms the write (defaults to the usual
            "Report written to ..." line).

    Raises:
        click.BadParameter: If the file cannot be written.
    """
    # The parent directory is created when it does not exist, the same way
    # ``config --init`` writes its sample file: a report whose directory was
    # never created is a path the user meant to use, not a usage error.
    try:
        from ethscan.fileio import write_text

        write_text(out_path, output)
    except (OSError, ValueError) as exc:
        raise click.BadParameter(str(exc), param_hint="'--out'") from exc
    click.echo(message or f"Report written to {out_path}")


def _explicit_output_format(
    ctx: click.Context, output_fmt: str | None, fmt: str
) -> str | None:
    """Return the output format explicitly requested, or None for the default.

    ``--output-format`` defaults to ``None``, so any value is explicit. The
    deprecated ``--format`` defaults to ``"json"``, which is also the value
    used when the flag is omitted, so its parameter source decides whether a
    structured format was actually requested. Config-provided defaults count
    as explicit.
    """
    if output_fmt is not None:
        return output_fmt
    source = ctx.get_parameter_source("fmt")
    if source in (
        ParameterSource.COMMANDLINE,
        ParameterSource.ENVIRONMENT,
        ParameterSource.DEFAULT_MAP,
    ):
        return fmt
    return None


def _empty_audit_report(
    fmt: str,
    *,
    min_length: int | None,
    sort_by: str | None,
    sort_desc: bool,
    salt: str | None,
    pepper: str | None,
) -> str:
    """Render a structured report for an empty password list."""
    results = audit_passwords([])
    if fmt == "json":
        return format_audit_report_json(
            [],
            results,
            min_length=min_length,
            sort_by=sort_by,
            sort_desc=sort_desc,
            salt=salt,
            pepper=pepper,
        )
    if fmt == "markdown":
        return format_audit_report_markdown(
            [],
            results,
            min_length=min_length,
            sort_by=sort_by,
            sort_desc=sort_desc,
            salt=salt,
            pepper=pepper,
        )
    return format_audit_report_csv(
        [], results, min_length=min_length, salt=salt, pepper=pepper
    )


def _empty_hash_report(
    fmt: str,
    *,
    algorithm: str | None,
    salt: str | None,
    pepper: str | None,
    iterations: int | None,
    check_digest: str | None,
) -> str:
    """Render a structured report for an empty password list."""
    if check_digest is not None:
        result: dict[str, object] = {
            "password": "",
            "digest": check_digest,
            "algorithm": None,
            "salt": bool(salt),
            "pepper": bool(pepper),
            "iterations": iterations,
            "salt_value": salt,
            "computed": None,
            "match": None,
            "error": "No passwords provided.",
        }
        if fmt == "json":
            return format_check_report_json(result)
        if fmt == "csv":
            return format_check_report_csv(result)
        return format_check_report_markdown(result)
    results = run_hash(
        [],
        algorithm=algorithm or "md5",
        salt=salt,
        pepper=pepper,
        iterations=iterations,
    )
    if fmt == "json":
        return format_hash_report_json(results)
    if fmt == "csv":
        return format_hash_report_csv(results)
    return format_hash_report_markdown(results)


def _validate_enum_target(target: str) -> None:
    """Reject an unusable ``--target`` before reading enumeration wordlists.

    ``subdomains``, ``subtake``, ``dnsbrute`` and ``s3`` (and recon's
    ``--subdomains-wordlist`` path) read a user-supplied wordlist before the
    library normalizes the target. A target that ``urllib.parse`` refuses, or
    that carries a disallowed host or no host, must therefore be rejected here:
    otherwise the wordlist is read (a side effect) and a wordlist read error can
    mask the target-usage error. Validation normalizes the target on the
    ``https://``-prefixed form the modules use, so malformed or empty targets are
    reported as a usage error (exit code 2) before any file I/O; host/path checks
    that are specific to a module remain in that module so existing contracts are
    preserved.
    """
    normalized = target.strip()
    if "://" not in normalized:
        normalized = "https://" + normalized
    try:
        normalize_host(normalized)
    except TargetSpecError as exc:
        # ``normalize_host`` already reports a specific, useful message for a
        # URL that ``urllib.parse`` refuses (e.g. ``"Invalid IPv6 URL"``).
        # Keep that message instead of masking it behind the generic empty-host
        # one. Only rewrite the empty-host message so it quotes the target the
        # user actually supplied (``normalize_host`` quotes the
        # ``https://``-prefixed form it normalized internally).
        if str(exc).startswith("Could not parse host from target"):
            raise TargetSpecError(f"Could not parse host from target {target!r}") from exc
        raise


def _validate_http_target(target: str) -> None:
    """Reject a ``--target`` that is not an ``http``/``https`` URL.

    The web, headers, urlcheck and fuzz commands fetch the target over HTTP.
    ``urllib.request`` also understands other schemes such as ``file:``, so
    without this guard a target like ``file:///etc/passwd`` would be read
    locally instead of rejected. A bare host is normalized to ``https://``
    first, the same way the library normalizes it.

    Raises:
        TargetSpecError: If the target is not a usable http/https URL. The
            command's ``_TargetCommand`` wrapper turns it into a click usage
            error (exit code 2).
    """
    normalized = target.strip()
    if "://" not in normalized:
        normalized = "https://" + normalized
    try:
        ensure_http_url(normalized)
    except TargetSpecError as exc:
        if str(exc).startswith("Could not parse host from target"):
            raise TargetSpecError(f"Could not parse host from target {target!r}") from exc
        raise


def _validate_s3_region(value: str | None) -> str | None:
    """Validate an ``--region`` value for the ``s3`` command.

    The value is either ``all`` (check every known region) or one of the
    regions the tool knows how to build an endpoint for. A region outside
    that set is unusable: it produces an endpoint hostname that cannot
    resolve (``s3.<region>.amazonaws.com``), so probing it only yields DNS
    failures. Unknown regions are reported as a usage error (exit code 2)
    before any network work, the same way every other command reports an
    unusable option value.

    Returns the stripped, lowercased value, or ``None`` when the option was
    not supplied.
    """
    if value is None:
        return None
    original = value
    value = value.strip().lower()
    if not value:
        return None
    if value == "all":
        return value
    valid_regions = {r.lower() for r in S3_REGIONS}
    if value not in valid_regions:
        raise click.UsageError(
            f"Invalid value for '--region': {original!r} is not a known AWS region. "
            f"Valid regions: {', '.join(sorted(S3_REGIONS))}, or 'all'."
        )
    return value


def _validate_dns_resolver(value: str | None, option_name: str) -> str | None:
    """Validate a custom DNS resolver address (IP or DoH https:// URL).

    Returns the stripped value, or None. Raises UsageError for invalid forms.
    """
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if value.lower().startswith("https://"):
        return value
    try:
        ipaddress.ip_address(value)
    except ValueError as exc:
        raise click.UsageError(
            f"Invalid value for '{option_name}': {value!r} is not a valid IP address or https:// resolver URL."
        ) from exc
    else:
        return value


def _validate_api_url(value: str | None, option_name: str) -> str | None:
    """Validate a custom API base URL (--api-url).

    The value is passed straight to ``urlopen`` and would only surface as a
    failed network probe inside the command's own output. Reject an unusable
    value as a usage error (exit code 2) before any network work, the same
    way every other command reports an unusable option value.

    Returns the stripped value, or ``None`` when the option was not supplied.
    """
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    try:
        parsed = urlparse(value)
    except ValueError as exc:
        raise click.UsageError(
            f"Invalid value for '{option_name}': {value!r} is not a valid URL."
        ) from exc
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise click.UsageError(
            f"Invalid value for '{option_name}': {value!r} is not a valid http/https URL."
        )
    return value


def _validate_whois_server(value: str, option_name: str) -> str:
    """Validate a WHOIS server hostname or IP address.

    The value is passed to ``socket.create_connection`` and would only surface
    as a failed network lookup inside the command's own output. Reject an
    unusable value as a usage error (exit code 2) before any network work.

    Returns the stripped, lowercased hostname (or original IP text).
    """
    original = value
    value = value.strip()
    if not value:
        raise click.UsageError(
            f"Invalid value for '{option_name}': {original!r} is not a valid WHOIS server hostname or IP address."
        )
    if "://" in value or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
        raise click.UsageError(
            f"Invalid value for '{option_name}': {original!r} is not a valid WHOIS server hostname or IP address."
        )
    try:
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        return value
    labels = value.rstrip(".").split(".")
    if not labels or any(not label for label in labels):
        raise click.UsageError(
            f"Invalid value for '{option_name}': {original!r} is not a valid WHOIS server hostname or IP address."
        )
    for label in labels:
        if not all(c.isalnum() or c == "-" for c in label) or label.startswith("-") or label.endswith("-"):
            raise click.UsageError(
                f"Invalid value for '{option_name}': {original!r} is not a valid WHOIS server hostname or IP address."
            )
    return value.rstrip(".").lower()


def _check_config_path(path: str) -> None:
    """Refuse an explicit ``--config`` path that cannot name a config file.

    A path the user hands to ``--config`` must name a file. A path that does
    not exist, that is a directory, or that is unreadable is an unusable value
    for the option: it is reported as a click usage error (exit code 2) with
    the ``--config`` hint, instead of being silently ignored while the loader
    falls back to the standard search paths.

    A path that exists but cannot be parsed is reported later, by
    ``load_config``, as a ``_parse_error`` warning; this check is only about
    the path the user named.

    Args:
        path: The path supplied on the ``--config`` command-line option.

    Raises:
        click.BadParameter: If the path does not name a usable file.
    """
    if not os.path.exists(path):
        raise click.BadParameter(
            f"the config file does not exist: {path}", param_hint="'--config'"
        )
    if not os.path.isfile(path):
        raise click.BadParameter(
            f"the config path is not a file: {path}", param_hint="'--config'"
        )
    if not os.access(path, os.R_OK):
        raise click.BadParameter(
            f"the config file is not readable: {path}", param_hint="'--config'"
        )


@cli.command()
@click.option("--target", required=True, help="Target host or IP address")
@click.option(
    "--ports",
    default="common",
    help="Ports to scan: 'common', 'all', or comma-separated list/ranges (e.g., '80,443,8000-9000')",
)
@click.option(
    "--protocol",
    "protocol",
    type=click.Choice(["tcp", "udp", "both"]),
    default="tcp",
    help="Protocol to scan: tcp, udp, or both (default: tcp).",
)
@click.option(
    "--profile",
    type=click.Choice(["fast", "normal", "full"]),
    help="Scan profile: fast (top ~18 ports), normal (common ports), full (1-1024 + common). Overrides --ports, --timeout, --workers unless explicitly set.",
)
@click.option("--timeout", default=1.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option("--workers", default=100, type=click.IntRange(min=1, max=MAX_WORKERS), help="Maximum concurrent workers")
@click.option(
    "--service-detect/--no-service-detect",
    "service_detect",
    default=False,
    help="Attempt to grab service banners for open ports (TCP only).",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format: json, markdown, or csv.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Deprecated alias for --output-format.",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
@click.option(
    "--open-only/--no-open-only",
    "open_only",
    default=False,
    help="Filter scan results to open ports only (JSON, Markdown, and CSV output).",
)
@click.pass_context
def scan(ctx: click.Context, target: str, ports: str, protocol: str, profile: str | None, timeout: float, workers: int, service_detect: bool, output_fmt: str | None, fmt: str, out_path: str | None, open_only: bool) -> None:
    """Run a port scan against TARGET."""
    check_target_host(target)
    check_target_port(target)
    host = normalize_host(target)
    if profile:
        defaults = get_profile_defaults(profile)
        port_list = _resolve_ports(ports, profile=profile)
        timeout_source = ctx.get_parameter_source("timeout")
        workers_source = ctx.get_parameter_source("workers")
        timeout_explicit = timeout_source in (ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT, ParameterSource.DEFAULT_MAP)
        workers_explicit = workers_source in (ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT, ParameterSource.DEFAULT_MAP)
        if not timeout_explicit:
            timeout = defaults["timeout"]
        if not workers_explicit:
            workers = defaults["workers"]
    else:
        port_list = _resolve_ports(ports)

    scan_details = []
    open_ports = []
    udp_details = []
    udp_open_ports = []

    if protocol in ("tcp", "both"):
        if service_detect:
            results = scan_ports_with_service(host, port_list, timeout=timeout, max_workers=workers, service_detect=True)
            open_ports = [port for port, is_open, _ in results if is_open]
            scan_details = [{"port": port, "open": is_open, "banner": banner} for port, is_open, banner in results]
        else:
            simple_results = scan_ports(host, port_list, timeout=timeout, max_workers=workers)
            open_ports = [port for port, is_open in simple_results if is_open]
            scan_details = [{"port": port, "open": is_open, "protocol": "tcp"} for port, is_open in simple_results]

    if protocol in ("udp", "both"):
        udp_results = scan_udp_ports(host, port_list, timeout=timeout, max_workers=workers)
        udp_open_ports = [port for port, is_open in udp_results if is_open]
        udp_details = [{"port": port, "open": is_open, "protocol": "udp"} for port, is_open in udp_results]

    # Merge results
    all_details = scan_details + udp_details
    all_open_ports = open_ports + udp_open_ports

    if open_only:
        all_details = [d for d in all_details if d["open"]]

    # Prepare structured output for formatters
    scan_data = {
        "target": target,
        "host": host,
        "timeout": timeout,
        "ports_scanned": len(port_list) * (2 if protocol == "both" else 1),
        "open_ports": all_open_ports,
        "details": all_details,
        "open_only": open_only,
        "service_detect": service_detect,
        "protocol": protocol,
    }

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_scan_report_json(scan_data)
    elif chosen_format == "markdown":
        output = format_scan_report_markdown(scan_data)
    else:
        output = format_scan_report_csv(scan_data)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to a file containing one password per line. If omitted, reads stdin.",
)
@click.option(
    "--min-length",
    "min_length",
    type=click.IntRange(min=1),
    help="Flag passwords shorter than this length as too short.",
)
@click.option(
    "--salt",
    help="Salt prepended to each password before evaluation (for salted password auditing).",
)
@click.option(
    "--pepper",
    help="Pepper used as HMAC key for peppered password evaluation (requires hashlib-backed algorithm).",
)
@click.option(
    "--algorithm",
    type=click.Choice(["md5", "sha1", "sha256", "sha512"], case_sensitive=False),
    default="sha256",
    help="Hash algorithm for salted/peppered evaluation (default: sha256).",
)
@click.option(
    "--sort",
    "sort_by",
    type=click.Choice(["score", "verdict", "length"]),
    default=None,
    help="Sort audit results by score, verdict, or length.",
)
@click.option(
    "--sort-desc/--sort-asc",
    "sort_desc",
    default=True,
    help="Sort direction: descending (default) or ascending.",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format: json, markdown, or csv.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Deprecated alias for --output-format.",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
@click.pass_context
def audit(
    ctx: click.Context,
    file: str,
    min_length: int | None,
    salt: str | None,
    pepper: str | None,
    algorithm: str,
    sort_by: str | None,
    sort_desc: bool,
    output_fmt: str | None,
    fmt: str,
    out_path: str,
) -> None:
    """Audit passwords for strength and common weaknesses."""
    if file:
        _require_utf8(file, "'--file'")
        passwords = ethscan.fileio.read_lines(file, skip_comments=False)
    else:
        passwords = [line.strip() for line in _read_stdin_text().split("\n") if line.strip()]

    if not passwords:
        if out_path:
            raise click.UsageError(
                "--out cannot be used with no input: there is no audit report "
                "to write when no passwords are provided."
            )
        explicit_fmt = _explicit_output_format(ctx, output_fmt, fmt)
        if explicit_fmt is None:
            click.echo("No passwords provided.")
            return
        click.echo(
            _empty_audit_report(
                explicit_fmt,
                min_length=min_length,
                sort_by=sort_by,
                sort_desc=sort_desc,
                salt=salt,
                pepper=pepper,
            )
        )
        return

    results = audit_passwords(
        passwords,
        min_length=min_length,
        sort_by=sort_by,
        sort_desc=sort_desc,
        salt=salt,
        pepper=pepper,
        algorithm=algorithm,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_audit_report_json(
            passwords,
            results,
            min_length=min_length,
            sort_by=sort_by,
            sort_desc=sort_desc,
            salt=salt,
            pepper=pepper,
        )
    elif chosen_format == "markdown":
        output = format_audit_report_markdown(
            passwords,
            results,
            min_length=min_length,
            sort_by=sort_by,
            sort_desc=sort_desc,
            salt=salt,
            pepper=pepper,
        )
    else:
        output = format_audit_report_csv(passwords, results, min_length=min_length, salt=salt, pepper=pepper)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target URL (e.g. https://example.com)")
@click.option(
    "--ports",
    default="common",
    help="Ports to scan: 'common', 'all', or comma-separated list/ranges (e.g., '80,443,8000-9000')",
)
@click.option(
    "--profile",
    type=click.Choice(["fast", "normal", "full"]),
    help="Scan profile: fast (top ~18 ports), normal (common ports), full (1-1024 + common). Overrides --ports, --timeout, --workers unless explicitly set.",
)
@click.option("--timeout", default=1.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option("--workers", default=100, type=click.IntRange(min=1, max=MAX_WORKERS), help="Maximum concurrent workers")
@click.option(
    "--audit-file",
    "audit_file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to a file containing one password per line for password audit",
)
@click.option(
    "--min-length",
    "min_length",
    type=click.IntRange(min=1),
    default=None,
    help="Flag passwords shorter than this length as too short (passed to the embedded audit).",
)
@click.option(
    "--salt",
    help="Salt prepended to each password before audit evaluation (for salted password auditing).",
)
@click.option(
    "--pepper",
    help="Pepper used as HMAC key for peppered password audit evaluation (requires hashlib-backed algorithm).",
)
@click.option(
    "--algorithm",
    type=click.Choice(["md5", "sha1", "sha256", "sha512"], case_sensitive=False),
    default="sha256",
    help="Hash algorithm for salted/peppered audit evaluation (default: sha256).",
)
@click.option(
    "--open-only/--no-open-only",
    "open_only",
    default=False,
    help="Filter scan results to open ports only (JSON, Markdown, and CSV output).",
)
@click.option(
    "--sort",
    "sort_by",
    type=click.Choice(["score", "verdict", "length"]),
    default=None,
    help="Sort audit (password) results by score, verdict, or length.",
)
@click.option(
    "--sort-desc/--sort-asc",
    "sort_desc",
    default=True,
    help="Sort direction: descending (default) or ascending.",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format: json, markdown, or csv.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Deprecated alias for --output-format.",
)
@click.option(
    "--output",
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
@click.pass_context
def report(
    ctx: click.Context,
    target: str,
    ports: str,
    profile: str | None,
    timeout: float,
    workers: int,
    audit_file: str,
    min_length: int | None,
    salt: str | None,
    pepper: str | None,
    algorithm: str,
    open_only: bool,
    sort_by: str | None,
    sort_desc: bool,
    output_fmt: str | None,
    fmt: str,
    out_path: str,
) -> None:
    """Generate a report combining port scan and password audit results."""
    _validate_enum_target(target)
    host = normalize_host(target)
    if audit_file:
        _require_utf8(audit_file, "'--audit-file'")
    timeout_source = ctx.get_parameter_source("timeout")
    workers_source = ctx.get_parameter_source("workers")
    timeout_explicit = timeout_source in (ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT, ParameterSource.DEFAULT_MAP)
    workers_explicit = workers_source in (ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT, ParameterSource.DEFAULT_MAP)
    try:
        report_data = run_report(
            host,
            ports,
            timeout=timeout,
            workers=workers,
            audit_file=audit_file,
            min_length=min_length,
            profile=profile,
            open_only=open_only,
            sort_by=sort_by,
            sort_desc=sort_desc,
            salt=salt,
            pepper=pepper,
            algorithm=algorithm,
            timeout_explicit=timeout_explicit,
            workers_explicit=workers_explicit,
        )
    except PortSpecError as exc:
        raise _invalid_ports(exc) from exc

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_report_json(report_data)
    elif chosen_format == "markdown":
        output = format_report_markdown(report_data)
    else:
        output = format_report_csv(report_data)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target URL (e.g. https://example.com)")
@click.option(
    "--checks",
    default="headers,info_disclosure,ssl",
    help="Comma-separated list of checks: headers, info_disclosure, ssl",
)
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="Request timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def web(target: str, checks: str, timeout: float, fmt: str, output_fmt: str | None, out_path: str) -> None:
    """Run web application security checks against TARGET."""
    check_list = [c.strip() for c in checks.split(",") if c.strip()]
    valid = {"headers", "info_disclosure", "ssl"}
    unknown = [c for c in check_list if c not in valid]
    if unknown:
        raise click.UsageError(
            f"Unknown checks: {', '.join(unknown)}. "
            f"Valid checks: {', '.join(sorted(valid))}"
        )
    if not check_list:
        raise click.UsageError(
            "At least one check is required (headers, info_disclosure, ssl)."
        )

    _validate_http_target(target)
    results = run_web_checks(target, check_list, timeout=timeout)

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_web_report_json(results)
    elif chosen_format == "csv":
        output = format_web_report_csv(results)
    else:
        output = format_web_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target URL (e.g. https://example.com)")
@click.option(
    "--wordlist",
    "wordlist_path",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to wordlist file (one path per line). Uses built-in default if omitted.",
)
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="Request timeout in seconds")
@click.option(
    "--workers",
    default=1,
    type=click.IntRange(min=1),
    help="Number of concurrent workers (default: 1).",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def fuzz(
    target: str,
    wordlist_path: str,
    timeout: float,
    workers: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str,
) -> None:
    """Run HTTP fuzzing against TARGET using a wordlist of paths."""
    _validate_http_target(target)
    _validate_enum_target(target)
    wordlist = load_wordlist(wordlist_path) if wordlist_path else None

    results = run_fuzz(target, wordlist=wordlist, timeout=timeout, workers=workers)

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_fuzz_report_json(results)
    elif chosen_format == "csv":
        output = format_fuzz_report_csv(results)
    else:
        output = format_fuzz_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target domain or URL (e.g. example.com or https://example.com)",
)
@click.option(
    "--wordlist",
    "wordlist_path",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to wordlist file (one subdomain per line). Uses built-in default if omitted.",
)
@click.option(
    "--resolver",
    help="Custom DNS resolver IP address (requires dnspython)",
)
@click.option(
    "--recursive/--no-recursive",
    default=False,
    help="Enable recursive subdomain enumeration (discover subdomains of resolved subdomains).",
)
@click.option(
    "--max-depth",
    default=2,
    type=click.IntRange(min=1),
    help="Maximum recursion depth for recursive enumeration (default: 2).",
)
@click.option("--timeout", default=2.0, type=_FiniteFloatRange(min=0.001), help="DNS resolution timeout in seconds")
@click.option(
    "--workers",
    default=50,
    type=click.IntRange(min=1),
    help="Maximum concurrent DNS resolution workers",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def subdomains(
    target: str,
    wordlist_path: str,
    resolver: str | None,
    recursive: bool,
    max_depth: int,
    timeout: float,
    workers: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str,
) -> None:
    """Enumerate subdomains for TARGET."""
    _validate_enum_target(target)
    resolver = _validate_dns_resolver(resolver, "--resolver")
    subdomains_list = (
        load_subdomain_wordlist(wordlist_path) if wordlist_path else None
    )

    results = run_subdomains(
        target,
        subdomains=subdomains_list,
        timeout=timeout,
        max_workers=workers,
        resolver=resolver,
        recursive=recursive,
        max_depth=max_depth,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_subdomains_report_json(results)
    elif chosen_format == "csv":
        output = format_subdomains_report_csv(results)
    else:
        output = format_subdomains_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target domain or URL (e.g. example.com or https://example.com)",
)
@click.option(
    "--wordlist",
    "wordlist_path",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to wordlist file (one subdomain per line). Uses built-in default if omitted.",
)
@click.option(
    "--resolver",
    help="Custom DNS resolver IP address (requires dnspython)",
)
@click.option("--timeout", default=2.0, type=_FiniteFloatRange(min=0.001), help="DNS resolution timeout in seconds")
@click.option(
    "--workers",
    default=50,
    type=click.IntRange(min=1),
    help="Maximum concurrent DNS resolution workers",
)
@click.option("--http-timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="HTTP request timeout for fingerprinting in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format: json, markdown, or csv.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Deprecated alias for --output-format.",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def subtake(
    target: str,
    wordlist_path: str | None,
    resolver: str | None,
    timeout: float,
    workers: int,
    http_timeout: float,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Detect subdomain takeover vulnerabilities for TARGET."""
    _validate_enum_target(target)
    resolver = _validate_dns_resolver(resolver, "--resolver")
    subdomains_list = (
        load_subdomain_wordlist(wordlist_path) if wordlist_path else None
    )

    results = run_subtake(
        target,
        subdomains=subdomains_list,
        timeout=timeout,
        max_workers=workers,
        resolver=resolver,
        http_timeout=http_timeout,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_subtake_report_json(results)
    elif chosen_format == "markdown":
        output = format_subtake_report_markdown(results)
    else:
        output = format_subtake_report_csv(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target URL (e.g. https://example.com)")
@click.option(
    "--server",
    default="whois.iana.org",
    help="WHOIS server to query (default: whois.iana.org)",
)
@click.option("--port", default=43, type=click.IntRange(0, 65535), help="WHOIS server port (default: 43)")
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--recursive/--no-recursive",
    default=False,
    help="Enable recursive WHOIS queries: follow referral servers extracted from "
    "each response (e.g. from whois.iana.org to the registrar's WHOIS server).",
)
@click.option(
    "--max-depth",
    default=2,
    type=click.IntRange(min=1),
    help="Maximum recursive hops when --recursive is enabled (default: 2).",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def whois(
    target: str,
    server: str,
    port: int,
    timeout: float,
    recursive: bool,
    max_depth: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str,
) -> None:
    """Run a WHOIS lookup for TARGET."""
    server = _validate_whois_server(server, "--server")
    results = run_whois(
        target,
        server=server,
        port=port,
        timeout=timeout,
        recursive=recursive,
        max_depth=max_depth,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_whois_report_json(results)
    elif chosen_format == "csv":
        output = format_whois_report_csv(results)
    else:
        output = format_whois_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target URL (e.g. https://example.com)")
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="Request timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def headers(target: str, timeout: float, fmt: str, output_fmt: str | None, out_path: str) -> None:
    """Run security headers check against TARGET."""
    _validate_http_target(target)
    results = run_headers(target, timeout=timeout)

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_headers_report_json(results)
    elif chosen_format == "csv":
        output = format_headers_report_csv(results)
    else:
        output = format_headers_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target URL (e.g. https://example.com)")
@click.option(
    "--types",
    "record_types",
    default="A,AAAA",
    help="Comma-separated list of DNS record types: A, AAAA, MX, NS, TXT, CNAME, SOA",
)
@click.option(
    "--server",
    help="Custom DNS resolver IP address (requires dnspython)",
)
@click.option("--timeout", default=2.0, type=_FiniteFloatRange(min=0.001), help="Resolution timeout in seconds")
@click.option(
    "--workers",
    default=1,
    type=click.IntRange(min=1),
    help="Number of concurrent workers for parallel record type resolution (default: 1).",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv). Overrides --format.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def dns(
    target: str,
    record_types: str,
    server: str | None,
    timeout: float,
    workers: int,
    output_fmt: str | None,
    fmt: str,
    out_path: str | None,
) -> None:
    """Enumerate DNS records for TARGET."""
    server = _validate_dns_resolver(server, "--server")
    types_list = [t.strip().upper() for t in record_types.split(",") if t.strip()]
    valid_types = {"A", "AAAA", "MX", "NS", "TXT", "CNAME", "SOA"}
    unknown = [t for t in types_list if t not in valid_types]
    if unknown:
        raise click.UsageError(
            f"Unknown record types: {', '.join(unknown)}. "
            f"Valid types: {', '.join(sorted(valid_types))}"
        )

    results = run_dns(target, record_types=types_list, server=server, timeout=timeout, workers=workers)

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_dns_report_json(results)
    elif chosen_format == "markdown":
        output = format_dns_report_markdown(results)
    else:
        output = format_dns_report_csv(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target domain, IP address, or URL (e.g. example.com, 8.8.8.8, https://example.com)",
)
@click.option(
    "--types",
    "record_types",
    help="Comma-separated list of DNS record types: A, AAAA, CNAME, PTR. "
    "Defaults to A,AAAA,CNAME for domains; PTR for IP addresses.",
)
@click.option(
    "--server",
    help="Custom DNS resolver IP address (requires dnspython)",
)
@click.option("--timeout", default=2.0, type=_FiniteFloatRange(min=0.001), help="Resolution timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def resolve(
    target: str,
    record_types: str | None,
    server: str | None,
    timeout: float,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Perform forward/reverse DNS resolution for TARGET."""
    server = _validate_dns_resolver(server, "--server")
    types_list = None
    if record_types:
        types_list = [t.strip().upper() for t in record_types.split(",") if t.strip()]
        valid_types = {"A", "AAAA", "CNAME", "PTR"}
        unknown = [t for t in types_list if t not in valid_types]
        if unknown:
            raise click.UsageError(
                f"Unknown record types: {', '.join(unknown)}. "
                f"Valid types: {', '.join(sorted(valid_types))}"
            )

    results = run_resolve(target, record_types=types_list, server=server, timeout=timeout)

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_resolve_report_json(results)
    elif chosen_format == "csv":
        output = format_resolve_report_csv(results)
    else:
        output = format_resolve_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target domain or URL (e.g. example.com or https://example.com)",
)
@click.option(
    "--ns",
    "nameservers_option",
    help="Comma-separated authoritative nameservers for AXFR attempts "
    "(discovered via NS lookup if omitted; requires dnspython).",
)
@click.option(
    "--wordlist",
    "wordlist_path",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to wordlist file (one subdomain per line). Uses built-in default if omitted.",
)
@click.option(
    "--resolver",
    help="Custom DNS resolver IP address (requires dnspython)",
)
@click.option(
    "--recursive/--no-recursive",
    default=False,
    help="Enable recursive AXFR attempts against nameservers discovered in zone transfers.",
)
@click.option(
    "--max-depth",
    default=2,
    type=click.IntRange(min=1),
    help="Maximum recursion depth for recursive AXFR (default: 2).",
)
@click.option("--timeout", default=2.0, type=_FiniteFloatRange(min=0.001), help="DNS timeout in seconds")
@click.option(
    "--workers",
    default=50,
    type=click.IntRange(min=1),
    help="Maximum concurrent DNS resolution workers",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def dnsbrute(
    target: str,
    nameservers_option: str | None,
    wordlist_path: str | None,
    resolver: str | None,
    recursive: bool,
    max_depth: int,
    timeout: float,
    workers: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Attempt AXFR zone transfer and brute-force subdomains for TARGET."""
    _validate_enum_target(target)
    resolver = _validate_dns_resolver(resolver, "--resolver")
    nameservers = (
        [_validate_whois_server(ns.strip(), "--ns") for ns in nameservers_option.split(",") if ns.strip()]
        if nameservers_option
        else None
    )
    wordlist = load_subdomain_wordlist(wordlist_path) if wordlist_path else None

    results = run_dnsbrute(
        target,
        nameservers=nameservers,
        subdomains=wordlist,
        timeout=timeout,
        max_workers=workers,
        resolver=resolver,
        recursive=recursive,
        max_depth=max_depth,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_dnsbrute_report_json(results)
    elif chosen_format == "csv":
        output = format_dnsbrute_report_csv(results)
    else:
        output = format_dnsbrute_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target host or URL (e.g. example.com or https://example.com)")
@click.option("--port", default=443, type=click.IntRange(0, 65535), help="TLS port (default: 443)")
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def ssl(target: str, port: int, timeout: float, fmt: str, output_fmt: str | None, out_path: str) -> None:
    """Inspect the SSL/TLS certificate for TARGET."""
    results = run_ssl(target, port=port, timeout=timeout)

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_ssl_report_json(results)
    elif chosen_format == "csv":
        output = format_ssl_report_csv(results)
    else:
        output = format_ssl_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target host or URL (e.g. example.com or https://example.com)")
@click.option("--port", default=443, type=click.IntRange(0, 65535), help="TLS port (default: 443)")
@click.option(
    "--versions",
    default="TLSv1,TLSv1_1,TLSv1_2,TLSv1_3",
    help="Comma-separated list of TLS versions to test (e.g. 'TLSv1_2,TLSv1_3')",
)
@click.option(
    "--ciphers",
    "cipher_option",
    help="Comma-separated list of cipher suites to test. Defaults to a built-in common list.",
)
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option("--workers", default=10, type=click.IntRange(min=1), help="Maximum concurrent probe workers")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def tls(
    target: str,
    port: int,
    versions: str,
    cipher_option: str | None,
    timeout: float,
    workers: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Enumerate supported TLS protocol versions and cipher suites for TARGET."""
    version_list = [v.strip() for v in versions.split(",") if v.strip()]
    cipher_list = (
        [c.strip() for c in cipher_option.split(",") if c.strip()]
        if cipher_option
        else None
    )

    try:
        results = run_tls(
            target,
            port=port,
            timeout=timeout,
            versions=cast(list[VersionSpec] | None, version_list),
            ciphers=cipher_list,
            max_workers=workers,
        )
    except ValueError as exc:
        if isinstance(exc, TargetSpecError):
            raise
        # A TLS version or cipher the tool does not support is an unusable
        # option value: report it as a usage error (exit code 2) with the
        # usage banner, the same way every other command reports an unusable
        # option value, instead of a bare "Error:" line and exit 0.
        raise click.UsageError(str(exc)) from exc

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_tls_report_json(results)
    elif chosen_format == "csv":
        output = format_tls_report_csv(results)
    else:
        output = format_tls_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target host or URL (e.g. example.com or https://example.com)")
@click.option(
    "--ports",
    help="Ports to scan: 'common', 'all', or comma-separated list/ranges "
    "(e.g., '21,22,80,443,8000-9000'). Defaults to common ports.",
)
@click.option(
    "--profile",
    type=click.Choice(["fast", "normal", "full"]),
    help="Scan profile: fast (top ~18 ports), normal (common ports), full (1-1024 + common). Overrides --ports, --timeout, --workers unless explicitly set.",
)
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option("--workers", default=50, type=click.IntRange(min=1), help="Maximum concurrent workers")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format: json, markdown, or csv.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Deprecated alias for --output-format.",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
@click.pass_context
def service(ctx: click.Context, target: str, ports: str | None, profile: str | None, timeout: float, workers: int, output_fmt: str | None, fmt: str, out_path: str | None) -> None:
    """Detect services and grab banners on open ports (nmap-style)."""
    port_list = None
    if profile:
        defaults = get_profile_defaults(profile)
        if ports:
            port_list = _resolve_ports(ports, profile=profile)
        else:
            port_list = get_profile_ports(profile)
        timeout_source = ctx.get_parameter_source("timeout")
        workers_source = ctx.get_parameter_source("workers")
        timeout_explicit = timeout_source in (ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT, ParameterSource.DEFAULT_MAP)
        workers_explicit = workers_source in (ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT, ParameterSource.DEFAULT_MAP)
        if not timeout_explicit:
            timeout = defaults["timeout"]
        if not workers_explicit:
            workers = defaults["workers"]
    elif ports:
        port_list = _resolve_ports(ports)

    results = run_service(target, ports=port_list, timeout=timeout, max_workers=workers)

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_service_report_json(results)
    elif chosen_format == "markdown":
        output = format_service_report_markdown(results)
    else:
        output = format_service_report_csv(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target host or URL (e.g. example.com or https://example.com)",
)
@click.option(
    "--ports",
    help="Ports to scan for vulnerability checks: 'common', 'all', or "
    "comma-separated list/ranges (e.g., '21,22,80'). Defaults to common ports.",
)
@click.option(
    "--services-file",
    "services_file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="JSON file with 'service' command output (skips live detection).",
)
@click.option(
    "--tls-file",
    "tls_file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="JSON file with 'tls' command output to check protocol/cipher "
    "weaknesses.",
)
@click.option(
    "--ssl-file",
    "ssl_file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="JSON file with 'ssl' command output to check certificate "
    "weaknesses.",
)
@click.option(
    "--severity",
    type=click.Choice(["low", "medium", "high", "critical"]),
    help="Only report findings with the given severity.",
)
@click.option(
    "--min-severity",
    "min_severity",
    type=click.Choice(["low", "medium", "high", "critical"]),
    help="Drop findings below this severity threshold (e.g. --min-severity high).",
)
@click.option(
    "--recursive/--no-recursive",
    default=False,
    help="Enable recursive scanning of hosts discovered in service banners.",
)
@click.option(
    "--max-depth",
    default=2,
    type=click.IntRange(min=1),
    help="Maximum recursion depth for recursive scanning (default: 2).",
)
@click.option(
    "--salt",
    help="Salt prepended to each service banner before vulnerability matching (for salted vulnerability signatures).",
)
@click.option(
    "--pepper",
    help="Pepper used as HMAC key for peppered banner matching (requires hashlib-backed algorithm).",
)
@click.option(
    "--algorithm",
    type=click.Choice(["md5", "sha1", "sha256", "sha512"], case_sensitive=False),
    default="sha256",
    help="Hash algorithm for salted/peppered banner matching (default: sha256).",
)
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option("--workers", default=50, type=click.IntRange(min=1), help="Maximum concurrent workers")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format: json, markdown, or csv.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Deprecated alias for --output-format.",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def vuln(
    target: str,
    ports: str | None,
    services_file: str | None,
    tls_file: str | None,
    ssl_file: str | None,
    severity: str | None,
    min_severity: str | None,
    recursive: bool,
    max_depth: int,
    salt: str | None,
    pepper: str | None,
    algorithm: str,
    timeout: float,
    workers: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Check TARGET for known service, protocol, and certificate vulnerabilities."""
    _validate_enum_target(target)
    services = None
    if services_file:
        services = _load_json_file(services_file, "'--services-file'")

    tls_data = None
    if tls_file:
        tls_data = _load_json_file(tls_file, "'--tls-file'")

    certificate = None
    if ssl_file:
        certificate = _load_json_file(ssl_file, "'--ssl-file'")

    port_list = None
    if ports:
        port_list = _resolve_ports(ports)

    results = run_vuln(
        target,
        ports=port_list,
        timeout=timeout,
        max_workers=workers,
        services=services,
        tls=tls_data,
        certificate=certificate,
        severity=severity,
        min_severity=min_severity,
        recursive=recursive,
        max_depth=max_depth,
        salt=salt,
        pepper=pepper,
        algorithm=algorithm,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_vuln_report_json(results)
    elif chosen_format == "markdown":
        output = format_vuln_report_markdown(results)
    else:
        output = format_vuln_report_csv(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target URL (e.g. https://example.com)")
@click.option(
    "--checks",
    default="headers,info_disclosure,ssl",
    help="Comma-separated list of web checks: headers, info_disclosure, ssl",
)
@click.option(
    "--wordlist",
    "wordlist_path",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to wordlist file for fuzzing (one path per line). Uses built-in default if omitted.",
)
@click.option(
    "--fuzz-paths/--no-fuzz-paths",
    default=True,
    help="Enable/disable HTTP path fuzzing (default: enabled)",
)
@click.option("--port", default=443, type=click.IntRange(0, 65535), help="TLS port for SSL certificate inspection (default: 443)")
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="Request timeout in seconds")
@click.option("--workers", default=10, type=click.IntRange(min=1), help="Maximum concurrent workers for fuzzing")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def urlcheck(
    target: str,
    checks: str,
    wordlist_path: str | None,
    fuzz_paths: bool,
    port: int,
    timeout: float,
    workers: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run consolidated web assessment (headers, info disclosure, SSL, fuzzing, cert inspection)."""
    check_list = [c.strip() for c in checks.split(",") if c.strip()]
    valid = {"headers", "info_disclosure", "ssl"}
    unknown = [c for c in check_list if c not in valid]
    if unknown:
        raise click.UsageError(
            f"Unknown checks: {', '.join(unknown)}. "
            f"Valid checks: {', '.join(sorted(valid))}"
        )
    if not check_list:
        raise click.UsageError(
            "At least one check is required (headers, info_disclosure, ssl)."
        )

    _validate_http_target(target)
    _validate_enum_target(target)
    wordlist = load_fuzz_wordlist(wordlist_path) if wordlist_path else None

    results = run_urlcheck(
        target,
        check_list,
        wordlist=wordlist,
        fuzz_paths=fuzz_paths,
        port=port,
        timeout=timeout,
        workers=workers,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_urlcheck_report_json(results)
    elif chosen_format == "csv":
        output = format_urlcheck_report_csv(results)
    else:
        output = format_urlcheck_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target host or URL (e.g. ftp.example.com or ssh.example.com)",
)
@click.option(
    "--protocol",
    type=click.Choice(["ftp", "ssh"]),
    default="ftp",
    help="Protocol to brute force (default: ftp)",
)
@click.option(
    "--port",
    default=None,
    type=click.IntRange(0, 65535),
    help="Target port (default: 21 for ftp, 22 for ssh)",
)
@click.option(
    "--user-file",
    "user_file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to usernames wordlist (one per line). Uses built-in default if omitted.",
)
@click.option(
    "--pass-file",
    "pass_file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to passwords wordlist (one per line). Uses built-in default if omitted.",
)
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option("--workers", default=10, type=click.IntRange(min=1), help="Maximum concurrent workers")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format: json, markdown, or csv (credential dump).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Deprecated alias for --output-format.",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def brute(
    target: str,
    protocol: str,
    port: int | None,
    user_file: str | None,
    pass_file: str | None,
    timeout: float,
    workers: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Brute-force FTP or SSH login credentials against TARGET."""
    _validate_enum_target(target)
    if user_file:
        _require_utf8(user_file, "'--user-file'")
    if pass_file:
        _require_utf8(pass_file, "'--pass-file'")
    usernames = load_cred_wordlist(user_file) if user_file else None
    passwords = load_cred_wordlist(pass_file) if pass_file else None

    results = run_brute(
        target,
        protocol=protocol,
        usernames=usernames,
        passwords=passwords,
        port=port,
        timeout=timeout,
        max_workers=workers,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_brute_report_json(results)
    elif chosen_format == "markdown":
        output = format_brute_report_markdown(results)
    else:
        output = format_brute_report_csv(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target host or URL (e.g. example.com or https://example.com)",
)
@click.option(
    "--ports",
    help="Ports to probe: 'common', 'all', or comma-separated list/ranges "
    "(e.g., '22,80,443'). Defaults to common ports.",
)
@click.option(
    "--banners-file",
    "banners_file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="JSON file with 'service' command output (port -> banner mapping) to cross-reference OS signatures.",
)
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option("--workers", default=10, type=click.IntRange(min=1), help="Maximum concurrent probe workers")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def osdetect(
    target: str,
    ports: str | None,
    banners_file: str | None,
    timeout: float,
    workers: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Fingerprint the target operating system using TCP/IP stack behavior."""
    _validate_enum_target(target)
    port_list = None
    if ports:
        port_list = _resolve_ports(ports)

    banners = None
    if banners_file:
        services = _load_json_file(banners_file, "'--banners-file'")
        banners = {}
        results = services.get("results")
        if results is None:
            results = []
        elif not isinstance(results, list):
            # The banners file holds no 'results' list. The error report must
            # carry the same shape as a normal run_osdetect result so that the
            # JSON, Markdown and CSV formatters can all render it without
            # raising (the Markdown formatter indexes data['host'] and
            # data['ports_probed'] directly).
            error_report: dict[str, object] = {
                "target": target,
                "host": None,
                "timeout": timeout,
                "ports_probed": 0,
                "probes": [],
                "inferred_os": [],
                "os_matches": [],
                "inferred_os_count": 0,
                "banners_provided": False,
                "notes": ["Banners data holds no 'results' list"],
            }
            chosen_format = output_fmt if output_fmt is not None else fmt
            if chosen_format == "json":
                output = format_osdetect_report_json(error_report)
            elif chosen_format == "csv":
                output = format_osdetect_report_csv(error_report)
            else:
                output = format_osdetect_report_markdown(error_report)
            if out_path:
                _write_output(out_path, output)
            else:
                click.echo(output)
            return
        for entry in results:
            if not isinstance(entry, dict):
                continue
            port = entry.get("port")
            banner = entry.get("banner")
            if (
                isinstance(port, int)
                and not isinstance(port, bool)
                and isinstance(banner, str)
                and banner
            ):
                banners[port] = banner

    results = run_osdetect(
        target,
        ports=port_list,
        timeout=timeout,
        max_workers=workers,
         banners=banners,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_osdetect_report_json(results)
    elif chosen_format == "csv":
        output = format_osdetect_report_csv(results)
    else:
        output = format_osdetect_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target host or URL (e.g. example.com or https://example.com)",
)
@click.option("--port", default=80, type=click.IntRange(0, 65535), help="Target TCP port for SYN probes (default: 80)")
@click.option(
    "--max-hops",
    "max_hops",
    default=30,
    type=click.IntRange(min=1, max=128),
    help="Maximum TTL / hops to probe (default: 30, max: 128)",
)
@click.option(
    "--probes-per-hop",
    "probes_per_hop",
    default=3,
    type=click.IntRange(min=1, max=1000),
    help="Number of probes per hop for RTT averaging (default: 3, max: 1000)",
)
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Per-probe timeout in seconds")
@click.option(
    "--recursive/--no-recursive",
    default=False,
    help="Recursively trace routes to intermediate hops (default: off)",
)
@click.option(
    "--max-depth",
    default=2,
    type=click.IntRange(min=1),
    help="Maximum recursion depth for recursive tracing (default: 2)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def trace(
    target: str,
    port: int,
    max_hops: int,
    probes_per_hop: int,
    timeout: float,
    recursive: bool,
    max_depth: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run TCP traceroute against TARGET using TTL-incremented SYN probes."""
    results = run_trace(
        target,
        port=port,
        max_hops=max_hops,
        timeout=timeout,
        probes_per_hop=probes_per_hop,
        recursive=recursive,
         max_depth=max_depth,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_trace_report_json(results)
    elif chosen_format == "csv":
        output = format_trace_report_csv(results)
    else:
        output = format_trace_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target host or URL (e.g. example.com or https://example.com)",
)
@click.option(
    "--count",
    default=4,
    type=click.IntRange(min=1),
    help="Number of echo requests to send (default: 4)",
)
@click.option(
    "--timeout",
    default=2.0,
    type=_FiniteFloatRange(min=0.001),
    help="Per-probe timeout in seconds (default: 2.0)",
)
@click.option(
    "--ttl",
    default=64,
    type=click.IntRange(min=1, max=255),
    help="Time-to-live value for probes (default: 64)",
)
@click.option(
    "--tcp-port",
    default=80,
    type=click.IntRange(0, 65535),
    help="Target TCP port for connect-based fallback when ICMP is unavailable (default: 80)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def ping(
    target: str,
    count: int,
    timeout: float,
    ttl: int,
    tcp_port: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run ICMP ping (or TCP connect fallback) against TARGET for host discovery."""
    results = run_ping(
        target,
        count=count,
        timeout=timeout,
        ttl=ttl,
         port=tcp_port,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_ping_report_json(results)
    elif chosen_format == "csv":
        output = format_ping_report_csv(results)
    else:
        output = format_ping_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--interface",
    help="Specific wireless interface to scan (e.g., wlan0). If omitted, scans all available interfaces.",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def wifi(interface: str | None, fmt: str, output_fmt: str | None, out_path: str | None) -> None:
    """Scan for nearby Wi-Fi access points (Linux only)."""
    results = run_wifi(interface=interface)

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_wifi_report_json(results)
    elif chosen_format == "csv":
        output = format_wifi_report_csv(results)
    else:
        output = format_wifi_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target IP address, hostname, or URL (e.g., 8.8.8.8, example.com, https://example.com)",
)
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="API request timeout in seconds")
@click.option(
    "--no-cache",
    is_flag=True,
    help="Disable local filesystem cache",
)
@click.option(
    "--no-offline-fallback",
    is_flag=True,
    help="Disable offline fallback to stale cache when API is unavailable",
)
@click.option(
    "--api-url",
    help="Custom geolocation API base URL (must support ip-api.com query format)",
)
@click.option(
    "--recursive/--no-recursive",
    default=False,
    help="Enable recursive hop geolocation: run a traceroute to the target and geolocate each discovered hop IP.",
)
@click.option(
    "--max-depth",
    default=30,
    type=click.IntRange(min=1, max=128),
    help="Maximum number of traceroute hops when --recursive is enabled (default: 30, max: 128).",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def geo(
    target: str,
    timeout: float,
    no_cache: bool,
    no_offline_fallback: bool,
    api_url: str | None,
    recursive: bool,
    max_depth: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Look up IP geolocation for TARGET using a public API with caching."""
    api_url = _validate_api_url(api_url, "--api-url")
    results = run_geo(
        target,
        timeout=timeout,
        use_cache=not no_cache,
        offline_fallback=not no_offline_fallback,
        api_url=api_url,
        recursive=recursive,
        max_depth=max_depth,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt
    if chosen_format == "json":
        output = format_geo_report_json(results)
    elif chosen_format == "csv":
        output = format_geo_report_csv(results)
    else:
        output = format_geo_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target domain, IP, or URL (e.g. example.com or https://example.com)",
)
@click.option(
    "--modules",
    default=None,
    help="Comma-separated list of modules to run: subdomains, dns, whois, geo, trace. Default: all.",
)
@click.option(
    "--subdomains-wordlist",
    "subdomains_wordlist_path",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to wordlist file for subdomain enumeration.",
)
@click.option(
    "--dns-types",
    "dns_record_types",
    default="A,AAAA,MX,NS,TXT,CNAME,SOA",
    help="Comma-separated list of DNS record types to query.",
)
@click.option(
    "--dns-server",
    help="Custom DNS resolver IP address (requires dnspython).",
)
@click.option(
    "--whois-server",
    default="whois.iana.org",
    help="WHOIS server to query (default: whois.iana.org).",
)
@click.option("--whois-port", default=43, type=click.IntRange(0, 65535), help="WHOIS server port (default: 43)")
@click.option(
    "--no-geo-cache",
    is_flag=True,
    help="Disable local filesystem cache for geolocation.",
)
@click.option(
    "--no-geo-offline-fallback",
    is_flag=True,
    help="Disable offline fallback to stale cache when API is unavailable.",
)
@click.option(
    "--geo-api-url",
    help="Custom geolocation API base URL (must support ip-api.com query format).",
)
@click.option("--trace-port", default=80, type=click.IntRange(0, 65535), help="Target TCP port for traceroute (default: 80)")
@click.option(
    "--trace-max-hops",
    "trace_max_hops",
    default=30,
    type=click.IntRange(min=1, max=128),
    help="Maximum TTL / hops for traceroute (default: 30, max: 128)",
)
@click.option(
    "--trace-probes-per-hop",
    "trace_probes_per_hop",
    default=3,
    type=click.IntRange(min=1, max=1000),
    help="Number of probes per hop for traceroute (default: 3, max: 1000)",
)
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="Network timeout in seconds")
@click.option(
    "--workers",
    default=50,
    type=click.IntRange(min=1),
    help="Maximum concurrent workers for subdomain enumeration",
)
@click.option(
    "--resolver",
    help="Custom DNS resolver IP address for subdomains (requires dnspython)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def recon(
    target: str,
    modules: str | None,
    subdomains_wordlist_path: str | None,
    dns_record_types: str,
    dns_server: str | None,
    whois_server: str,
    whois_port: int,
    no_geo_cache: bool,
    no_geo_offline_fallback: bool,
    geo_api_url: str | None,
    trace_port: int,
    trace_max_hops: int,
    trace_probes_per_hop: int,
    timeout: float,
    workers: int,
    resolver: str | None,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run multiple reconnaissance modules against TARGET and produce a consolidated report."""
    dns_server = _validate_dns_resolver(dns_server, "--dns-server")
    resolver = _validate_dns_resolver(resolver, "--resolver")
    whois_server = _validate_whois_server(whois_server, "--whois-server")
    geo_api_url = _validate_api_url(geo_api_url, "--geo-api-url")
    modules_list = (
        [m.strip() for m in modules.split(",") if m.strip()]
        if modules
        else None
    )
    if modules_list is not None:
        valid_modules = {"subdomains", "dns", "whois", "geo", "trace"}
        unknown = [m for m in modules_list if m not in valid_modules]
        if unknown:
            raise click.UsageError(
                f"Unknown modules: {', '.join(unknown)}. "
                f"Valid modules: {', '.join(sorted(valid_modules))}"
            )
    # Validate the target before reading the user-supplied wordlist, the same
    # way ``fuzz``/``subdomains``/``subtake``/``dnsbrute``/``s3`` do: an unusable
    # target must be reported as a usage error before any file I/O, otherwise a
    # bad wordlist masks the target error and the wordlist is read for nothing.
    _validate_enum_target(target)
    subdomains_wordlist = (
        load_subdomain_wordlist(subdomains_wordlist_path)
        if subdomains_wordlist_path
        else None
    )
    dns_types_list = [t.strip().upper() for t in dns_record_types.split(",") if t.strip()]
    valid_dns_types = {"A", "AAAA", "MX", "NS", "TXT", "CNAME", "SOA"}
    unknown_dns_types = [t for t in dns_types_list if t not in valid_dns_types]
    if unknown_dns_types:
        raise click.UsageError(
            f"Unknown record types: {', '.join(unknown_dns_types)}. "
            f"Valid types: {', '.join(sorted(valid_dns_types))}"
        )

    results = run_recon(
        target,
        modules=modules_list,
        subdomains_wordlist=subdomains_wordlist,
        dns_record_types=dns_types_list,
        dns_server=dns_server,
        whois_server=whois_server,
        whois_port=whois_port,
        geo_use_cache=not no_geo_cache,
        geo_offline_fallback=not no_geo_offline_fallback,
        geo_api_url=geo_api_url,
        trace_port=trace_port,
        trace_max_hops=trace_max_hops,
        trace_probes_per_hop=trace_probes_per_hop,
        timeout=timeout,
        max_workers=workers,
         resolver=resolver,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_recon_report_json(results)
    elif chosen_format == "csv":
        output = format_recon_report_csv(results)
    else:
        output = format_recon_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target domain or URL (e.g. example.com or https://example.com)",
)
@click.option("--timeout", default=10.0, type=_FiniteFloatRange(min=0.001), help="API request timeout in seconds")
@click.option(
    "--no-cache",
    is_flag=True,
    help="Disable local filesystem cache",
)
@click.option(
    "--no-offline-fallback",
    is_flag=True,
    help="Disable offline fallback to stale cache when API is unavailable",
)
@click.option(
    "--api-url",
    help="Custom Certificate Transparency API base URL (crt.sh-compatible JSON output)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def cert(
    target: str,
    timeout: float,
    no_cache: bool,
    no_offline_fallback: bool,
    api_url: str | None,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Search Certificate Transparency logs for certificates issued to TARGET."""
    api_url = _validate_api_url(api_url, "--api-url")
    results = run_cert(
        target,
        timeout=timeout,
        use_cache=not no_cache,
        offline_fallback=not no_offline_fallback,
        api_url=api_url,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_cert_report_json(results)
    elif chosen_format == "csv":
        output = format_cert_report_csv(results)
    else:
        output = format_cert_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target host or URL (e.g. example.com or https://example.com)",
)
@click.option(
    "--services-file",
    "services_file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="JSON file with 'service' command output (skips live detection).",
)
@click.option(
    "--ports",
    help="Ports to scan for live service detection: 'common', 'all', or "
    "comma-separated list/ranges (e.g., '21,22,80'). Defaults to common ports.",
)
@click.option(
    "--profile",
    type=click.Choice(["fast", "normal", "full"]),
    help="Scan profile for live service detection: fast (top ~18 ports), "
    "normal (common ports), full (1-1024 + common). Overrides --ports, "
    "--service-timeout, --workers unless explicitly set.",
)
@click.option("--timeout", default=10.0, type=_FiniteFloatRange(min=0.001), help="API request timeout in seconds")
@click.option(
    "--service-timeout",
    "service_timeout",
    default=3.0,
    type=_FiniteFloatRange(min=0.001),
    help="Connection timeout in seconds for live service detection (default: 3.0)",
)
@click.option(
    "--workers",
    default=50,
    type=click.IntRange(min=1),
    help="Maximum concurrent workers for live service detection (default: 50)",
)
@click.option(
    "--no-cache",
    is_flag=True,
    help="Disable local filesystem cache",
)
@click.option(
    "--no-offline-fallback",
    is_flag=True,
    help="Disable offline fallback to stale cache when API is unavailable",
)
@click.option(
    "--api-url",
    help="Custom NVD/CVE API base URL (must support NVD query format)",
)
@click.option(
    "--severity",
    type=click.Choice(["low", "medium", "high", "critical"]),
    help="Only report findings with the given severity.",
)
@click.option(
    "--min-severity",
    "min_severity",
    type=click.Choice(["low", "medium", "high", "critical"]),
    help="Drop findings below this severity threshold (e.g. --min-severity high).",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format: json, markdown, or csv.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Deprecated alias for --output-format.",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
@click.pass_context
def cve(
    ctx: click.Context,
    target: str,
    services_file: str | None,
    ports: str | None,
    profile: str | None,
    timeout: float,
    service_timeout: float,
    workers: int,
    no_cache: bool,
    no_offline_fallback: bool,
    api_url: str | None,
    severity: str | None,
    min_severity: str | None,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Query the NVD/CVE API for known vulnerabilities affecting TARGET's services."""
    _validate_enum_target(target)
    if services_file:
        _load_json_file(services_file, "'--services-file'")

    api_url = _validate_api_url(api_url, "--api-url")
    port_list = None
    if not services_file:
        if profile:
            defaults = get_profile_defaults(profile)
            if ports:
                port_list = _resolve_ports(ports, profile=profile)
            else:
                port_list = get_profile_ports(profile)
            timeout_source = ctx.get_parameter_source("service_timeout")
            workers_source = ctx.get_parameter_source("workers")
            timeout_explicit = timeout_source in (ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT, ParameterSource.DEFAULT_MAP)
            workers_explicit = workers_source in (ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT, ParameterSource.DEFAULT_MAP)
            if not timeout_explicit:
                service_timeout = defaults["timeout"]
            if not workers_explicit:
                workers = defaults["workers"]
        elif ports:
            port_list = _resolve_ports(ports)

    results = run_cve(
        target,
        services_file=services_file,
        timeout=timeout,
        service_timeout=service_timeout,
        workers=workers,
        use_cache=not no_cache,
        offline_fallback=not no_offline_fallback,
        api_url=api_url,
        severity=severity,
        min_severity=min_severity,
        ports=port_list,
        profile=profile,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_cve_report_json(results)
    elif chosen_format == "markdown":
        output = format_cve_report_markdown(results)
    else:
        output = format_cve_report_csv(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--cidr",
    required=True,
    help="CIDR notation (e.g. 192.168.1.0/24) or bare IP address.",
)
@click.option(
    "--contains",
    help="Optional IP address to test for network membership.",
)
@click.option(
    "--diff",
    help="Optional CIDR to compute set difference against (addresses in --cidr but not in --diff).",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def cidr(cidr: str, contains: str | None, diff: str | None, fmt: str, output_fmt: str | None, out_path: str | None) -> None:
    """Compute network calculations for a CIDR (offline)."""
    _check_cidr(cidr, "'--cidr'")
    if diff is not None:
        _check_cidr(diff, "'--diff'")
    if contains is not None:
        contains = _check_ip(contains, "'--contains'")

    results = run_cidr(cidr, contains=contains, diff=diff)

    chosen_format = output_fmt if output_fmt is not None else fmt
    if chosen_format == "json":
        output = format_cidr_report_json(results)
    elif chosen_format == "csv":
        output = format_cidr_report_csv(results)
    else:
        output = format_cidr_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command(name="hash")
@click.option(
    "--password",
    "passwords",
    multiple=True,
    help="Password to hash (repeatable). If omitted, reads from --file or stdin.",
)
@click.option(
    "--file",
    "password_file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to a file containing one password per line. Takes precedence over stdin.",
)
@click.option(
    "--algorithm",
    default=None,
    type=click.Choice(["md5", "sha1", "sha224", "sha256", "sha384", "sha512", "sha3_224", "sha3_256", "sha3_384", "sha3_512", "blake2s", "blake2b", "ntlm", "md4"]),
    help="Hash algorithm (default: md5). In --check mode, infers from digest length when omitted (trying all algorithms with that length).",
)
@click.option(
    "--salt",
    "salt",
    default=None,
    help="Optional salt prepended to each password before hashing "
    "(also used in --check mode to recompute a salted digest for comparison).",
)
@click.option(
    "--pepper",
    "pepper",
    default=None,
    help="Optional pepper used as the HMAC key (salt+password is the HMAC "
    "message when --salt is also supplied). Only valid for hashlib-backed "
    "algorithms (md5, sha1, sha224, sha256, sha384, sha512, sha3_224, sha3_256, sha3_384, sha3_512, blake2s, blake2b, md4).",
)
@click.option(
    "--iterations",
    "iterations",
    default=None,
    type=click.IntRange(min=1),
    help="Optional PBKDF2 iteration count (requires --salt). When supplied, "
    "uses PBKDF2-HMAC(algorithm, password, salt, iterations) instead of a "
    "single-pass hash. Must be a positive integer.",
)
@click.option(
    "--check",
    "check_digest",
    help="Compare the plaintext password against this hex digest instead of hashing. "
    "Algorithm is inferred from the digest length when --algorithm is omitted.",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
@click.pass_context
def hash_cmd(
    ctx: click.Context,
    passwords: tuple[str, ...],
    password_file: str | None,
    algorithm: str | None,
    salt: str | None,
    pepper: str | None,
    iterations: int | None,
    check_digest: str | None,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Generate cryptographic hashes for passwords (MD5, SHA-1, SHA-224, SHA-256, SHA-384, SHA-512, SHA3-224, SHA3-256, SHA3-384, SHA3-512, BLAKE2s, BLAKE2b, NTLM, MD4)."""
    if iterations is not None and not salt:
        raise click.UsageError("--iterations requires --salt to be supplied.")

    password_list = list(passwords)
    if not password_list and password_file:
        _require_utf8(password_file, "'--file'")
        password_list = load_passwords_from_file(password_file)
    if not password_list:
        password_list = [
            line.strip() for line in _read_stdin_text().split("\n") if line.strip()
        ]

    if not password_list:
        if out_path:
            raise click.UsageError(
                "--out cannot be used with no input: there is no hash report "
                "to write when no passwords are provided."
            )
        explicit_fmt = _explicit_output_format(ctx, output_fmt, fmt)
        if explicit_fmt is None:
            click.echo("No passwords provided.")
            return
        click.echo(
            _empty_hash_report(
                explicit_fmt,
                algorithm=algorithm,
                salt=salt,
                pepper=pepper,
                iterations=iterations,
                check_digest=check_digest,
            )
        )
        return

    if check_digest is not None:
        # Check mode: compare the first password against the supplied digest.
        password = password_list[0]
        result = run_check(
            password,
            check_digest,
            algorithm=algorithm,
            salt=salt,
            pepper=pepper,
            iterations=iterations,
        )
        # --output-format takes precedence over the deprecated --format alias
        chosen_format = output_fmt if output_fmt is not None else fmt
        if chosen_format == "json":
            output = format_check_report_json(result)
        elif chosen_format == "csv":
            output = format_check_report_csv(result)
        else:
            output = format_check_report_markdown(result)
    else:
        results = run_hash(
            password_list,
            algorithm=algorithm or "md5",
            salt=salt,
            pepper=pepper,
            iterations=iterations,
        )
        # --output-format takes precedence over the deprecated --format alias
        chosen_format = output_fmt if output_fmt is not None else fmt
        if chosen_format == "json":
            output = format_hash_report_json(results)
        elif chosen_format == "csv":
            output = format_hash_report_csv(results)
        else:
            output = format_hash_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--cidrs",
    "cidrs_option",
    help="Comma-separated list of CIDR networks (e.g. '192.168.1.0/24,10.0.0.0/8,192.168.2.0/23').",
)
@click.option(
    "--cidr-file",
    "cidr_file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to a file containing CIDR networks (one per line).",
)
@click.option(
    "--diff",
    "diff_option",
    help="Comma-separated list of CIDR networks for set difference (addresses in --cidrs but not in --diff).",
)
@click.option(
    "--no-merge",
    "no_merge",
    is_flag=True,
    help="Disable merging of overlapping/supernettable networks before building the tree.",
)
@click.option(
    "--max-depth",
    default=64,
    type=click.IntRange(min=1),
    help="Maximum recursion depth for the radix tree (default: 64).",
)
@click.option(
    "--contains",
    help="Optional IP address to test for membership in the merged networks.",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def radix(
    cidrs_option: str | None,
    cidr_file: str | None,
    diff_option: str | None,
    no_merge: bool,
    max_depth: int,
    contains: str | None,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Build a radix tree visualization over a set of CIDR networks.

    Merges overlapping and adjacent (supernettable) networks and renders
    the resulting aggregate ranges as a hierarchical binary radix tree.
    Fully offline and stdlib-only.

    Use --diff to compute the set difference between two CIDR sets
    (addresses in --cidrs but not in --diff).
    """
    cidrs: list[str] = []
    file_cidrs: list[str] = []
    option_cidrs: list[str] = []

    if cidr_file:
        try:
            file_cidrs = ethscan.fileio.read_lines(cidr_file)
        except OSError as exc:
            raise click.BadParameter(
                f"the file cannot be read: {exc.strerror or exc}",
                param_hint="'--cidr-file'",
            ) from exc
        cidrs.extend(file_cidrs)

    if cidrs_option:
        option_cidrs = [c.strip() for c in cidrs_option.split(",") if c.strip()]
        cidrs.extend(option_cidrs)

    if not cidrs:
        # A command that takes no input at all is a usage error, not a runtime
        # failure: the user omitted the one thing the command needs. Report it
        # the way every other command does, with the usage banner and exit
        # code 2, instead of a bare "Error:" line and exit code 1.
        raise click.UsageError(
            "at least one CIDR network is required (via --cidrs or --cidr-file)"
        )

    _check_cidrs(file_cidrs, "'--cidr-file'")
    _check_cidrs(option_cidrs, "'--cidrs'")

    diff_cidrs = None
    if diff_option is not None:
        diff_cidrs = [c.strip() for c in diff_option.split(",") if c.strip()]
        _check_cidrs(diff_cidrs, "'--diff'")
    if contains is not None:
        contains = _check_ip(contains, "'--contains'")

    results = run_radix(
        cidrs,
        merge=not no_merge,
        max_depth=max_depth,
        contains=contains,
        diff=diff_cidrs,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt
    if chosen_format == "json":
        output = format_radix_report_json(results)
    elif chosen_format == "csv":
        output = format_radix_report_csv(results)
    else:
        output = format_radix_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target domain or URL (e.g. example.com or https://example.com)",
)
@click.option(
    "--server",
    help="Custom DNS resolver IP address",
)
@click.option("--port", default=DNS_PORT, type=click.IntRange(min=1, max=65535), help="DNS server port (default: 53)")
@click.option("--timeout", default=5.0, type=_FiniteFloatRange(min=0.001), help="Query timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def dnssec(
    target: str,
    server: str | None,
    timeout: float,
    port: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Validate DNSSEC for TARGET domain."""
    server = _validate_dns_resolver(server, "--server")
    parameters = inspect.signature(run_dnssec).parameters
    if "port" in parameters:
        results = run_dnssec(
            target,
            server=server,
            timeout=timeout,
            port=port,
        )
    else:
        results = run_dnssec(
            target,
            server=server,
            timeout=timeout,
        )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_dnssec_report_json(results)
    elif chosen_format == "csv":
        output = format_dnssec_report_csv(results)
    else:
        output = format_dnssec_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="MAC address, hostname, or URL (e.g. 00:1A:2B:3C:4D:5E, example.com, https://example.com)",
)
@click.option(
    "--timeout",
    default=5.0,
    type=_FiniteFloatRange(min=0.001),
    help="API request timeout in seconds (default: 5.0)",
)
@click.option(
    "--no-cache",
    is_flag=True,
    help="Disable local filesystem cache",
)
@click.option(
    "--no-offline-fallback",
    is_flag=True,
    help="Disable offline fallback to stale cache when API is unavailable",
)
@click.option(
    "--api-url",
    help="Custom OUI API base URL (must support api.macvendors.com query format)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def mac(
    target: str,
    timeout: float,
    no_cache: bool,
    no_offline_fallback: bool,
    api_url: str | None,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Look up MAC address vendor using the OUI database (api.macvendors.com) with caching."""
    api_url = _validate_api_url(api_url, "--api-url")
    results = run_mac(
        target,
        timeout=timeout,
        use_cache=not no_cache,
        offline_fallback=not no_offline_fallback,
        api_url=api_url,
    )

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_mac_report_json(results)
    elif chosen_format == "csv":
        output = format_mac_report_csv(results)
    else:
        output = format_mac_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


def _back_up_config(path: str) -> str:
    """Back up an untouched config file, returning the backup path.

    Best effort: if the backup cannot be written, the refusal still proceeds
    (the file was never modified, so there is no silent loss).
    """
    from pathlib import Path as _Path

    p = _Path(path)
    backup = p.with_name(p.name + ".ethscan.bak")
    counter = 0
    while backup.exists():
        counter += 1
        backup = p.with_name(f"{p.name}.ethscan.bak.{counter}")
    try:
        content = ethscan.fileio.read_text(p, newline="")
    except OSError:  # pragma: no cover - unreachable: file validated readable at first load
        return str(backup)  # pragma: no cover
    try:
        ethscan.fileio.write_text(backup, content, newline="")
    except OSError:
        pass
    return str(backup)


@cli.command()
@click.option(
    "--config",
    "config_path",
    type=click.Path(),
    help="Path to an ethscan.yaml config file (default: ethscan.yaml or ~/.ethscan.yaml).",
)
@click.option(
    "--init",
    "init_path",
    type=click.Path(writable=True),
    help="Write a sample config file to PATH and exit.",
)
@click.option(
    "--set",
    "set_values",
    multiple=True,
    metavar="KEY=VALUE",
    help="Set a config value (e.g., 'defaults.timeout=5.0' or 'commands.scan.ports=common'). Can be used multiple times.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Output format for the loaded config (json, markdown, or csv)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
@click.option(
    "--validate",
    "validate_mode",
    is_flag=True,
    help="Exit with code 1 if the config has any validation warnings.",
)
@click.pass_context
def config(
    ctx: click.Context,
    config_path: str | None,
    init_path: str | None,
    set_values: tuple[str, ...],
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
    validate_mode: bool,
) -> None:
    """Inspect or initialize the ethscan configuration file."""
    from ethscan.config import dump_default_config

    # Inherit the parent's --config path when the subcommand's own option
    # was not provided, so `ethscan --config X config` works as expected.
    # Resolved before the --init guards below so an inherited --config is
    # rejected together with --init just like an explicit subcommand one.
    if not config_path and ctx.obj and isinstance(ctx.obj, dict):
        parent_config = ctx.obj.get("config_path")
        if parent_config:
            config_path = parent_config

    # --init writes a sample config and exits; it has no report to send to
    # --out, so the two options are mutually exclusive. Without this check the
    # --out path is silently ignored, which looks like a write that never
    # happened.
    if init_path and config_path:
        raise click.UsageError(
            "--init and --config cannot be used together: --init writes a sample "
            "config file to the --init path and does not use a loaded config."
        )
    if init_path and out_path:
        raise click.UsageError(
            "--init and --out cannot be used together: --init writes a sample "
            "config file and has no report to redirect."
        )
    if init_path and set_values:
        raise click.UsageError(
            "--init and --set cannot be used together: --init writes a sample "
            "config file and does not modify it."
        )
    if init_path and validate_mode:
        raise click.UsageError(
            "--init and --validate cannot be used together: --init writes a sample "
            "config file and has no loaded config to validate."
        )
    # --format/--output-format control the report format, but --init exits
    # before producing a report, so they would be silently ignored.
    fmt_explicit = ctx.get_parameter_source("fmt") in (
        ParameterSource.COMMANDLINE,
        ParameterSource.ENVIRONMENT,
    )
    output_fmt_explicit = ctx.get_parameter_source("output_fmt") in (
        ParameterSource.COMMANDLINE,
        ParameterSource.ENVIRONMENT,
    )
    if init_path and (fmt_explicit or output_fmt_explicit):
        raise click.UsageError(
            "--init and --format/--output-format cannot be used together: --init "
            "writes a sample config file and has no report to format."
        )

    if init_path:
        # Refuse to overwrite an existing file: ``--init`` creates a new
        # sample config, and silently replacing whatever sits at PATH would
        # destroy an existing (possibly hand-edited) config with no warning
        # -- the same hazard ``--set`` refuses below for a file it cannot
        # parse. ``lexists`` (not ``exists``) so a broken symlink also
        # counts: writing through it would create/overwrite its target.
        if os.path.lexists(init_path):
            raise click.BadParameter(
                f"{init_path} already exists; remove it first or choose a "
                "different path",
                param_hint="'--init'",
            )
        sample = dump_default_config()
        try:
            from ethscan.fileio import write_text

            write_text(init_path, sample)
        except (OSError, ValueError) as exc:
            # Report an unusable ``--init`` path as a usage error (exit code 2)
            # with the ``--init`` hint, the same way ``_write_output`` reports
            # an unusable ``--out`` path and the way every other command does.
            # The README contract is that invalid option values are usage
            # errors; ``--init`` takes a path just like ``--out``.
            raise click.BadParameter(str(exc), param_hint="'--init'") from exc
        click.echo(f"Sample config written to {init_path}")
        return

    if config_path:
        _check_config_path(config_path)
    loaded = load_config(config_path)
    path = loaded.get("_path")

    # Handle --set: update config values and write back to file
    if set_values:
        # Refuse to overwrite a config file that could not be parsed: writing
        # would silently discard its (unparseable) contents, so the user must
        # fix or remove the file before values can be set. A duplicate-key
        # file is still loadable (last value wins): ``save_config`` handles it
        # by refusing the rewrite or preserving the duplicates, so nothing is
        # silently lost. This is reported as a usage error (exit code 2) with
        # the --set hint, like the other unusable --set inputs below.
        parse_error = loaded.get("_parse_error")
        if parse_error is not None and "duplicate key" not in parse_error:
            raise click.BadParameter(
                f"cannot modify {path}: the config file could not be parsed; "
                "fix or remove it first",
                param_hint="--set",
            )
        if not path:
            # No config file was found by load_config, so there is nothing to
            # update; create one at the default cwd location (ethscan.yaml).
            path = "ethscan.yaml"
        # Capture the raw file text before load_config drops unmodeled content,
        # so --set rewrites the file without destroying comments, formatting, or
        # unrecognized top-level keys. A missing file (brand-new config) uses
        # the legacy write path.
        raw_text: str | None = None
        if os.path.lexists(path):
            try:
                from ethscan.fileio import read_text

                raw_text = read_text(path, newline="")
            except OSError:  # pragma: no cover - unreachable: file validated readable at first load
                raw_text = None  # pragma: no cover
        # Reload from the path we will write to so the base config matches it.
        loaded = load_config(path)
        from ethscan.config import (
            ConfigRewriteRefused,
            _parse_set_value,
            _set_nested,
            save_config,
        )
        for item in set_values:
            if "=" not in item:
                raise click.BadParameter(
                    f"Invalid --set value '{item}': expected KEY=VALUE format",
                    param_hint="--set",
                )
            key, val = item.split("=", 1)
            key = key.strip()
            val = val.strip()
            if not key:
                raise click.BadParameter(
                    f"Invalid --set value '{item}': empty key",
                    param_hint="--set",
                )
            try:
                parsed_val = _parse_set_value(val)
                _set_nested(loaded, key, parsed_val)
            except ValueError as exc:
                raise click.BadParameter(
                    f"Invalid --set key '{key}': {exc}",
                    param_hint="--set",
                ) from exc
        # Write the updated config back, preserving comments/unknown keys when
        # the file can be rewritten safely.
        try:
            save_config(loaded, path, raw_text=raw_text)
        except ConfigRewriteRefused as exc:
            # Back up the untouched file so nothing is silently lost, then
            # refuse with a clear message.
            backup = _back_up_config(path)
            raise click.BadParameter(
                f"cannot modify {path}: {exc}; the file was left intact and "
                f"backed up to {backup}. Edit the file directly or remove "
                "unsupported content before retrying.",
                param_hint="--set",
            ) from exc
        except (OSError, ValueError, RuntimeError) as exc:
            raise click.BadParameter(
                f"Failed to write config to {path}: {exc}",
                param_hint="--set",
            ) from exc
        click.echo(f"Config updated: {path}")
        # Reload to get the updated config with _path set
        loaded = load_config(path)
        # path is already set correctly

    known_commands = sorted(cli.commands.keys())
    known_options: dict[str, set[str]] = {
        name: {str(param.name) for param in command.params if param.name is not None}
        for name, command in cli.commands.items()
    }
    warnings = validate_config(
        loaded, known_commands=known_commands, known_options=known_options
    )
    # Also check the configured values themselves: ``validate_config`` only
    # checks structure and option names, so an unusable value (a non-numeric
    # ``timeout``, an out-of-range ``workers``) would pass ``--validate``
    # and only fail later, in every command that uses it.
    warnings.extend(_config_value_warnings(loaded))

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_config_report_json(loaded, warnings)
    elif chosen_format == "csv":
        output = format_config_report_csv(loaded)
        if warnings:
            # Append warnings as comment lines for CSV to preserve structure
            warning_lines = [
                "# Warning: " + line
                for w in warnings
                for line in str(w).splitlines() or [str(w)]
            ]
            output = output + "\n" + "\n".join(warning_lines) if output else "\n".join(warning_lines)
    else:
        output = format_config_report_markdown(loaded, warnings)

    if out_path:
        # Delegate to ``_write_output`` the same way every other command does,
        # so an unusable ``--out`` path is reported as a usage error (exit code
        # 2) instead of a raw ``Error writing output`` line (exit code 1). The
        # README contract is that invalid option values are usage errors, and
        # ``scan --out <dir>`` already behaves that way; ``config`` was the
        # outlier.
        _write_output(out_path, output)
    else:
        click.echo(output)

    # --validate: exit with code 1 if there are any validation warnings.
    # Must come AFTER the report is written: the documented contract is that
    # ``--validate`` reports warnings and exits 1, but ``--out`` still writes
    # the report (with the warnings embedded) so the user has a record. Placing
    # the exit before the write silently dropped the requested file whenever
    # the config had a warning, which contradicts the ``--out`` contract used
    # by every other command.
    if validate_mode and warnings:
        for w in warnings:
            click.echo(f"Validation warning: {w}", err=True)
        ctx.exit(1)


@cli.command()
@click.option(
    "--token",
    help="JWT token to inspect (e.g. eyJhbGciOiJIUzI1NiJ9...). If omitted, reads from stdin.",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def jwt(token: str | None, fmt: str, output_fmt: str | None, out_path: str | None) -> None:
    """Inspect a JWT (JSON Web Token) without verifying the signature."""
    if token:
        token = token.strip()
    else:
        stdin_text = _read_stdin_text()
        token = stdin_text.strip() if stdin_text else ""

    if not token:
        if out_path:
            raise click.UsageError(
                "--out cannot be used with no input: there is no JWT report "
                "to write when no token is provided."
            )
        click.echo("No token provided.")
        return

    results = run_jwt(token)

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_jwt_report_json(results)
    elif chosen_format == "csv":
        output = format_jwt_report_csv(results)
    else:
        output = format_jwt_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.argument(
    "shell",
    type=click.Choice(["bash", "zsh", "fish"]),
    default="bash",
    required=False,
    metavar="SHELL",
)
@click.option(
    "--shell",
    "shell_option",
    type=click.Choice(["bash", "zsh", "fish"]),
    default=None,
    help="Shell to generate a completion script for (default: bash). Alias for the positional SHELL argument.",
)
@click.option(
    "--prog-name",
    "prog_name",
    default="ethscan",
    help="Program name embedded in the completion script (default: ethscan).",
)
@click.option(
    "--install",
    "do_install",
    is_flag=True,
    help="Install completion for the current shell (auto-detected) or the specified shell.",
)
@click.option(
    "--uninstall",
    "do_uninstall",
    is_flag=True,
    help="Uninstall completion for the current shell (auto-detected) or the specified shell.",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Emit a structured report (json, markdown, or csv) instead of the raw completion script.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=False,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
@click.pass_context
def completion(
    ctx: click.Context,
    shell: str,
    shell_option: str | None,
    prog_name: str,
    do_install: bool,
    do_uninstall: bool,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Generate a shell completion script for ethscan.

    Supported shells: bash, zsh, fish. Save the output and source it
    in your shell to enable tab completion of commands, options, and
    option values.

    By default, writes the raw completion script to stdout (suitable for
    redirecting to a file and sourcing). Use --output-format to emit a
    structured report instead.

    Use --install to automatically install completion for the current shell
    (detected from $SHELL) or a specific shell.

    Use --uninstall to automatically uninstall completion for the current shell
    (detected from $SHELL) or a specific shell.
    """
    # The --shell option overrides the positional SHELL argument when both are given.
    effective_shell = shell_option if shell_option is not None else shell

    # Whether the deprecated --format alias was explicitly provided. When it
    # was not, the default "json" must not override the documented default
    # (raw script / human-readable message); only --output-format or an
    # explicit --format selects a structured report.
    fmt_source = ctx.get_parameter_source("fmt")
    fmt_explicit = fmt_source in (
        ParameterSource.COMMANDLINE,
        ParameterSource.ENVIRONMENT,
        ParameterSource.DEFAULT_MAP,
    )

    shell_source = ctx.get_parameter_source("shell")
    shell_explicit = shell_source == ParameterSource.COMMANDLINE

    if do_install and do_uninstall:
        raise click.UsageError("Cannot use --install and --uninstall together")

    if do_install:
        # For install, shell is optional (auto-detect if not provided).
        # Only auto-detect when neither --shell nor an explicit positional
        # SHELL argument was given; an explicit `bash` must install bash
        # rather than being mistaken for the default.
        if shell_option is None and not shell_explicit:
            effective_shell = None  # type: ignore[assignment]
        try:
            results = install_completion(cli, shell=effective_shell, prog_name=prog_name)
        except (ValueError, OSError) as exc:
            # An unusable install path (a directory where the script or RC
            # file should be, an unwritable home directory) is a usage
            # error like an unusable ``--out``/``--init`` path, not a raw
            # traceback.
            raise click.UsageError(str(exc)) from exc

        chosen_format = output_fmt if output_fmt is not None else (fmt if fmt_explicit else None)
        if chosen_format == "json":
            output = format_install_report_json(results)
        elif chosen_format == "csv":
            output = format_install_report_csv(results)
        elif chosen_format == "markdown":
            output = format_install_report_markdown(results)
        else:
            # Default to human-readable message
            output = results["message"]

        if out_path:
            _write_output(out_path, output, "Completion install report written")
        else:
            click.echo(output)
        return

    if do_uninstall:
        # For uninstall, shell is optional (auto-detect if not provided).
        # Same logic as install: only auto-detect when neither --shell nor
        # an explicit positional SHELL argument was given.
        if shell_option is None and not shell_explicit:
            effective_shell = None  # type: ignore[assignment]
        try:
            from ethscan.completion import uninstall_completion
            results = uninstall_completion(shell=effective_shell, prog_name=prog_name)
        except (ValueError, OSError) as exc:
            # An unusable uninstall path (a directory where the RC
            # file should be, an unwritable home directory) is a usage
            # error like an unusable ``--out``/``--init`` path, not a raw
            # traceback.
            raise click.UsageError(str(exc)) from exc

        chosen_format = output_fmt if output_fmt is not None else (fmt if fmt_explicit else None)
        if chosen_format == "json":
            output = format_uninstall_report_json(results)
        elif chosen_format == "csv":
            output = format_uninstall_report_csv(results)
        elif chosen_format == "markdown":
            output = format_uninstall_report_markdown(results)
        else:
            # Default to human-readable message
            output = results["message"]

        if out_path:
            _write_output(out_path, output, "Completion uninstall report written")
        else:
            click.echo(output)
        return

    # Non-install/non-uninstall mode: shell is required
    if effective_shell is None:
        raise click.UsageError("Shell argument is required when not using --install or --uninstall")  # pragma: no cover
    try:
        results = run_completion(cli, shell=effective_shell, prog_name=prog_name)
    except ValueError as exc:
        # A completion request that cannot be fulfilled is a usage error
        # (exit code 2), not a runtime failure: it names a shell the tool does
        # not support, so report it the way every other command reports an
        # unusable option value instead of a bare "Error:" line and exit 1.
        raise click.UsageError(str(exc)) from exc

    # By default, emit the raw completion script so it can be sourced directly
    # (e.g. `ethscan completion bash > ~/.ethscan_complete.bash`). A structured
    # report is produced only when a format is explicitly requested via
    # --output-format or the deprecated --format alias.
    if output_fmt is not None:
        chosen_format = output_fmt
    elif fmt_explicit:
        chosen_format = fmt
    else:
        chosen_format = None

    if chosen_format == "json":
        output = format_completion_report_json(results)
    elif chosen_format == "csv":
        output = format_completion_report_csv(results)
    elif chosen_format == "markdown":
        output = format_completion_report_markdown(results)
    else:
        output = results["script"]

    if out_path:
        _write_output(out_path, output, "Completion script written")
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target host, host:port, or memcached:// URL (e.g. memcached://localhost:11211)")
@click.option("--port", default=None, type=click.IntRange(0, 65535), help="Memcached port (overrides parsed port; default 11211)")
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--probes",
    default="version,stats",
    help="Comma-separated list of probes to run: version, stats (default: version,stats)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def memcached(
    target: str,
    port: int | None,
    timeout: float,
    probes: str,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run Memcached reconnaissance (version and stats probes)."""
    probe_list = [p.strip().lower() for p in probes.split(",") if p.strip()] if probes else list(DEFAULT_MEMCACHED_PROBES)
    if probe_list:
        valid_probes = {p.lower() for p in DEFAULT_MEMCACHED_PROBES}
        unknown = [p for p in probe_list if p not in valid_probes]
        if unknown:
            raise click.UsageError(
                f"Unknown probes: {', '.join(unknown)}. "
                f"Valid probes: {', '.join(DEFAULT_MEMCACHED_PROBES)}"
            )
    else:
        probe_list = list(DEFAULT_MEMCACHED_PROBES)
    results = run_memcached(
        target,
        port=port,
        timeout=timeout,
        probes=probe_list,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_memcached_report_json(results)
    elif chosen_format == "csv":
        output = format_memcached_report_csv(results)
    else:
        output = format_memcached_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)




@cli.command()
@click.option("--target", required=True, help="Target host, host:port, or mysql:// URL (e.g. mysql://localhost:3306)")
@click.option("--port", default=None, type=click.IntRange(0, 65535), help="MySQL port (overrides parsed port; default 3306)")
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--probes",
    default="handshake",
    help="Comma-separated list of probes to run: handshake (default: handshake)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def mysql(
    target: str,
    port: int | None,
    timeout: float,
    probes: str,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run MySQL reconnaissance (handshake/banner probe)."""
    probe_list = [p.strip().lower() for p in probes.split(",") if p.strip()] if probes else list(DEFAULT_MYSQL_PROBES)
    if probe_list:
        valid_probes = {p.lower() for p in DEFAULT_MYSQL_PROBES}
        unknown = [p for p in probe_list if p not in valid_probes]
        if unknown:
            raise click.UsageError(
                f"Unknown probes: {', '.join(unknown)}. "
                f"Valid probes: {', '.join(DEFAULT_MYSQL_PROBES)}"
            )
    else:
        probe_list = list(DEFAULT_MYSQL_PROBES)
    results = run_mysql(
        target,
        port=port,
        timeout=timeout,
        probes=probe_list,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_mysql_report_json(results)
    elif chosen_format == "csv":
        output = format_mysql_report_csv(results)
    else:
        output = format_mysql_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target host, host:port, or mongodb:// URL (e.g. mongodb://localhost:27017)")
@click.option("--port", default=None, type=click.IntRange(0, 65535), help="MongoDB port (overrides parsed port; default 27017)")
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--probes",
    default="buildInfo",
    help="Comma-separated list of probes to run: buildInfo (default: buildInfo)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def mongodb(
    target: str,
    port: int | None,
    timeout: float,
    probes: str,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run MongoDB reconnaissance (buildInfo/server info probe)."""
    probe_list = [p.strip().lower() for p in probes.split(",") if p.strip()] if probes else list(DEFAULT_MONGODB_PROBES)
    if probe_list:
        valid_probes = {p.lower() for p in DEFAULT_MONGODB_PROBES}
        unknown = [p for p in probe_list if p not in valid_probes]
        if unknown:
            raise click.UsageError(
                f"Unknown probes: {', '.join(unknown)}. "
                f"Valid probes: {', '.join(DEFAULT_MONGODB_PROBES)}"
            )
    else:
        probe_list = list(DEFAULT_MONGODB_PROBES)
    results = run_mongodb(
        target,
        port=port,
        timeout=timeout,
        probes=probe_list,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_mongodb_report_json(results)
    elif chosen_format == "csv":
        output = format_mongodb_report_csv(results)
    else:
        output = format_mongodb_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target host, host:port, or postgresql:// URL (e.g. postgresql://localhost:5432)")
@click.option("--port", default=None, type=click.IntRange(0, 65535), help="PostgreSQL port (overrides parsed port; default 5432)")
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--probes",
    default="startup",
    help="Comma-separated list of probes to run: startup (default: startup)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def postgresql(
    target: str,
    port: int | None,
    timeout: float,
    probes: str,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run PostgreSQL reconnaissance (wire-protocol startup probe)."""
    probe_list = [p.strip().lower() for p in probes.split(",") if p.strip()] if probes else list(DEFAULT_POSTGRESQL_PROBES)
    if probe_list:
        valid_probes = {p.lower() for p in DEFAULT_POSTGRESQL_PROBES}
        unknown = [p for p in probe_list if p not in valid_probes]
        if unknown:
            raise click.UsageError(
                f"Unknown probes: {', '.join(unknown)}. "
                f"Valid probes: {', '.join(DEFAULT_POSTGRESQL_PROBES)}"
            )
    else:
        probe_list = list(DEFAULT_POSTGRESQL_PROBES)
    results = run_postgresql(
        target,
        port=port,
        timeout=timeout,
        probes=probe_list,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_postgresql_report_json(results)
    elif chosen_format == "csv":
        output = format_postgresql_report_csv(results)
    else:
        output = format_postgresql_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--ports",
    help="Comma-separated port specifications to validate and expand "
    "(e.g. '80,443,8000-9000').",
)
@click.option(
    "--profile",
    type=click.Choice(["fast", "normal", "full"]),
    help="Scan profile to validate (fast, normal, full). Shows the ports that would be scanned.",
)
@click.option(
    "--cidr",
    "cidrs",
    help="Comma-separated CIDR/network specifications to validate "
    "(e.g. '192.168.1.0/24,10.0.0.0/8').",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv). Overrides --format.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def validate(
    ports: str | None,
    profile: str | None,
    cidrs: str | None,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Validate and expand port specifications and CIDR inputs (offline)."""
    chosen_format = output_fmt if output_fmt is not None else fmt
    results = run_validate(ports=ports, cidrs=cidrs, profile=profile)

    if chosen_format == "csv":
        output = format_validate_report_csv(results)
    elif chosen_format == "json":
        output = format_validate_report_json(results)
    else:
        output = format_validate_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--input-file",
    "input_file",
    required=True,
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to Nmap XML output file (-oX).",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format: json, markdown, or csv.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Deprecated alias for --output-format.",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def nmap(
    input_file: str,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Parse Nmap XML scan output and cross-reference services against vulnerability database."""
    try:
        results = run_nmap(input_file)
    except NmapParseError as exc:
        raise click.BadParameter(str(exc), param_hint="'--input-file'") from exc
    except OSError as exc:
        raise click.BadParameter(
            f"the file cannot be read: {exc.strerror or exc}",
            param_hint="'--input-file'",
        ) from exc

    # --output-format takes precedence over the deprecated --format alias
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_nmap_report_json(results)
    elif chosen_format == "markdown":
        output = format_nmap_report_markdown(results)
    else:
        output = format_nmap_report_csv(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    "targets",
    multiple=True,
    help="Target domain or URL to check for stale DNS records. Can be specified multiple times.",
)
@click.option(
    "--file",
    "target_file",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to a file containing domains (one per line).",
)
@click.option(
    "--timeout",
    default=DEFAULT_TIMEOUT,
    type=_FiniteFloatRange(min=0.001),
    help="DNS resolution and TCP connect timeout in seconds.",
)
@click.option(
    "--workers",
    default=DEFAULT_MAX_WORKERS,
    type=click.IntRange(min=1),
    help="Maximum concurrent workers for resolution.",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv). Overrides --format.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def stale(
    targets: tuple[str, ...],
    target_file: str | None,
    timeout: float,
    workers: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Detect stale DNS records (A/AAAA/CNAME) pointing to deallocated or unresolvable IPs."""
    # Validate --target values before reading --file (a side effect), the same
    # way the other enumeration commands do: an unusable target must be reported
    # as a usage error before any file I/O, otherwise the file is read for
    # nothing and a file-content issue could distract from the target error.
    # Click already validated the --file path (existence/readability).
    for target in targets:
        _validate_enum_target(target)
    all_targets: list[str] = list(targets)
    if target_file:
        try:
            all_targets.extend(ethscan.stale.load_domains_from_file(target_file))
        except OSError as exc:
            raise click.BadParameter(
                f"the file cannot be read: {exc.strerror or exc}",
                param_hint="'--file'",
            ) from exc
    if not all_targets:
        # Omitting the one input the command needs is a usage error, not an
        # empty-but-successful report: print the usage banner and exit 2, the
        # way every other command does, instead of a bare "Error:" line and a
        # misleading exit code 0.
        raise click.UsageError(
            "at least one target must be provided via --target or --file"
        )

    results = run_stale(all_targets, timeout=timeout, max_workers=workers)

    chosen_format = output_fmt if output_fmt is not None else fmt
    if chosen_format == "csv":
        output = format_stale_report_csv(results)
    elif chosen_format == "json":
        output = format_stale_report_json(results)
    else:
        output = format_stale_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target host or URL (e.g. ssh.example.com or ssh://example.com:2222)",
)
@click.option(
    "--port",
    default=None,
    type=click.IntRange(0, 65535),
    help="Target SSH port (default: 22, or extracted from target)",
)
@click.option("--timeout", default=10.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def ssh(target: str, port: int | None, timeout: float, fmt: str, output_fmt: str | None, out_path: str | None) -> None:
    """Assess SSH server security: enumerate algorithms, check for weak/deprecated ciphers, MACs, KEX, and host keys."""
    results = run_ssh(target, port=port, timeout=timeout)

    chosen_format = output_fmt if output_fmt is not None else fmt
    if chosen_format == "json":
        output = format_ssh_report_json(results)
    elif chosen_format == "csv":
        output = format_ssh_report_csv(results)
    else:
        output = format_ssh_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target domain or URL (e.g. example.com or https://example.com)",
)
@click.option(
    "--wordlist",
    "wordlist_path",
    type=click.Path(exists=True, readable=True, dir_okay=False),
    help="Path to a wordlist file (one bucket name per line). Uses built-in "
    "default derivations if omitted.",
)
@click.option(
    "--region",
    "region",
    default="us-east-1",
    help="AWS region to probe (e.g. us-east-1). Use 'all' to check every "
    "common S3 region (default: us-east-1).",
)
@click.option(
    "--timeout",
    default=5.0,
    type=_FiniteFloatRange(min=0.001),
    help="HTTP request timeout in seconds (default: 5.0)",
)
@click.option(
    "--workers",
    default=20,
    type=click.IntRange(min=1),
    help="Maximum concurrent HTTP probes (default: 20)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def s3(
    target: str,
    wordlist_path: str | None,
    region: str | None,
    timeout: float,
    workers: int,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Enumerate AWS S3 buckets for TARGET and detect publicly accessible ones."""
    region = _validate_s3_region(region)
    _validate_enum_target(target)
    wordlist = load_subdomain_wordlist(wordlist_path) if wordlist_path else None

    results = run_s3(
        target,
        wordlist=wordlist,
        region=region,
        timeout=timeout,
        max_workers=workers,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt
    if chosen_format == "json":
        output = format_s3_report_json(results)
    elif chosen_format == "csv":
        output = format_s3_report_csv(results)
    else:
        output = format_s3_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target SMTP server, host, host:port, or URL (e.g. smtp.example.com or smtp://smtp.example.com:587)",
)
@click.option(
    "--port",
    type=click.IntRange(0, 65535),
    default=None,
    help="SMTP port (overrides any port parsed from --target; default 25).",
)
@click.option(
    "--users",
    help="Comma-separated list of usernames to probe via VRFY (user enumeration).",
)
@click.option(
    "--no-starttls-check",
    "check_starttls",
    flag_value=False,
    default=True,
    help="Skip the EHLO/STARTTLS capability check.",
)
@click.option(
    "--no-relay-check",
    "check_relay",
    flag_value=False,
    default=True,
    help="Skip the open-relay probe.",
)
@click.option("--timeout", default=2.0, type=_FiniteFloatRange(min=0.001), help="Per-read timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def smtp(
    target: str,
    port: int | None,
    users: str | None,
    check_starttls: bool,
    check_relay: bool,
    timeout: float,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run SMTP reconnaissance (banner, STARTTLS, VRFY user enumeration, open relay) for TARGET."""
    users_list = [u.strip() for u in users.split(",") if u.strip()] if users else None
    results = run_smtp(
        target,
        port=port,
        timeout=timeout,
        users=users_list,
        check_starttls=check_starttls,
        check_relay=check_relay,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_smtp_report_json(results)
    elif chosen_format == "csv":
        output = format_smtp_report_csv(results)
    else:
        output = format_smtp_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target FTP server, host, host:port, or URL (e.g. ftp.example.com or ftp://ftp.example.com:2121)",
)
@click.option(
    "--port",
    type=click.IntRange(0, 65535),
    default=None,
    help="FTP port (overrides any port parsed from --target; default 21).",
)
@click.option(
    "--no-anonymous-check",
    "check_anonymous",
    flag_value=False,
    default=True,
    help="Skip the anonymous-login probe.",
)
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Per-read timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def ftp(
    target: str,
    port: int | None,
    check_anonymous: bool,
    timeout: float,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run FTP reconnaissance (banner grab + anonymous-login check) for TARGET."""
    results = run_ftp(
        target,
        port=port,
        timeout=timeout,
        check_anonymous=check_anonymous,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_ftp_report_json(results)
    elif chosen_format == "csv":
        output = format_ftp_report_csv(results)
    else:
        output = format_ftp_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target NTP server, host, host:port, or URL (e.g. ntp.example.com or ntp://ntp.example.com:123)",
)
@click.option(
    "--port",
    type=click.IntRange(0, 65535),
    default=None,
    help="NTP port (overrides any port parsed from --target; default 123).",
)
@click.option(
    "--no-monlist-check",
    "check_monlist",
    flag_value=False,
    default=True,
    help="Skip the monlist amplification check.",
)
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Per-request timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def ntp(
    target: str,
    port: int | None,
    check_monlist: bool,
    timeout: float,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run NTP reconnaissance (time response + monlist amplification check) for TARGET."""
    results = run_ntp(
        target,
        port=port,
        timeout=timeout,
        check_monlist=check_monlist,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_ntp_report_json(results)
    elif chosen_format == "csv":
        output = format_ntp_report_csv(results)
    else:
        output = format_ntp_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target SNMP device, host, host:port, or URL (e.g. snmp.example.com or snmp://snmp.example.com:161)",
)
@click.option(
    "--port",
    type=click.IntRange(0, 65535),
    default=None,
    help="SNMP port (overrides any port parsed from --target; default 161).",
)
@click.option(
    "--communities",
    default=None,
    help="Comma-separated community strings to probe (default: public,private,default,'').",
)
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Per-request timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def snmp(
    target: str,
    port: int | None,
    communities: str | None,
    timeout: float,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run SNMP reconnaissance (community probing + system info) for TARGET."""
    community_list = None
    if communities is not None:
        community_list = [part.strip() for part in communities.split(",")]

    results = run_snmp(
        target,
        port=port,
        timeout=timeout,
        communities=community_list,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_snmp_report_json(results)
    elif chosen_format == "csv":
        output = format_snmp_report_csv(results)
    else:
        output = format_snmp_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--target",
    required=True,
    help="Target NetBIOS host, host:port, or URL (e.g. 192.168.1.100 or netbios://192.168.1.100:137)",
)
@click.option(
    "--port",
    type=click.IntRange(0, 65535),
    default=None,
    help="NetBIOS Name Service port (overrides any port parsed from --target; default 137).",
)
@click.option(
    "--name",
    default="*",
    help="NetBIOS name to query (default '*' to enumerate all registered names).",
)
@click.option(
    "--suffix",
    default=0,
    type=click.IntRange(min=0, max=255),
    help="Service suffix byte (hex or decimal) for the queried name (default 0).",
)
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Per-request timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def netbios(
    target: str,
    port: int | None,
    name: str,
    suffix: int,
    timeout: float,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run NetBIOS (NBNS) NODE STATUS reconnaissance (names, flags, MAC)."""

    results = run_netbios(
        target,
        port=port,
        timeout=timeout,
        name=name,
        suffix=suffix,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_netbios_report_json(results)
    elif chosen_format == "csv":
        output = format_netbios_report_csv(results)
    else:
        output = format_netbios_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target host, host:port, or smb:// URL (e.g. smb://localhost:445)")
@click.option("--port", default=None, type=click.IntRange(0, 65535), help="SMB port (overrides parsed port; default 445)")
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--smb2/--no-smb2",
    "smb2",
    default=False,
    help="Also run an SMB2/SMB3 SMB2_NEGOTIATE probe (reports the negotiated dialect on modern hosts with SMB1 disabled).",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def smb(
    target: str,
    port: int | None,
    timeout: float,
    smb2: bool,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run SMB dialect negotiation reconnaissance (SMB1 and optional SMB2/SMB3)."""
    results = run_smb(
        target,
        port=port,
        timeout=timeout,
        smb2=smb2,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_smb_report_json(results)
    elif chosen_format == "csv":
        output = format_smb_report_csv(results)
    else:
        output = format_smb_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target host, host:port, or redis:// URL (e.g. redis://localhost:6379)")
@click.option("--port", default=None, type=click.IntRange(0, 65535), help="Redis port (overrides parsed port; default 6379)")
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--probes",
    default=",".join(DEFAULT_PROBES),
    help="Comma-separated list of probes to run: ping, info, config (default: ping,info,config)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def redis(
    target: str,
    port: int | None,
    timeout: float,
    probes: str,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run Redis reconnaissance (ping, info, config)."""
    probe_list = [p.strip().lower() for p in probes.split(",") if p.strip()] if probes else list(DEFAULT_PROBES)
    if probe_list:
        valid_probes = set(DEFAULT_PROBES)
        unknown = [p for p in probe_list if p not in valid_probes]
        if unknown:
            raise click.UsageError(
                f"Unknown probes: {', '.join(unknown)}. "
                f"Valid probes: {', '.join(DEFAULT_PROBES)}"
            )
    else:
        probe_list = list(DEFAULT_PROBES)
    results = run_redis(
        target,
        port=port,
        timeout=timeout,
        probes=probe_list,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_redis_report_json(results)
    elif chosen_format == "csv":
        output = format_redis_report_csv(results)
    else:
        output = format_redis_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target host, host:port, or ldap:// URL (e.g. ldap://localhost:389)")
@click.option("--port", default=None, type=click.IntRange(0, 65535), help="LDAP port (overrides parsed port; default 389)")
@click.option(
    "--ldap-version",
    "ldap_version",
    type=click.Choice(["2", "3"]),
    default="3",
    show_default=True,
    help="LDAP protocol version used for the anonymous bind probe.",
)
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def ldap(
    target: str,
    port: int | None,
    ldap_version: str,
    timeout: float,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run LDAP anonymous bind and RootDSE reconnaissance."""
    results = run_ldap(
        target,
        port=port,
        timeout=timeout,
        ldap_version=int(ldap_version),
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_ldap_report_json(results)
    elif chosen_format == "csv":
        output = format_ldap_report_csv(results)
    else:
        output = format_ldap_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target host, host:port, or mssql:// URL (e.g. mssql://localhost:1433)")
@click.option("--port", default=None, type=click.IntRange(0, 65535), help="MSSQL port (overrides parsed port; default 1433)")
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--probes",
    default="prelogin",
    help="Comma-separated list of probes to run: prelogin (default: prelogin)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv). Overrides --format.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def mssql(
    target: str,
    port: int | None,
    timeout: float,
    probes: str,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run MSSQL reconnaissance (TDS prelogin probe)."""
    probe_list = [p.strip().lower() for p in probes.split(",") if p.strip()] if probes else list(DEFAULT_MSSQL_PROBES)
    if probe_list:
        valid_probes = {p.lower() for p in DEFAULT_MSSQL_PROBES}
        unknown = [p for p in probe_list if p not in valid_probes]
        if unknown:
            raise click.UsageError(
                f"Unknown probes: {', '.join(unknown)}. "
                f"Valid probes: {', '.join(DEFAULT_MSSQL_PROBES)}"
            )
    else:
        probe_list = list(DEFAULT_MSSQL_PROBES)
    results = run_mssql(
        target,
        port=port,
        timeout=timeout,
        probes=probe_list,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_mssql_report_json(results)
    elif chosen_format == "csv":
        output = format_mssql_report_csv(results)
    else:
        output = format_mssql_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option("--target", required=True, help="Target host, host:port, or oracle:// URL (e.g. oracle://localhost:1521)")
@click.option("--port", default=None, type=click.IntRange(0, 65535), help="Oracle port (overrides parsed port; default 1521)")
@click.option("--timeout", default=3.0, type=_FiniteFloatRange(min=0.001), help="Connection timeout in seconds")
@click.option(
    "--probes",
    default="version",
    help="Comma-separated list of probes to run: version (default: version)",
)
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv). Overrides --format.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def oracle(
    target: str,
    port: int | None,
    timeout: float,
    probes: str,
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Run Oracle reconnaissance (TNS connect probe)."""
    probe_list = [p.strip().lower() for p in probes.split(",") if p.strip()] if probes else list(DEFAULT_ORACLE_PROBES)
    if probe_list:
        valid_probes = {p.lower() for p in DEFAULT_ORACLE_PROBES}
        unknown = [p for p in probe_list if p not in valid_probes]
        if unknown:
            raise click.UsageError(
                f"Unknown probes: {', '.join(unknown)}. "
                f"Valid probes: {', '.join(DEFAULT_ORACLE_PROBES)}"
            )
    else:
        probe_list = list(DEFAULT_ORACLE_PROBES)
    results = run_oracle(
        target,
        port=port,
        timeout=timeout,
        probes=probe_list,
    )

    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_oracle_report_json(results)
    elif chosen_format == "csv":
        output = format_oracle_report_csv(results)
    else:
        output = format_oracle_report_markdown(results)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output)


@cli.command()
@click.option(
    "--output-format",
    "output_fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default=None,
    help="Output format (json, markdown, or csv). Overrides --format.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "markdown", "csv"]),
    default="json",
    show_default=True,
    help="Output format (json, markdown, or csv) [deprecated; use --output-format].",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(writable=True),
    help="Output file path (default: stdout)",
)
def version(
    fmt: str,
    output_fmt: str | None,
    out_path: str | None,
) -> None:
    """Show ethscan version information."""
    from ethscan.version import (
        format_version_report_csv,
        format_version_report_json,
        format_version_report_markdown,
        get_version_data,
    )

    data = get_version_data()
    chosen_format = output_fmt if output_fmt is not None else fmt

    if chosen_format == "json":
        output = format_version_report_json(data)
    elif chosen_format == "csv":
        output = format_version_report_csv(data)
    else:
        output = format_version_report_markdown(data)

    if out_path:
        _write_output(out_path, output)
    else:
        click.echo(output.rstrip())


if __name__ == "__main__":
    cli()
