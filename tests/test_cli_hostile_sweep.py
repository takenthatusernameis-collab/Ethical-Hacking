import json
import os
import random
import signal
from pathlib import Path
from typing import Any

import pytest
import click
from click.testing import CliRunner

from ethscan.cli import cli

WEIRD = ["", " ", "bogus", "1e3", "nan", "inf", "://", "http://", "a" * 30,
         "1.2.3.4/33", "::1", "0.0.0.0/0", "example.com"]
INT_SMALL = ["1", "2", "5", "-1", "0", "bogus", ""]
INT_LIKE_NAMES = ("port", "count", "probes", "hops", "workers", "threads",
                  "iterations", "depth", "ttl", "max_hops", "max_depth")

KNOWN_TEXT = {"jwt": "No token provided."}


def _env(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    for p in (home, xdg):
        p.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["XDG_CONFIG_HOME"] = str(xdg)
    env["XDG_DATA_HOME"] = str(xdg / "data")
    env["XDG_CACHE_HOME"] = str(xdg / "cache")
    return env


def _value_for(param: click.Parameter, rng: random.Random) -> str:
    name = param.name
    if name is None:
        return rng.choice(WEIRD)
    if param.required or name == "target":
        return "127.0.0.1"
    if name == "token":
        return rng.choice(["bogus", "a.b.c", "", "eyJhbGciOiJub25lIn0.e30."])
    if any(key in name for key in INT_LIKE_NAMES):
        return rng.choice(INT_SMALL)
    return rng.choice(WEIRD)


class _Timeout(Exception):
    pass


def _alarm_handler(signum: int, frame: object) -> None:
    raise _Timeout()


@pytest.fixture
def sweep_env(tmp_path: Path) -> dict[str, str]:
    return _env(tmp_path)


def _run_case(runner: CliRunner, argv: list[str], env: dict[str, str]) -> tuple[Any, str | None, list[str]]:
    signal.signal(signal.SIGALRM, _alarm_handler)
    try:
        signal.alarm(5)
        res = runner.invoke(cli, argv, env=env)
        signal.alarm(0)
    except _Timeout:
        return None, "TIMEOUT", argv
    except BaseException as e:  # noqa: BLE001
        return None, f"EXC {type(e).__name__}", argv
    return res, None, argv


def test_cli_hostile_sweep_no_problems(sweep_env: dict[str, str]) -> None:
    runner = CliRunner()
    rng = random.Random(99)
    problems: list[tuple[Any, ...]] = []
    count = 0
    for name, cmd in sorted(cli.commands.items()):
        opts = [p for p in cmd.params if p.name != "ctx"]
        for _round in range(2):
            chosen = rng.sample(opts, rng.choice([1, 2]) if len(opts) >= 2 else rng.choice([0, 1]))
            argv = [name]
            for p in chosen:
                opt_name = p.name or ""
                argv += [f"--{opt_name.replace('_', '-')}", _value_for(p, rng)]
            argv += ["--output-format", "json"]
            count += 1
            res, problem, _ = _run_case(runner, argv, sweep_env)
            if problem is not None:
                problems.append((name, problem, list(argv)))
                continue
            if res.exception is not None and not isinstance(res.exception, (SystemExit, click.exceptions.Exit)):
                problems.append((name, f"EXCEPTION {type(res.exception).__name__}", list(argv), ""))
                continue
            if "Traceback (most recent call last)" in (res.output or ""):
                problems.append((name, "TRACEBACK", list(argv)))
                continue
            if res.exit_code == 0:
                out = (res.output or "").strip()
                if out == KNOWN_TEXT.get(name):
                    continue
                try:
                    parsed = json.loads(out)
                except Exception:  # noqa: BLE001
                    problems.append((name, "BAD_JSON", list(argv), out[:300]))
                    continue
                if not isinstance(parsed, (dict, list)):
                    problems.append((name, "NONOBJECT_JSON", list(argv), out[:200]))
    assert not problems, f"{len(problems)} problems in {count} cases; first: {problems[:3]}"


def test_trace_probes_per_hop_cap(sweep_env: dict[str, str]) -> None:
    runner = CliRunner()
    over = runner.invoke(cli, ["trace", "--target", "127.0.0.1",
                               "--probes-per-hop", "65536", "--output-format", "json"], env=sweep_env)
    assert over.exit_code == 2
    under = runner.invoke(cli, ["trace", "--target", "127.0.0.1",
                                "--probes-per-hop", "1000", "--output-format", "json"], env=sweep_env)
    assert under.exit_code == 0
    recon_over = runner.invoke(cli, ["recon", "--target", "127.0.0.1",
                                     "--trace-probes-per-hop", "65536", "--output-format", "json"], env=sweep_env)
    assert recon_over.exit_code == 2
