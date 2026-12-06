"""Per-formatter top-level field hostile sweep.

The repo-wide contract test (``tests/test_all_formatters_hostile_contract.py``)
injects a hostile value into each field of a single, hand-maintained
``_VALID_REPORT`` fixture. That fixture cannot know every field name every
formatter reads: a formatter that reads a *module-specific* top-level field
which is absent from ``_VALID_REPORT`` (e.g. ``smb2`` for the SMB report,
``interfaces``/``access_points`` for the Wi-Fi report, ``all_results`` for the
subdomain-takeover report) is never exercised with a hostile value for that
field. A regression that reads such a field without a type guard -- exactly the
class of bug that once crashed ``format_install_report_markdown`` on a hostile
``message`` -- would slip past the fixed-fixture test.

This module closes that gap generically: for every single-argument report
formatter it derives the set of *top-level* field names the formatter reads
directly from its parameter (via a small AST data-flow pass) and injects a
hostile value into each one, asserting the formatter never raises, always
returns ``str``, and emits parseable JSON for ``*_report_json`` variants. The
derivation adapts automatically as new formatters and fields are added, so the
guard cannot silently go stale.
"""
from __future__ import annotations

import ast
import importlib
import inspect
import json
import pkgutil
from typing import Any, Callable

import pytest

import ethscan

Formatter = Callable[[Any], str]

# A valid-ish baseline so the formatter renders a real report (and reaches
# code paths gated behind an "accessible"/"connected" flag) before the hostile
# field is injected. Values are deliberately ordinary; the injected field is
# the only hostile one.
_BASELINE: dict[str, Any] = {
    "target": "example.com",
    "host": "example.com",
    "hostname": "example.com",
    "domain": "example.com",
    "ip": "203.0.113.1",
    "port": 443,
    "accessible": True,
    "connected": True,
    "valid": True,
    "records": {},
    "results": [],
    "findings": [],
    "services": [],
    "entries": [],
    "items": [],
    "notes": [],
    "data": {},
    "error": None,
}

# Hostile values, including nested container shapes that a list/dict-typed
# field might otherwise be assumed to hold.
_HOSTILE_VALUES: list[Any] = [
    None,
    1,
    "x",
    [],
    {},
    b"bytes",
    float("nan"),
    {"k": [1, 2]},
    [None, {"a": 1}],
]


def _is_report_formatter(attr: str, obj: object) -> bool:
    return (
        attr.startswith("format_")
        and "_report_" in attr
        and inspect.isfunction(obj)
    )


def _single_arg_formatters() -> list[tuple[str, str, Any]]:
    """Return ``(module, attr, func)`` for single-arg report formatters."""
    found: list[tuple[str, str, Any]] = []
    for module_info in pkgutil.iter_modules(ethscan.__path__):
        module_name = f"ethscan.{module_info.name}"
        module = importlib.import_module(module_name)
        for attr, obj in inspect.getmembers(module, inspect.isfunction):
            if not _is_report_formatter(attr, obj):
                continue
            # Only the canonical definition, not re-exports (e.g. cli).
            if getattr(obj, "__module__", None) != module_name:
                continue
            if len(inspect.signature(obj).parameters) != 1:
                continue
            found.append((module_name, attr, obj))
    return found


def _top_level_fields(func: Any) -> list[str]:
    """Field names read directly from the formatter's single parameter.

    A read is "top-level" when the receiver of ``.get("x")`` / the value of a
    ``["x"]`` subscript is exactly the parameter name (so nested reads such as
    ``entry.get("x")`` or ``data["a"]["b"]`` are excluded).
    """
    tree = ast.parse(inspect.getsource(func))
    func_def = tree.body[0]
    if not isinstance(func_def, ast.FunctionDef):
        return []
    params = [a.arg for a in func_def.args.args]
    if not params:
        return []
    param = params[0]
    fields: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and node.args
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == param
        ):
            arg0 = node.args[0]
            if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                fields.add(arg0.value)
        elif (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Name)
            and node.value.id == param
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, str)
        ):
            fields.add(node.slice.value)
    return sorted(fields)


_SINGLE_ARG = _single_arg_formatters()
_IDS = [f"{module}.{attr}" for module, attr, _func in _SINGLE_ARG]


def _cases() -> list[tuple[str, str, str, Any]]:
    cases: list[tuple[str, str, str, Any]] = []
    for module, attr, func in _SINGLE_ARG:
        for field in _top_level_fields(func):
            for hostile in _HOSTILE_VALUES:
                cases.append((f"{module}.{attr}", field, attr, hostile))
    return cases


_CASES = _cases()


def test_discovery_is_broad_and_derivation_is_nonvacuous() -> None:
    """Guard against the sweep silently collapsing to nothing."""
    assert len(_SINGLE_ARG) >= 150, (
        "expected a broad single-arg formatter sweep; discovery may have "
        f"regressed: found {len(_SINGLE_ARG)}"
    )
    formatters_with_fields = {
        module_attr
        for module_attr, _field, _attr, _hostile in _CASES
    }
    assert len(formatters_with_fields) >= 80, (
        "top-level field derivation found fields for too few formatters; the "
        f"AST pass may have broken: {len(formatters_with_fields)}"
    )
    assert len(_CASES) >= 500, (
        f"expected many (formatter, field, hostile) cases; got {len(_CASES)}"
    )


@pytest.mark.parametrize(
    ("formatter_id", "field", "attr", "hostile"),
    _CASES,
    ids=[
        f"{mid}__{field}__{type(hostile).__name__}"
        for mid, field, _attr, hostile in _CASES
    ],
)
def test_formatter_survives_hostile_top_level_field(
    formatter_id: str, field: str, attr: str, hostile: Any
) -> None:
    func = dict(
        (f"{module}.{attr}", func)
        for module, attr, func in _SINGLE_ARG
    )[formatter_id]
    data = dict(_BASELINE)
    data[field] = hostile
    result = func(data)
    assert isinstance(result, str), (
        f"{formatter_id} returned {type(result).__name__}, not str, for "
        f"top-level field {field!r}={hostile!r}"
    )
    if attr.endswith("_report_json"):
        json.loads(result)