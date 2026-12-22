"""Tests for the ethscan package ``__init__`` public surface."""

from pathlib import Path

import ethscan


def test_import_ethscan_exposes_version() -> None:
    """``import ethscan`` must expose ``__version__`` as a non-empty string."""
    assert isinstance(ethscan.__version__, str)
    assert ethscan.__version__


def test_init_all_only_exports_version() -> None:
    """``__all__`` must list exactly the public names the package exports."""
    assert ethscan.__all__ == ["__version__"]


def test_version_matches_pyproject() -> None:
    """The package ``__version__`` must agree with ``pyproject.toml``."""
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.strip().startswith("version ="):
            declared = line.split("=", 1)[1].strip().strip('"')
            assert ethscan.__version__ == declared
            return
    raise AssertionError("pyproject.toml has no version = line")


def test_star_import_exposes_only_version() -> None:
    """``from ethscan import *`` must only bind ``__version__``."""
    namespace: dict[str, object] = {}
    exec("from ethscan import *", namespace)  # noqa: S102
    assert namespace.get("__version__") == ethscan.__version__
    assert "cli" not in namespace
    assert "main" not in namespace
