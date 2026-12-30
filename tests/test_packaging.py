"""Regression guard keeping the packaged distribution installable.

The test suite always runs from the source tree (``pythonpath = ["."]`` in
pyproject.toml), so a packaging defect -- a broken console-script entry
point, a version that disagrees between pyproject.toml and
``ethscan.__version__``, a dev-only dependency leaking into the runtime
requirements, or ``py.typed`` missing from the wheel -- would be invisible
to every other test. An automated test below builds a wheel offline from a
clean copy and inspects the artifact (every module, ``py.typed``, the
console-script entry point, and METADATA), so a build that loses a module
or metadata is caught without needing a venv. A fresh-install probe (build
a wheel, install it into a clean venv without the dev extras, run the
installed ``ethscan`` script and ``python -m ethscan`` from outside the
repo) confirmed the current runtime surface; the metadata and artifact
checks here turn those invariants into permanent, deterministic tests so
they fail loudly instead of silently regressing.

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
dev helper ``check_readme.py`` (now shipped, see below) plus generated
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
source tree; the only shipped-file differences are the dev helper
``check_readme.py`` (added to ``MANIFEST.in`` because the shipped README
drift test imports it) plus generated PKG-INFO/``setup.cfg``/egg-info. A
later pristine extraction, with nothing copied in from the source tree,
reproduced the resulting collection error
(``ModuleNotFoundError: No module named 'check_readme'``) because the sdist
shipped ``tests/test_check_readme_script.py`` without its import target.
Shipping the script fixes that, and ``test_sdist_runs_its_own_readme_drift_test``
guards it end to end; no other packaging defect was found.

An automated install/runtime probe now closes the last gap in that
paragraph: ``test_built_wheel_installs_and_runs_from_outside_repo`` installs
the built wheel into an isolated target directory with pip
(``--no-index --no-deps``; dependency resolution is already guarded by the
METADATA/requirements tests), then runs the generated console script and
``python -m ethscan`` from a cwd outside the repo and asserts both report
``ethscan.__version__``, the import resolves inside the install target
rather than the source tree, and an offline ``cidr`` command executes. The
wheel is built by the same helper as the content test, so this probes the
artifact rather than a fresh source tree.

The wheel probe has a direct sdist counterpart:
``test_built_sdist_installs_and_runs_from_outside_repo`` builds an sdist
from a clean copy, installs it with pip into an isolated target offline,
and runs the generated console script and ``python -m ethscan`` from
outside the repo, asserting module and ``py.typed`` completeness, import
resolution, version parity, and identical offline ``cidr`` JSON. That
closes the last unautomated packaging path (build/install/run from the
sdist) and keeps the manual extracted-tree probes from above from being
the only coverage of that artifact.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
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
            import tomli as tomllib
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


def _build_wheel(tmp_path: Path) -> Path:
    """Build a wheel offline from a clean copy of the source tree.

    Building in a temporary copy keeps generated ``build/`` and ``*.egg-info``
    artifacts out of the working tree, and invoking the declared backend
    directly (no build isolation) means the test needs no network or extra
    build tooling: setuptools is already a declared build requirement.
    """
    build_tree = tmp_path / "build-tree"
    build_tree.mkdir()
    shutil.copytree(
        REPO_ROOT / "ethscan",
        build_tree / "ethscan",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy2(REPO_ROOT / name, build_tree / name)
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    build = (
        "from setuptools import build_meta; "
        f"build_meta.build_wheel(r'{dist_dir.as_posix()}')"
    )
    result = subprocess.run(
        [sys.executable, "-c", build],
        cwd=build_tree,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"wheel build failed:\n{result.stderr}"
    wheels = list(dist_dir.glob("*.whl"))
    assert len(wheels) == 1, f"expected exactly one wheel, found {wheels}"
    return wheels[0]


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


def test_built_wheel_contains_full_package_and_correct_metadata(tmp_path: Path) -> None:
    """A real wheel build must ship every module, py.typed, and the entry point.

    The metadata-only tests above read pyproject.toml, so they cannot detect
    a build configuration that excludes a module or py.typed while still
    looking correct, nor a build that accidentally bundles tests/oracle
    scripts. Building offline and inspecting the artifact closes that gap.
    """
    wheel = _build_wheel(tmp_path)
    source_modules = {
        path.relative_to(REPO_ROOT).as_posix()
        for path in (REPO_ROOT / "ethscan").rglob("*.py")
    }
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        entry_points_name = next(
            (name for name in names if name.endswith("entry_points.txt")), None
        )
        metadata_name = next(
            (name for name in names if name.endswith(".dist-info/METADATA")), None
        )
        assert entry_points_name is not None, "wheel has no entry_points.txt"
        assert metadata_name is not None, "wheel has no dist-info/METADATA"
        entry_points = archive.read(entry_points_name).decode("utf-8")
        metadata = archive.read(metadata_name).decode("utf-8")

    assert f"ethscan-{__version__}-" in wheel.name, (
        f"wheel filename {wheel.name!r} does not carry version {__version__!r}"
    )
    missing = sorted(source_modules - names)
    assert not missing, f"wheel is missing ethscan modules: {missing}"
    assert "ethscan/py.typed" in names, "wheel does not ship ethscan/py.typed"
    assert not any(name == "tests" or name.startswith("tests/") for name in names), (
        "wheel accidentally ships the tests directory"
    )
    assert not any(name.startswith("oracle_verify_") for name in names), (
        "wheel accidentally ships root oracle verification scripts"
    )
    assert "ethscan = ethscan.cli:cli" in entry_points, (
        f"wheel console entry points are:\n{entry_points}"
    )
    assert f"Version: {__version__}" in metadata, (
        f"wheel METADATA version is not {__version__!r}"
    )
    core_requires: set[str] = set()
    for line in metadata.splitlines():
        if not line.startswith("Requires-Dist:") or "; extra" in line:
            continue
        requirement = line.split(":", 1)[1].split(";", 1)[0].strip()
        core_requires.add(_normalized_name(requirement))
    assert core_requires == {"click", "pyyaml"}, (
        f"wheel runtime dependencies are {sorted(core_requires)}, expected click and pyyaml"
    )


def _install_wheel_target(tmp_path: Path, wheel: Path) -> Path:
    """Install a built wheel into an isolated target directory (offline).

    ``--no-index`` keeps pip off the network and ``--no-deps`` means the probe
    tests the wheel's own install/runtime surface; dependency resolution is
    already asserted separately by the METADATA and requirements.txt tests.
    The current interpreter supplies click/PyYAML at runtime, as the test
    process itself requires them to import ``ethscan.cli``.
    """
    target = tmp_path / "installed"
    target.mkdir()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--no-index",
            "--no-deps",
            "--target",
            str(target),
            str(wheel),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"wheel install failed:\n{result.stderr}"
    return target


def _run_outside_repo(
    args: list[str], cwd: Path, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    """Run a command from a cwd outside the repo with the given environment."""
    return subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_built_wheel_installs_and_runs_from_outside_repo(tmp_path: Path) -> None:
    """A built wheel must install and run from outside the source tree.

    The wheel-content test inspects the archive but never installs it, so it
    cannot catch a build that is valid as a file but not installable/usable
    (broken script generation, runtime import failure, or a package that
    resolves to the source tree instead of the install). This probe installs
    the wheel into an isolated target directory, then runs the generated
    console script and ``python -m ethscan`` from a cwd outside the repo and
    asserts both report the package version, the import resolves inside the
    install target rather than the source tree, and both entry points run an
    offline ``cidr`` command that produces identical JSON.
    """
    wheel = _build_wheel(tmp_path)
    target = _install_wheel_target(tmp_path, wheel)

    scripts_dir = target / ("Scripts" if os.name == "nt" else "bin")
    console = scripts_dir / ("ethscan.exe" if os.name == "nt" else "ethscan")
    assert console.is_file(), f"wheel install did not create the console script at {console}"
    assert os.access(console, os.X_OK), f"console script is not executable: {console}"

    run_dir = tmp_path / "outside"
    run_dir.mkdir()
    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        str(target)
        if not existing_pythonpath
        else str(target) + os.pathsep + existing_pythonpath
    )

    console_version = _run_outside_repo([str(console), "--version"], run_dir, env)
    assert console_version.returncode == 0, (
        f"installed console script failed:\n{console_version.stderr}"
    )
    assert __version__ in console_version.stdout, (
        f"installed console script printed {console_version.stdout!r}, "
        f"expected version {__version__!r}"
    )

    module_version = _run_outside_repo(
        [sys.executable, "-m", "ethscan", "--version"], run_dir, env
    )
    assert module_version.returncode == 0, (
        f"installed python -m ethscan failed:\n{module_version.stderr}"
    )
    assert __version__ in module_version.stdout

    resolved = _run_outside_repo(
        [sys.executable, "-c", "import ethscan; print(ethscan.__file__)"],
        run_dir,
        env,
    )
    assert resolved.returncode == 0, f"installed import failed:\n{resolved.stderr}"
    installed_path = Path(resolved.stdout.strip()).resolve()
    assert installed_path.is_relative_to(target.resolve()), (
        f"installed import resolved to {installed_path}, outside the wheel "
        f"target {target.resolve()}; the source tree may be shadowing the install"
    )

    cidr_args = ["cidr", "--cidr", "10.0.0.0/8", "--output-format", "json"]

    console_cidr = _run_outside_repo([str(console), *cidr_args], run_dir, env)
    assert console_cidr.returncode == 0, (
        f"installed console script command failed:\n{console_cidr.stderr}"
    )
    payload = json.loads(console_cidr.stdout)
    assert payload["cidr"] == "10.0.0.0/8"

    module_cidr = _run_outside_repo(
        [sys.executable, "-m", "ethscan", *cidr_args], run_dir, env
    )
    assert module_cidr.returncode == 0, (
        f"installed python -m ethscan command failed:\n{module_cidr.stderr}"
    )
    module_payload = json.loads(module_cidr.stdout)
    assert module_payload == payload, (
        "installed console script and `python -m ethscan` returned different "
        f"cidr results: {payload!r} != {module_payload!r}"
    )


def _install_sdist_target(tmp_path: Path, sdist: Path) -> Path:
    """Install a built sdist into an isolated target directory (offline).

    ``--no-build-isolation`` reuses the ambient setuptools (already required
    to build any artifact by this module) so pip never needs the network for
    build requirements, and ``--no-deps`` keeps the probe on the sdist's own
    install/runtime surface; dependency resolution is guarded by the METADATA
    and requirements.txt tests. The current interpreter supplies click/PyYAML
    at runtime, as the test process itself requires them to import
    ``ethscan.cli``.
    """
    target = tmp_path / "installed"
    target.mkdir()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--no-index",
            "--no-deps",
            "--no-build-isolation",
            "--target",
            str(target),
            str(sdist),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"sdist install failed:\n{result.stderr}"
    return target


def _build_sdist(tmp_path: Path) -> Path:
    """Build an sdist offline from a clean copy of the source tree.

    Building in a temporary copy keeps generated ``build/``, egg-info, and
    cache artifacts out of the working tree and mirrors the clean-copy wheel
    probe, so the sdist reflects the committed sources rather than local
    build state. The copy excludes only VCS, cache, and generated build
    directories; the shipped tests, oracle scripts, and MANIFEST.in inputs
    are included, as a real sdist would be.
    """
    build_tree = tmp_path / "sdist-tree"
    shutil.copytree(
        REPO_ROOT,
        build_tree,
        ignore=shutil.ignore_patterns(
            ".git",
            "__pycache__",
            "*.pyc",
            "*.pyo",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            ".coverage",
            "build",
            "dist",
            "htmlcov",
            "*.egg-info",
        ),
    )
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    build = (
        "from setuptools import build_meta; "
        f"build_meta.build_sdist(r'{dist_dir.as_posix()}')"
    )
    result = subprocess.run(
        [sys.executable, "-c", build],
        cwd=build_tree,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"sdist build failed:\n{result.stderr}"
    sdists = list(dist_dir.glob("*.tar.gz"))
    assert len(sdists) == 1, f"expected exactly one sdist, found {sdists}"
    return sdists[0]


def test_built_sdist_installs_and_runs_from_outside_repo(tmp_path: Path) -> None:
    """A built sdist must install and run from outside the source tree.

    The wheel install probe never exercises the sdist, so a manifest or
    build-backend regression that produced a valid sdist but a broken install
    (missing module or ``py.typed``, broken generated console script, or a
    package that resolves to the source tree) would go uncaught. This probe
    builds the sdist from a clean copy, installs it with pip into an isolated
    target offline, then runs the generated console script and
    ``python -m ethscan`` from a cwd outside the repo and asserts both report
    the package version, every source module and ``py.typed`` are present in
    the install, the import resolves inside the install target rather than
    the source tree, and both entry points run an offline ``cidr`` command
    with identical JSON.
    """
    sdist = _build_sdist(tmp_path)
    assert f"ethscan-{__version__}" in sdist.name, (
        f"sdist filename {sdist.name!r} does not carry version {__version__!r}"
    )
    target = _install_sdist_target(tmp_path, sdist)

    scripts_dir = target / ("Scripts" if os.name == "nt" else "bin")
    console = scripts_dir / ("ethscan.exe" if os.name == "nt" else "ethscan")
    assert console.is_file(), (
        f"sdist install did not create the console script at {console}"
    )
    assert os.access(console, os.X_OK), f"console script is not executable: {console}"

    source_modules = {
        path.relative_to(REPO_ROOT).as_posix()
        for path in (REPO_ROOT / "ethscan").rglob("*.py")
    }
    installed_modules = {
        path.relative_to(target).as_posix()
        for path in (target / "ethscan").rglob("*.py")
    }
    missing = sorted(source_modules - installed_modules)
    assert not missing, f"sdist install is missing ethscan modules: {missing}"
    assert (target / "ethscan" / "py.typed").is_file(), (
        "sdist install does not include ethscan/py.typed"
    )
    assert not (target / "tests").exists(), (
        "sdist install accidentally ships the tests directory"
    )

    run_dir = tmp_path / "outside"
    run_dir.mkdir()
    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        str(target)
        if not existing_pythonpath
        else str(target) + os.pathsep + existing_pythonpath
    )

    console_version = _run_outside_repo([str(console), "--version"], run_dir, env)
    assert console_version.returncode == 0, (
        f"installed console script failed:\n{console_version.stderr}"
    )
    assert __version__ in console_version.stdout, (
        f"installed console script printed {console_version.stdout!r}, "
        f"expected version {__version__!r}"
    )

    module_version = _run_outside_repo(
        [sys.executable, "-m", "ethscan", "--version"], run_dir, env
    )
    assert module_version.returncode == 0, (
        f"installed python -m ethscan failed:\n{module_version.stderr}"
    )
    assert __version__ in module_version.stdout

    resolved = _run_outside_repo(
        [sys.executable, "-c", "import ethscan; print(ethscan.__file__)"],
        run_dir,
        env,
    )
    assert resolved.returncode == 0, f"installed import failed:\n{resolved.stderr}"
    installed_path = Path(resolved.stdout.strip()).resolve()
    assert installed_path.is_relative_to(target.resolve()), (
        f"installed import resolved to {installed_path}, outside the sdist "
        f"target {target.resolve()}; the source tree may be shadowing the install"
    )

    cidr_args = ["cidr", "--cidr", "10.0.0.0/8", "--output-format", "json"]

    console_cidr = _run_outside_repo([str(console), *cidr_args], run_dir, env)
    assert console_cidr.returncode == 0, (
        f"installed console script command failed:\n{console_cidr.stderr}"
    )
    payload = json.loads(console_cidr.stdout)
    assert payload["cidr"] == "10.0.0.0/8"

    module_cidr = _run_outside_repo(
        [sys.executable, "-m", "ethscan", *cidr_args], run_dir, env
    )
    assert module_cidr.returncode == 0, (
        f"installed python -m ethscan command failed:\n{module_cidr.stderr}"
    )
    module_payload = json.loads(module_cidr.stdout)
    assert module_payload == payload, (
        "installed console script and `python -m ethscan` returned different "
        f"cidr results: {payload!r} != {module_payload!r}"
    )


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
    ``requirements.txt``, the root ``check_readme.py`` script, or the root
    ``oracle_verify_*.py`` scripts. An
    extracted sdist therefore could not run its own tests: the
    ``no_external_network`` fixture was missing, this module's
    requirements test raised FileNotFoundError, the README drift test could
    not import its helper, and the oracle-discovery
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
    assert "check_readme.py" in included, (
        f"MANIFEST.in include patterns {sorted(included)} do not ship "
        "check_readme.py, which the shipped README drift test imports"
    )
    assert "tests/conftest.py" in included, (
        f"MANIFEST.in include patterns {sorted(included)} do not ship tests/conftest.py"
    )
    assert any(
        fnmatch.fnmatchcase("oracle_verify_ssh.py", pattern) for pattern in included
    ), f"MANIFEST.in include patterns {sorted(included)} do not ship oracle_verify_*.py"


def test_sdist_runs_its_own_readme_drift_test(tmp_path: Path) -> None:
    """A pristine sdist must run its shipped README drift test unmodified.

    ``tests/test_check_readme_script.py`` imports the root ``check_readme.py``
    and runs it against the shipped README. If the sdist omits that script
    while still shipping the test, collecting the sdist's own suite dies with
    ``ModuleNotFoundError`` even though the package installs fine. This builds
    the sdist from a clean copy, extracts it, and runs the exact shipped test
    module from the extracted tree with no external files copied in, so the
    defect cannot hide behind a patched-up probe.
    """
    sdist = _build_sdist(tmp_path)
    extract = tmp_path / "extracted"
    with tarfile.open(sdist) as archive:
        archive.extractall(extract)
    root = extract / "ethscan-0.1.0"
    assert (root / "check_readme.py").is_file(), (
        "sdist does not ship check_readme.py, which "
        "tests/test_check_readme_script.py imports"
    )
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_check_readme_script.py", "-q"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert result.returncode == 0, (
        "shipped sdist test suite failed to run its own README drift test:\n"
        f"{result.stdout}\n{result.stderr}"
    )
