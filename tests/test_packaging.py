"""Regression guard keeping the packaged distribution installable.

The test suite always runs from the source tree (``pythonpath = ["."]`` in
pyproject.toml), so a packaging defect -- a broken console-script entry
point, a version that disagrees between pyproject.toml and
``ethscan.__version__``, a dev-only dependency leaking into the runtime
requirements, or ``py.typed`` missing from the wheel -- would be invisible
to every other test. A fresh-install probe (build a wheel, install it into
a clean venv without the dev extras, run the installed ``ethscan`` script
and ``python -m ethscan`` from outside the repo) confirmed the current
metadata is correct; this module turns those invariants into permanent,
deterministic tests so they fail loudly instead of silently regressing.

The TOML is parsed with a real parser (``tomllib`` on Python 3.11+,
``tomli`` otherwise) rather than scraped with regexes, so only the values
setuptools would actually read are asserted.

A follow-up sdist probe (build ``ethscan-0.1.0.tar.gz``, extract it, run
the suite's own tests from the extracted tree) found that setuptools'
defaults ship every ``ethscan/*.py`` plus ``py.typed``, README, and
LICENSE, but omit ``tests/conftest.py`` (the default test glob only
matches ``test_*.py``), ``requirements.txt``, and the root
``oracle_verify_*.py`` scripts -- all files the shipped tests read.
``MANIFEST.in`` now includes them, and the last test below guards it.

An editable-install probe (``pip install -e .`` into a clean venv without the
dev extras, run from outside the repo) confirmed the runtime surface: the
installed script and ``python -m ethscan`` (``version``, ``--help``, ``cidr``)
exit 0, imports resolve to the source tree through setuptools' editable
finder, ``dns``/``pytest`` are absent, and ``py.typed`` is present at the
editable-resolved package path. One nuance: mypy does not follow setuptools'
default meta-path editable finder (it reveals ``ethscan`` members as ``Any``),
while ``--config-settings editable_mode=compat`` -- which puts the source tree
on ``sys.path`` via a ``.pth`` file -- is followed correctly, with identical
runtime behavior. ``editable_mode`` is an installer-side setting (pip passes
it to the backend), not a pyproject value this project can pin, and the
README's Requirements section documents the compat-mode workaround; no
packaging change or additional test belongs here.

An extras-present probe (clean venvs from a tree copy, run from outside
the repo) then covered the two documented installs that carry dnspython:
``pip install -r requirements.txt`` plus ``pip install -e .`` (the README
dev flow) and ``pip install .[dns]``. In both, ``find_spec("dns")``
resolves in the venv, ``ethscan version`` (script and ``python -m
ethscan``) reports the installed dnspython version instead of "not
installed", imports resolve to the editable source copy / site-packages
respectively (with ``py.typed`` present), and the dnspython-backed DNS
paths exit gracefully with no traceback: ``resolve --target localhost``
(A/AAAA via stdlib, ``dnspython_available: true``), ``resolve --target
127.0.0.1`` (PTR via dnspython -> ``localhost.``), and ``dns --target
localhost --types MX`` (in-band empty result, including with an
unreachable ``--server``). No packaging defect reproduced, and the
``requirements.txt == runtime + dns extra`` invariant above already
guards the metadata, so no packaging change or additional test belongs
here either.

A full-suite-from-sdist probe (build the sdist from a tree copy via a
throwaway ``build`` venv, extract to a fresh tree, and run the entire
suite under coverage from the extracted tree in a clean venv) then
closed the last packaging question: every shipped test ran standalone
with counts identical to the in-repo gate (70358 passed, 147 skipped),
and the shipped-file diff against the source tree is only the
intentionally unshipped docs/``check_readme.py`` plus generated
``PKG-INFO``/``setup.cfg``/egg-info -- no ``MANIFEST.in`` change. The
one miss reproduced was environmental, not a shipped-file gap:
coverage from the extracted tree was 99% with only
``ethscan/version.py`` lines 32 and 46 missing (the git returncode-0
success assignments, previously covered only when the checkout had a
``.git``). ``tests/test_version.py`` now mocks returncode 0
deterministically, so the 100% coverage gate no longer depends on an
ambient ``.git``.

That probe was independently re-verified at the current HEAD from a fresh
``/tmp`` copy (sdist built via the declared ``setuptools.build_meta``
backend, since the ``build`` package is not installed here; extracted to a
fresh tree; full suite plus branch coverage run there under a clean venv
with pytest 9.2.0 / click 8.5.1 / dnspython 2.9.2 / PyYAML 6.0.5 /
coverage 7.18.0): 70644 passed, 147 skipped -- identical to the in-repo
gate -- and TOTAL 100% (16604 stmts, 6276 branches, 0 missing) from the
extracted tree, ``ethscan/version.py`` included, with no ``.git`` present.
The extracted ``ethscan/`` and ``tests/`` trees are byte-identical to the
source tree; the only shipped-file differences remain the intentionally
unshipped docs/``check_readme.py`` plus generated PKG-INFO/``setup.cfg``/
egg-info. No packaging defect reproduced, so no ``MANIFEST.in`` change.
"""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Any

import pytest

import ethscan.__main__
from ethscan import __version__
from ethscan.cli import cli

REPO_ROOT = Path(__file__).resolve().parent.parent
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"
REQUIREMENTS_PATH = REPO_ROOT / "requirements.txt"
MANIFEST_IN_PATH = REPO_ROOT / "MANIFEST.in"


def _load_pyproject() -> dict[str, Any]:
    """Parse pyproject.toml with a real TOML parser."""
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10: tomllib is not in the stdlib yet
        try:
            import tomli as tomllib  # type: ignore[no-redef]
        except ModuleNotFoundError:
            pytest.skip("no TOML parser available (need tomllib or tomli)")
    data = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"pyproject.toml did not parse to a table: {type(data)!r}"
    return data


def _table(data: dict[str, Any], *keys: str) -> dict[str, Any]:
    """Fetch a nested table, failing with an actionable message if absent."""
    current: Any = data
    for key in keys:
        assert isinstance(current, dict), f"expected a table while resolving {keys!r}"
        assert key in current, f"pyproject.toml is missing [{'.'.join(keys)}] (no {key!r} key)"
        current = current[key]
    assert isinstance(current, dict), f"expected [{'.'.join(keys)}] to be a table"
    return current


def _normalized_name(requirement: str) -> str:
    """Reduce a requirement specifier to its normalized distribution name."""
    match = re.match(r"[A-Za-z0-9._-]+", requirement)
    assert match, f"could not parse a distribution name from {requirement!r}"
    return re.sub(r"[-_.]+", "-", match.group(0)).lower()


def _distribution_names(requirements: object) -> set[str]:
    assert isinstance(requirements, list), f"expected a list of requirements, got {requirements!r}"
    return {_normalized_name(item) for item in requirements if isinstance(item, str)}


def test_pyproject_parser_is_not_vacuous() -> None:
    """Guard the parser: a broken parse must fail loudly, not pass silently."""
    data = _load_pyproject()
    project = _table(data, "project")
    assert project.get("name") == "ethscan", (
        f"pyproject.toml [project] name is {project.get('name')!r}, expected 'ethscan'"
    )


def test_console_script_points_at_the_real_cli() -> None:
    """The installed ``ethscan`` command must resolve to ``ethscan.cli:cli``."""
    scripts = _table(_load_pyproject(), "project", "scripts")
    assert scripts.get("ethscan") == "ethscan.cli:cli", (
        f"[project.scripts] ethscan is {scripts.get('ethscan')!r}, expected 'ethscan.cli:cli'"
    )
    # The entry-point target must exist and be the very group the tests drive,
    # and `python -m ethscan` must expose that same group.
    assert ethscan.__main__.cli is cli


def test_pyproject_version_matches_package_version() -> None:
    """Wheel metadata version and ``--version`` output must not drift apart.

    The wheel's METADATA version comes from pyproject.toml while
    ``ethscan --version`` reads ``ethscan.__version__``; nothing else keeps
    the two in sync.
    """
    project = _table(_load_pyproject(), "project")
    assert project.get("version") == __version__, (
        f"pyproject.toml version is {project.get('version')!r} but "
        f"ethscan.__version__ is {__version__!r}"
    )


def test_runtime_dependencies_are_click_and_pyyaml_only() -> None:
    """A clean install gets click+pyyaml only; dnspython stays optional.

    The stdlib fallbacks must keep working without dnspython (verified by
    the fresh-install probe), so it belongs to an extra, not the core
    requirements -- and dev tools (pytest/mypy/ruff/coverage) must never
    leak into the runtime set.
    """
    project = _table(_load_pyproject(), "project")
    names = _distribution_names(project.get("dependencies"))
    assert names == {"click", "pyyaml"}, (
        f"runtime dependencies are {sorted(names)}, expected exactly click and pyyaml"
    )


def test_dnspython_is_an_optional_extra() -> None:
    """dnspython is available via the ``dns`` extra for full DNS features."""
    optional = _table(_load_pyproject(), "project", "optional-dependencies")
    assert "dnspython" in _distribution_names(optional.get("dns")), (
        "the [project.optional-dependencies] 'dns' extra does not provide dnspython"
    )


def test_packages_find_includes_the_ethscan_package() -> None:
    """setuptools must discover the top-level ``ethscan`` package from the repo root."""
    find = _table(_load_pyproject(), "tool", "setuptools", "packages", "find")
    assert find.get("where") == ["."], (
        f"[tool.setuptools.packages.find] where is {find.get('where')!r}, expected ['.']"
    )
    include = find.get("include")
    assert isinstance(include, list), f"packages.find include is {include!r}, expected a list"
    assert any(
        isinstance(pattern, str) and fnmatch.fnmatchcase("ethscan", pattern) for pattern in include
    ), f"packages.find include {include!r} does not match the 'ethscan' package"


def test_py_typed_is_declared_package_data_and_exists() -> None:
    """``py.typed`` must ship in the wheel and exist in the source tree."""
    package_data = _table(_load_pyproject(), "tool", "setuptools", "package-data")
    declared = package_data.get("ethscan")
    assert isinstance(declared, list) and "py.typed" in declared, (
        f"[tool.setuptools.package-data] ethscan is {declared!r}, expected it to include 'py.typed'"
    )
    assert (REPO_ROOT / "ethscan" / "py.typed").is_file(), "ethscan/py.typed does not exist"


def test_build_system_is_setuptools_build_meta() -> None:
    """The build backend the wheel probe exercised must stay the declared one."""
    build_system = _table(_load_pyproject(), "build-system")
    assert build_system.get("build-backend") == "setuptools.build_meta", (
        f"build-backend is {build_system.get('build-backend')!r}, expected 'setuptools.build_meta'"
    )
    requires = _distribution_names(build_system.get("requires"))
    assert "setuptools" in requires, f"build-system requires {sorted(requires)} without setuptools"


def test_requirements_txt_is_runtime_plus_the_dns_extra() -> None:
    """requirements.txt (the README install path) = core deps + dnspython.

    pyproject.toml keeps dnspython optional so a bare ``pip install ethscan``
    stays minimal; requirements.txt is the documented full install, so it
    must carry exactly the runtime set plus the ``dns`` extra's dnspython --
    no more (dev tools) and no less (a silently stdlib-only install).
    """
    data = _load_pyproject()
    runtime = _distribution_names(_table(data, "project").get("dependencies"))
    optional = _table(data, "project", "optional-dependencies")
    dns_extra = _distribution_names(optional.get("dns"))
    requirements = {
        _normalized_name(line)
        for line in REQUIREMENTS_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    assert requirements == runtime | dns_extra, (
        f"requirements.txt provides {sorted(requirements)}, expected runtime "
        f"{sorted(runtime)} plus dns extra {sorted(dns_extra)}"
    )


def test_manifest_in_ships_the_root_files_the_tests_read() -> None:
    """The sdist must carry the files the shipped tests read from the root.

    Without MANIFEST.in, setuptools' default sdist file list includes the
    ``ethscan`` package (+ ``py.typed``), README, LICENSE, pyproject.toml,
    and the ``test_*.py`` files, but not ``tests/conftest.py``,
    ``requirements.txt``, or the root ``oracle_verify_*.py`` scripts. An
    extracted sdist therefore could not run its own tests: the
    ``no_external_network`` fixture was missing, this module's
    requirements test raised FileNotFoundError, and the oracle-discovery
    guard found zero scripts. The wheel is unaffected (MANIFEST.in only
    shapes the sdist), so no wheel assertion belongs here.
    """
    assert MANIFEST_IN_PATH.is_file(), (
        "MANIFEST.in is missing; without it the sdist omits tests/conftest.py, "
        "requirements.txt, and oracle_verify_*.py"
    )
    included: set[str] = set()
    for line in MANIFEST_IN_PATH.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if parts and parts[0] == "include":
            included.update(parts[1:])
    assert "requirements.txt" in included, (
        f"MANIFEST.in include patterns {sorted(included)} do not ship requirements.txt"
    )
    assert "tests/conftest.py" in included, (
        f"MANIFEST.in include patterns {sorted(included)} do not ship tests/conftest.py"
    )
    assert any(
        fnmatch.fnmatchcase("oracle_verify_ssh.py", pattern) for pattern in included
    ), f"MANIFEST.in include patterns {sorted(included)} do not ship oracle_verify_*.py"
