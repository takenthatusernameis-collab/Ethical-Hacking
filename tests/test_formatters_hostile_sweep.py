"""Permanent sweep: report formatters survive hostile top-level report shapes.

Earlier formatter hardening fixed Markdown/CSV crashes when a report field that
should be a list (or a nested structure) carried a non-list/non-dict value or
non-string elements. The fixes targeted the ``findings``/``dangerous_findings``
fields and a few ``*_flags``/peer/communities fields, but the regression guard
only covered those specific keys.

This test sweeps every public Markdown/CSV/JSON formatter in the protocol
modules that historically crashed. For each formatter it extracts the literal
report keys the function reads (via AST) and feeds the same hostile value to
every key at once, so a scalar, non-iterable, non-string, nested, or
wrong-typed value in any field must render without raising. The hostile set is
JSON-serializable under Python's ``json`` defaults (including non-standard
Infinity/NaN) so JSON formatters are not penalised for receiving values that
are not valid report types anyway (e.g. arbitrary Python objects).
"""

from __future__ import annotations

import ast
import importlib
import inspect
from typing import Any, Callable

import pytest

#: Modules whose report formatters historically crashed on hostile shapes.
PROTOCOL_MODULES = (
    "ftp",
    "ntp",
    "oracle",
    "smtp",
    "snmp",
    "memcached",
    "mongodb",
    "mssql",
    "mysql",
    "postgresql",
    "redis",
    "smb",
)

HOSTILE_VALUES: list[object] = [
    None,
    0,
    1,
    -1,
    True,
    False,
    3.14,
    float("inf"),
    float("nan"),
    "",
    "x",
    [],
    [1, 2],
    ["a", None, 1, 2.5, ["nested"]],
    {},
    {"a": 1},
    {"a": [1, 2]},
]


def _literal_keys(func: Callable[..., str]) -> set[str]:
    """Return the literal string keys ``func`` reads from its mapping argument."""
    try:
        tree = ast.parse(inspect.getsource(func))
    except (OSError, TypeError):
        return set()
    keys: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript):
            slice_node = node.slice
            if isinstance(slice_node, ast.Constant) and isinstance(
                slice_node.value, str
            ):
                keys.add(slice_node.value)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
        ):
            if (
                node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                keys.add(node.args[0].value)
    return keys


def _protocol_formatters(
    module_name: str,
) -> list[tuple[str, Callable[[dict[str, Any]], str]]]:
    module = importlib.import_module(f"ethscan.{module_name}")
    found: list[tuple[str, Callable[[dict[str, Any]], str]]] = []
    for attr in dir(module):
        if not attr.startswith("format_") or not attr.endswith(
            ("_markdown", "_csv", "_json")
        ):
            continue
        obj = getattr(module, attr)
        if not callable(obj) or getattr(obj, "__module__", "") != module.__name__:
            continue
        try:
            if len(inspect.signature(obj).parameters) != 1:
                continue
        except (TypeError, ValueError):
            continue
        found.append((attr, obj))
    return found


FORMATTERS: list[tuple[str, str, Callable[[dict[str, Any]], str]]] = [
    (module_name, formatter_name, formatter)
    for module_name in PROTOCOL_MODULES
    for formatter_name, formatter in _protocol_formatters(module_name)
]


def _module_keys(module_name: str) -> set[str]:
    keys: set[str] = set()
    for _, formatter in _protocol_formatters(module_name):
        keys |= _literal_keys(formatter)
    return keys


MODULE_KEYS: dict[str, set[str]] = {
    module_name: _module_keys(module_name) for module_name in PROTOCOL_MODULES
}


def _hostile_id(value: object) -> str:
    return f"{type(value).__name__}-{repr(value)[:32]}"


def _formatter_id(value: object) -> str:
    return getattr(value, "__name__", str(value))


def test_protocol_modules_expose_formatters() -> None:
    for module_name in PROTOCOL_MODULES:
        assert MODULE_KEYS[module_name], f"{module_name} exposes no report keys"


@pytest.mark.parametrize(
    ("module_name", "formatter_name", "formatter"),
    FORMATTERS,
    ids=[f"{module}.{name}" for module, name, _ in FORMATTERS],
)
@pytest.mark.parametrize("hostile", HOSTILE_VALUES, ids=_hostile_id)
def test_protocol_formatter_hostile_shapes_do_not_raise(
    module_name: str,
    formatter_name: str,
    formatter: Callable[[dict[str, Any]], str],
    hostile: object,
) -> None:
    keys = _literal_keys(formatter) or MODULE_KEYS[module_name]
    assert keys, f"{module_name}.{formatter_name} reads no literal keys"
    output = formatter({key: hostile for key in keys})
    assert isinstance(output, str)
