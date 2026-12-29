import json
import random
import signal

from click.testing import CliRunner

from ethscan.cli import cli


WEIRD = ["", " ", "0", "-1", "65536", "999999999999999999999", "1e3",
         "nan", "inf", "bogus", "a" * 300, "http://", "://", "127.0.0.1",
         "1.2.3.4/33", "::1", "0.0.0.0/0", "example.com"]


class _Timeout(Exception):
    pass


def _alarm_handler(signum, frame):
    raise _Timeout()


signal.signal(signal.SIGALRM, _alarm_handler)


def test_cli_full_sweep_no_traceback_or_timeout():
    tmp_env = None
    import os
    import tempfile

    tmp = tempfile.mkdtemp()
    os.makedirs(tmp + "/xdg", exist_ok=True)
    env = dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp + "/xdg",
               XDG_DATA_HOME=tmp + "/data", XDG_CACHE_HOME=tmp + "/cache")
    runner = CliRunner()
    rng = random.Random(99)
    problems = []
    count = 0
    for _ in range(40):
        for name, cmd in sorted(cli.commands.items()):
            opts = [p for p in cmd.params if p.name != "ctx"]
            if not opts:
                chosen = []
            else:
                chosen = rng.sample(opts, rng.choice([1, 2, 3]) if len(opts) >= 3 else rng.choice([0, 1]))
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
                res = runner.invoke(cli, argv, env=env)
                signal.alarm(0)
            except _Timeout:
                problems.append((name, "TIMEOUT", list(argv)))
                continue
            except BaseException as e:  # noqa: BLE001
                problems.append((name, "EXC " + type(e).__name__, list(argv), str(e)[:150]))
                continue
            import click
            if res.exception is not None and not isinstance(res.exception, (SystemExit, click.exceptions.Exit)):
                problems.append((name, "EXCEPTION", list(argv), str(res.exception)[:150]))
                continue
            if "Traceback (most recent call last)" in (res.output or ""):
                problems.append((name, "TRACEBACK", list(argv)))
                continue
            if res.exit_code == 0:
                out = (res.output or "").strip()
                try:
                    parsed = json.loads(out)
                except Exception as e:  # noqa: BLE001
                    problems.append((name, "BAD_JSON", list(argv), out[:300], str(e)))
                    continue
                if not isinstance(parsed, (dict, list)):
                    problems.append((name, "NONOBJECT_JSON", list(argv), out[:200]))
    assert not problems, f"{len(problems)} sweep problems out of {count}; first: {problems[:3]}"
