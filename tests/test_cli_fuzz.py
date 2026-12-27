import json
import os
import random
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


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


WEIRD = ["", " ", "0", "-1", "65536", "999999999999999999999",
         "1e3", "0x10", "nan", "inf", "true", "false", "null", "a" * 200,
         "https://example.com", "http://", "::1", "127.0.0.1", "notanip",
         "0.0.0.0/0", "::/0", "1.2.3.4/33", "example.com", "bogus", " 1 , 2 "]
NUMS = ["0", "1", "2", "65535", "65536", "-1", "999999999999999999999",
        "1e3", "0x10", "1.5", "nan", "inf", "", "007"]


COMMANDS = {
    "hash": {
        "--password": WEIRD,
        "--algorithm": ["md5", "sha1", "sha256", "sha512", "ntlm", "md4",
                        "blake2b", "bogus", ""],
        "--salt": WEIRD,
        "--pepper": WEIRD,
        "--iterations": NUMS,
        "--check": ["0" * 32, "0" * 40, "0" * 64, "zz", ""],
        "--sort": ["score", "verdict", "length", "bogus", ""],
    },
    "cidr": {
        "--cidr": WEIRD + ["0.0.0.0/0", "::/0"],
        "--contains": ["127.0.0.1", "::1", "notanip", "", "999999999999999999999"],
        "--diff": ["0.0.0.0/0", "::/0", "10.0.0.0/8", "bogus", ""],
    },
    "radix": {
        "--cidrs": ["0.0.0.0/0,10.0.0.0/8", "bogus", "", "192.168.1.0/24"],
        "--diff": ["10.0.0.0/8", "bogus", ""],
        "--contains": ["127.0.0.1", "notanip", "", "999999999999999999999"],
        "--max-depth": NUMS,
    },
    "validate": {
        "--ports": ["1-2,3-4", "common", "all", "0", "-1", "65536", "bogus",
                    "", " 1 , 2 "],
        "--cidr": ["0.0.0.0/0", "::/0", "bogus", ""],
        "--profile": ["fast", "normal", "full", "bogus", ""],
    },
    "jwt": {
        "--token": ["eyJhbGciOiJIUzI1NiJ9.eyJleHAiOjQwNTQ3NTkwMDAsImxpYiI6dHJ1ZX0.c2ln",
                    "eyJhbGciOiJub25lIn0.e30.", "a.b.c", "", "a" * 200],
    },
    "audit": {
        "--min-length": NUMS,
        "--salt": WEIRD,
        "--pepper": WEIRD,
        "--algorithm": ["md5", "sha1", "sha256", "sha512", "bogus", ""],
        "--sort": ["score", "verdict", "length", "bogus", ""],
    },
    "version": {},
}


def _gen_args(rng: random.Random, cmd: str) -> list[str]:
    opts = COMMANDS.get(cmd, {})
    args = []
    n = rng.choice([0, 1, 2, 3])
    chosen = rng.sample(list(opts), min(n, len(opts)))
    for opt in chosen:
        args.append(opt)
        args.append(rng.choice(opts[opt]))
    if rng.random() < 0.1:
        args.append("--sort-desc")
    if rng.random() < 0.1 and cmd == "radix":
        args.append("--no-merge")
    if rng.random() < 0.1 and cmd == "validate":
        args.append("--validate")
    return args


def test_cli_fuzz_no_traceback(tmp_path: Path) -> None:
    rng = random.Random(42)
    env = _env(tmp_path)
    failures = []
    for _case in range(200):
        cmd = rng.choice(list(COMMANDS))
        args = _gen_args(rng, cmd)
        full = [sys.executable, "-m", "ethscan", cmd, *args, "--format", "json"]
        if cmd == "completion":
            full = [sys.executable, "-m", "ethscan", "completion", "bash",
                    "--format", "json"]
        try:
            p = subprocess.run(full, cwd=str(REPO), env=env,
                               capture_output=True, text=True, timeout=10)
        except subprocess.TimeoutExpired:
            failures.append((cmd, args, "TIMEOUT", "", ""))
            continue
        if "Traceback (most recent call last)" in (p.stderr or ""):
            failures.append((cmd, args, f"RC={p.returncode}", p.stdout[:200],
                             (p.stderr or "")[-400:]))
            continue
        if p.returncode == 0 and cmd not in ("audit", "hash", "jwt") and "--out" not in args:
            try:
                json.loads(p.stdout)
            except Exception as exc:  # noqa: BLE001
                failures.append((cmd, args, "BADJSON", p.stdout[:200], str(exc)))
    assert not failures, f"{len(failures)} fuzz failures; first: {failures[:3]}"


def test_cli_md4_iteration_cap_is_in_band(tmp_path: Path) -> None:
    env = _env(tmp_path)
    p = subprocess.run(
        [sys.executable, "-m", "ethscan", "hash", "--password", "pw",
         "--algorithm", "md4", "--salt", "salt", "--iterations", "100001",
         "--format", "json"],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=10,
    )
    assert p.returncode == 0
    assert "Traceback (most recent call last)" not in (p.stderr or "")
    data = json.loads(p.stdout)
    assert data["results"][0]["hash"] is None
    assert "<= 100000" in data["results"][0]["error"]