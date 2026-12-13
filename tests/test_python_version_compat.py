"""Regression guard keeping the ``requires-python >=3.10`` promise true.

``pyproject.toml`` declares ``requires-python = ">=3.10"``, but this suite
only ever runs on the interpreter at hand, so nothing stops post-3.10 syntax
or stdlib APIs from creeping in: ``except*`` blocks, PEP 701 f-strings,
``type`` statements, ``datetime.UTC``, ``itertools.batched`` and friends all
parse -- and pass -- on a newer interpreter while breaking every 3.10 user
at import time. The int-to-str digit-limit tests already skip below 3.11,
so the project intends the floor to be real; this module makes it enforced.

Two deterministic checks, both derived from the declared floor rather than
hard-coding 3.10 into the logic (the floor value itself is asserted exactly,
so raising it is a deliberate act that must update this guard):

- Grammar: every shipped Python file (``ethscan/``, ``tests/``, and the root
  ``oracle_verify_*.py``/``check_readme.py`` scripts) must parse with
  ``ast.parse(..., feature_version=floor)``. This catches syntax added after
  the floor without needing a floor interpreter installed -- none is
  available in every environment this suite runs in.
- APIs: ``ethscan/`` must not reference a curated set of stdlib names added
  after the floor (``tomllib``, ``StrEnum``, ``datetime.UTC``,
  ``itertools.batched``, ``typing.Self``, ...), detected by walking the AST
  for the relevant imports and attributes. Only unambiguous spellings are
  listed (specific modules, or attribute names unique to the new API), so a
  local variable that merely shares a word with a new API is not flagged.
  The scan covers ``ethscan/`` only: the tests legitimately import some of
  these names behind version fallbacks (e.g. ``tomllib``/``tomli`` in
  ``test_packaging.py``).
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"
ETHSCAN_DIR = REPO_ROOT / "ethscan"
TESTS_DIR = REPO_ROOT / "tests"

# (module, imported name, version that added it) for ``from module import name``
# and the equivalent ``import module`` spelling of module-level additions.
_FROM_IMPORTS_AFTER_FLOOR: tuple[tuple[str, str, tuple[int, int]], ...] = (
    ("builtins", "ExceptionGroup", (3, 11)),
    ("builtins", "BaseExceptionGroup", (3, 11)),
    ("datetime", "UTC", (3, 11)),
    ("enum", "StrEnum", (3, 11)),
    ("typing", "Self", (3, 11)),
    ("typing", "LiteralString", (3, 11)),
    ("typing", "TypeAliasType", (3, 12)),
    ("typing", "override", (3, 12)),
    ("typing", "deprecated", (3, 13)),
    ("typing", "ReadOnly", (3, 13)),
    ("typing", "TypeIs", (3, 13)),
    ("warnings", "deprecated", (3, 13)),
)
_MODULES_AFTER_FLOOR: tuple[tuple[str, tuple[int, int]], ...] = (
    ("tomllib", (3, 11)),
)
# Attribute names that exist only on the new API, whatever the receiver.
_DISTINCTIVE_ATTRIBUTES_AFTER_FLOOR: tuple[tuple[str, tuple[int, int]], ...] = (
    ("StrEnum", (3, 11)),
    ("ExceptionGroup", (3, 11)),
    ("BaseExceptionGroup", (3, 11)),
    ("full_match", (3, 13)),  # pathlib.Path.full_match
    ("from_uri", (3, 13)),  # pathlib.Path.from_uri / PurePath.from_uri
)
# (receiver variable name, attribute, version) for ``receiver.attribute`` where
# the attribute word is too common to flag on any receiver.
_RECEIVER_ATTRIBUTES_AFTER_FLOOR: tuple[tuple[str, str, tuple[int, int]], ...] = (
    ("datetime", "UTC", (3, 11)),
    ("itertools", "batched", (3, 12)),
    ("copy", "replace", (3, 13)),
    ("os", "process_cpu_count", (3, 13)),
)


def _python_floor() -> tuple[int, int]:
    """Read the ``>=X.Y`` floor from ``requires-python`` with a real TOML parse."""
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10: tomllib is not in the stdlib yet
        try:
            import tomli as tomllib  # type: ignore[no-redef]
        except ModuleNotFoundError as exc:
            raise AssertionError(
                "no TOML parser available (need tomllib or tomli) to read requires-python"
            ) from exc
    data = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"pyproject.toml did not parse to a table: {type(data)!r}"
    project = data.get("project")
    assert isinstance(project, dict), f"pyproject.toml [project] is not a table: {project!r}"
    spec = project.get("requires-python")
    assert isinstance(spec, str), f"[project] requires-python is {spec!r}, expected a string"
    match = re.fullmatch(r">=\s*(\d+)\.(\d+)(?:\.\d+)?", spec.strip())
    assert match, (
        f"could not parse a '>=X.Y' floor from requires-python={spec!r}; "
        "update this guard when the specifier shape changes"
    )
    return (int(match.group(1)), int(match.group(2)))


def _shipped_python_files() -> list[Path]:
    """Every Python file the project ships or runs from the repo root."""
    files = sorted(ETHSCAN_DIR.rglob("*.py"))
    files += sorted(TESTS_DIR.glob("*.py"))
    files += sorted(REPO_ROOT.glob("*.py"))
    return files


def test_requires_python_floor_is_the_pinned_one() -> None:
    """The floor this guard encodes must not drift silently.

    Raising ``requires-python`` is legitimate, but it is a deliberate support
    decision: this assertion failing forces a human to update the guard's
    version tables (and README/support claims) in the same change.
    """
    floor = _python_floor()
    assert floor == (3, 10), (
        f"requires-python floor is {floor}, expected (3, 10); if the floor was "
        "raised deliberately, update tests/test_python_version_compat.py"
    )
    # Non-vacuity: the sdist/wheel ship the ethscan package and the suite
    # lives in tests/; if either glob ever comes back empty this guard would
    # pass while checking nothing.
    assert (ETHSCAN_DIR / "cli.py").is_file(), "ethscan/cli.py is missing"
    assert (TESTS_DIR / "test_cli.py").is_file(), "tests/test_cli.py is missing"
    assert len(sorted(ETHSCAN_DIR.rglob("*.py"))) >= 60, "ethscan/ file glob looks wrong"
    assert len(sorted(TESTS_DIR.glob("*.py"))) >= 300, "tests/ file glob looks wrong"


def test_all_shipped_files_parse_at_the_python_floor() -> None:
    """No file may use grammar newer than the declared floor.

    ``feature_version`` makes the running interpreter parse as the floor
    grammar, catching ``except*``, ``type`` statements, PEP 701 f-string
    reuse of quotes, and similar additions that a newer interpreter would
    accept silently.
    """
    floor = _python_floor()
    files = _shipped_python_files()
    assert files, "no Python files found to parse"
    failures: list[str] = []
    for path in files:
        try:
            ast.parse(
                path.read_text(encoding="utf-8"),
                filename=str(path),
                feature_version=floor,
            )
        except SyntaxError as exc:
            failures.append(f"{path.relative_to(REPO_ROOT)}:{exc.lineno}: {exc.msg}")
    assert not failures, (
        f"{len(failures)} file(s) use syntax newer than Python {floor[0]}.{floor[1]}:\n"
        + "\n".join(failures)
    )


def test_ethscan_uses_no_stdlib_apis_added_after_the_floor() -> None:
    """``ethscan/`` must not reference stdlib APIs newer than the floor.

    Grammar checks cannot see these: ``from datetime import UTC`` parses
    fine as 3.10 grammar and only fails at import/run time on 3.10. The AST
    walk reports each hit with file and line so the fix (a fallback or a
    floor-only code path) is obvious. Rules for APIs added at or below the
    floor are skipped, so raising the floor narrows this list automatically.
    """
    floor = _python_floor()
    from_imports = {
        (module, name): added
        for module, name, added in _FROM_IMPORTS_AFTER_FLOOR
        if floor < added
    }
    modules = {name: added for name, added in _MODULES_AFTER_FLOOR if floor < added}
    attributes = {
        name: added for name, added in _DISTINCTIVE_ATTRIBUTES_AFTER_FLOOR if floor < added
    }
    receiver_attributes = {
        (receiver, name): added
        for receiver, name, added in _RECEIVER_ATTRIBUTES_AFTER_FLOOR
        if floor < added
    }
    violations: list[str] = []
    ethscan_files = sorted(ETHSCAN_DIR.rglob("*.py"))
    assert ethscan_files, "no ethscan/ files found to scan"
    for path in ethscan_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        rel = path.relative_to(REPO_ROOT)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top in modules:
                        violations.append(
                            f"{rel}:{node.lineno}: import {alias.name} "
                            f"(added in Python {modules[top][0]}.{modules[top][1]})"
                        )
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                for alias in node.names:
                    added = from_imports.get((module, alias.name)) or modules.get(module)
                    if added is not None:
                        violations.append(
                            f"{rel}:{node.lineno}: from {module} import {alias.name} "
                            f"(added in Python {added[0]}.{added[1]})"
                        )
            elif isinstance(node, ast.Attribute):
                added = attributes.get(node.attr)
                if added is None and isinstance(node.value, ast.Name):
                    added = receiver_attributes.get((node.value.id, node.attr))
                if added is not None:
                    violations.append(
                        f"{rel}:{node.lineno}: .{node.attr} "
                        f"(added in Python {added[0]}.{added[1]})"
                    )
    assert not violations, (
        f"ethscan/ uses stdlib APIs added after Python {floor[0]}.{floor[1]}:\n"
        + "\n".join(violations)
    )
