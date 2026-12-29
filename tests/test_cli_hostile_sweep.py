import json
import os
import random
import signal

import pytest
from click.testing import CliRunner

from ethscan.cli import cli


WEIRD = ["", " ", "0", "-1", "65536", "999999999999999999999", "1e3",
         "nan", "inf", "bogus", "a" * 300, "http://", "://", "127.0.0.1",
         "1.2.3.4/33", "::1", "0.0.0.0/0", "example.com"]


class Timeout(Exception):
    pass


def _handler(signum, frame):
    raise Timeout()


@pytest.fixture
def sweep_env(tmp_path):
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


def test_cli_hostile_sweep_no_problems(sweep_env):
    signal.signal(signal.SIGALRM, _handler)
    runner = CliRunner()
    rng = random.Random(99)
    bad = []
    count = 0
    for name, cmd in sorted(cli.commands.items()):
        opts = [p for p in cmd.params if p.name != "ctx"]
        for _ in range(40):
            chosen = rng.sample(opts, rng.choice([1, 2, 3]))
            argv = [name]
            for p in chosen:
                if p.required or p.name == "target":
                    val = "127.0.0.1"
                else:
                    val = rng.choice(WEIRD)
                argv += [f"--{p.name.replace('_', '-')}", val]
            argv += ["--output-format", "json"]
            count += 1
            try:
                signal.alarm(8)
                res = runner.invoke(cli, argv, env=sweep_env)
                signal.alarm(0)
            except Timeout:
                bad.append((name, "TIMEOUT", list(argv)))
                continue
            except BaseException as e:  # noqa: BLE001
                bad.append((name, "EXC " + type(e).__name__, list(argv), str(e)[:150]))
                continue
            if res.exit_code == 0:
                out = (res.output or "").strip()
                try:
                    parsed = json.loads(out)
                    if not isinstance(parsed, (dict, list)):
                        bad.append((name, "NONOBJECT_JSON", list(argv), out[:200]))
                except Exception:  # noqa: BLE001
                    bad.append((name, "BAD_JSON", list(argv), out[:300]))
    assert not bad, f"{len(bad)} problems in {count} cases; first: {bad[:3]}"
