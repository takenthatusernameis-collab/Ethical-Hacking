#!/usr/bin/env python3
"""Independent oracle verification for ethscan.wifi._parse_proc_net_wireless.

This script verifies the pure, offline parser
``ethscan.wifi._parse_proc_net_wireless`` against a stdlib-only oracle over a
hostile matrix of ``/proc/net/wireless`` file contents.

The parser is deterministic and performs no network I/O: it reads a file
leniently (invalid UTF-8 is replaced, not raised), skips the two header lines,
and turns each remaining line with at least nine whitespace-separated fields
into a dict of ``interface``/``status``/``link_quality``/``signal_level``/
``noise_level`` when the numeric fields parse.

The oracle below re-implements that contract from scratch using only the
standard library (``open``/``bytes.decode``/``str.split``/``int``/``float``)
and never calls into ``ethscan`` beyond the function under test. A mismatch
indicates a genuine defect in either the implementation or the oracle.

The script runs silently on success, prints mismatches on failure, and exits
with a non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import os
import random
import sys
import tempfile
from typing import Any

from ethscan.wifi import _parse_proc_net_wireless

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementation using stdlib only
# ──────────────────────────────────────────────────────────────────────────────


def _read_lenient(path: str) -> str | None:
    """Read ``path`` as UTF-8 with replacement, or ``None`` when unreadable.

    Mirrors the documented lenient read without reusing ``ethscan.fileio``:
    a byte that is not valid UTF-8 becomes U+FFFD instead of raising, and any
    ``OSError`` (missing file, permission, directory) yields ``None``.
    """
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError:
        return None
    return raw.decode("utf-8", errors="replace")


def _to_float(text: str) -> float:
    """Parse a link/level field: drop trailing dots, then ``float``.

    ``float`` accepts surrounding whitespace, a leading sign, ``nan``/``inf``
    and exponent forms; anything else raises ``ValueError`` (caught by caller).
    """
    return float(text.rstrip("."))


def oracle_parse_proc_net_wireless(path: str) -> list[dict[str, Any]]:
    """Oracle for ``_parse_proc_net_wireless`` using stdlib only.

    Re-implements the contract independently of the implementation:

    - Unreadable file -> ``[]``.
    - Split content on ``"\\n"`` and ignore the first two (header) lines.
    - Blank (post-strip) lines are skipped.
    - A line needs at least nine whitespace-separated fields.
    - ``interface`` is field 0 with any trailing ``":"`` removed.
    - ``status`` is ``int(field 1)``; the next three fields are floats with
      trailing ``"."`` removed.
    - A line whose numeric fields do not parse is skipped (no partial row).
    """
    content = _read_lenient(path)
    if content is None:
        return []

    parsed: list[dict[str, Any]] = []
    for line in content.split("\n")[2:]:
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split()
        if len(parts) < 9:
            continue
        interface = parts[0].rstrip(":")
        try:
            status = int(parts[1])
            link_quality = _to_float(parts[2])
            signal_level = _to_float(parts[3])
            noise_level = _to_float(parts[4])
        except (ValueError, IndexError):
            continue
        parsed.append(
            {
                "interface": interface,
                "status": status,
                "link_quality": link_quality,
                "signal_level": signal_level,
                "noise_level": noise_level,
            }
        )
    return parsed


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators (file contents as bytes)
# ──────────────────────────────────────────────────────────────────────────────

_HEADER = (
    b"Inter-| sta-|   Quality        |   Discarded packets               "
    b"| Missed | WE\n"
    b" face | tus | link level noise |  nwid  crypt   frag  retry   misc "
    b"| beacon | 22\n"
)

_ROW = b" wlan0: 0000  45.  -45.  -256    0      0   0   0   0        0\n"


def generate_hostile_files() -> list[bytes]:
    """Return a hostile matrix of ``/proc/net/wireless`` file contents."""
    files: list[bytes] = []

    # Empty / header-only / no trailing newline
    files.append(b"")
    files.append(_HEADER)
    files.append(_HEADER.rstrip(b"\n"))
    files.append(b"\n\n")
    files.append(b"\n\n\n")

    # A single valid row (with and without trailing newline)
    files.append(_HEADER + _ROW)
    files.append(_HEADER + _ROW.rstrip(b"\n"))

    # Fewer than two header lines but a data line present (data is skipped)
    files.append(_ROW)
    files.append(b"only one header\n" + _ROW)

    # Multiple interfaces, blank lines interspersed
    files.append(
        _HEADER
        + b" wlan0: 0000  45.  -45.  -256    0  0  0  0  0   0\n"
        + b"\n"
        + b"   \n"
        + b" wlan1: 0000  30.  -60.  -200    0  0  0  0  0   0\n"
    )

    # Too few fields (< 9)
    files.append(_HEADER + b" wlan0: 0000  45.  -45.\n")
    files.append(_HEADER + b" a b c d e f g h\n")  # exactly 8 fields
    files.append(_HEADER + b" a b c d e f g h i\n")  # exactly 9 fields

    # Non-numeric status / fields
    files.append(_HEADER + b" wlan0: nope  45.  -45.  -256  0 0 0 0 0\n")
    files.append(_HEADER + b" wlan0: 0000  bad  -45.  -256  0 0 0 0 0\n")
    files.append(_HEADER + b" wlan0: 0000  45.  bad  -256  0 0 0 0 0\n")
    files.append(_HEADER + b" wlan0: 0000  45.  -45.  bad  0 0 0 0 0\n")

    # Float / int edge forms
    for num in (b"45", b"45.", b"45.5", b".5", b"-.5", b"+5", b"1e3",
                b"1E3", b"-0", b"0", b"00", b"nan", b"inf", b"-inf", b"Infinity"):
        files.append(_HEADER + b" wlan0: 0000  " + num + b"  " + num + b"  "
                     + num + b"  0 0 0 0 0\n")
    for status in (b"0000", b"0", b"-1", b"+7", b"999999999999999999999",
                   b"0x10", b"1.0", b" 5 "):
        files.append(_HEADER + b" wlan0: " + status + b"  45.  -45.  -256  0 0 0 0 0\n")

    # Interface name shapes
    for iface in (b"wlan0:", b"wlan0", b":", b"a:b:", b"eth0.100:", b"\xffbad:"):
        files.append(_HEADER + iface + b" 0000  45.  -45.  -256  0 0 0 0 0\n")

    # Extra columns beyond the nine required (ignored)
    files.append(_HEADER + _ROW + b" extra columns here\n")

    # Control characters and null bytes inside fields
    files.append(_HEADER + b" wlan\x000: 0000  45.  -45.  -256  0 0 0 0 0\n")
    files.append(_HEADER + b" wlan0:\t0000\t45.\t-45.\t-256\t0\t0\t0\t0\t0\n")

    # Non-UTF8 bytes sprinkled through an otherwise valid row
    files.append(_HEADER + b" wlan0: 0000  45.  -45.  -256  0 0 0 0 0 \xff bad\n")
    files.append(_HEADER + b" \xffwlan0: 0000  45.  -45.  -256  0 0 0 0 0\n")

    # Unicode interface + fields
    files.append(_HEADER + " wlané: 0000  45.  -45.  -256  0 0 0 0 0\n".encode())
    files.append(_HEADER + " インターフェース: 0000  1.  2.  3.  0 0 0 0 0\n".encode())

    # Very long line (many fields) and very long single field
    files.append(_HEADER + b" wlan0: 0000  45.  -45.  -256  " + b" ".join([b"0"] * 5000) + b"\n")
    files.append(_HEADER + b" " + b"x" * 20000 + b" 0000  45.  -45.  -256  0 0 0 0 0\n")

    # CRLF line endings (the trailing \r is stripped by str.strip)
    files.append(_HEADER.replace(b"\n", b"\r\n") + _ROW.replace(b"\n", b"\r\n"))

    return files


def _random_files(rng: random.Random, count: int) -> list[bytes]:
    """Generate randomized hostile file contents."""
    fields = [
        b"wlan0:", b"wlan1", b":", b"a:b:", b"\xffx:", b"eth0.1:",
        b"0000", b"0", b"-1", b"+3", b"nope", b"", b"   ",
        b"45.", b"-45.", b".5", b"1e3", b"nan", b"inf", b"bad",
        b"0", b"0", b"0", b"0", b"0",
        b"\x00", b"\t", b"extra", b"x" * 50,
    ]
    files: list[bytes] = []
    for _ in range(count):
        n_lines = rng.randint(0, 6)
        lines: list[bytes] = []
        for _ in range(n_lines):
            n_fields = rng.randint(0, 14)
            lines.append(b" ".join(rng.choice(fields) for _ in range(n_fields)))
        body = b"\n".join(lines)
        if rng.random() < 0.5:
            body = _HEADER + body
        if rng.random() < 0.2:
            body = body.replace(b"\n", b"\r\n")
        files.append(body)
    return files


# ──────────────────────────────────────────────────────────────────────────────
# Comparison + verification
# ──────────────────────────────────────────────────────────────────────────────


def _float_eq(a: float, b: float) -> bool:
    """NaN-aware float equality (``nan == nan`` is treated as equal)."""
    if isinstance(a, float) and isinstance(b, float):
        if a != a and b != b:  # both NaN
            return True
    return a == b


def _rows_equal(ours: list[dict[str, Any]], oracle: list[dict[str, Any]]) -> bool:
    """Exact row-count and field comparison with NaN-aware float handling."""
    if len(ours) != len(oracle):
        return False
    for o_row, e_row in zip(ours, oracle, strict=False):
        if set(o_row) != set(e_row):
            return False
        if o_row["interface"] != e_row["interface"]:
            return False
        if o_row["status"] != e_row["status"]:
            return False
        for key in ("link_quality", "signal_level", "noise_level"):
            if not _float_eq(o_row[key], e_row[key]):
                return False
    return True


def verify_parse() -> list[tuple[str, str, str]]:
    """Verify the parser against the oracle over the hostile matrix.

    Returns a list of mismatches as ``(label, ours, oracle)``.
    """
    mismatches: list[tuple[str, str, str]] = []
    files = generate_hostile_files()
    rng = random.Random(20261205)
    files.extend(_random_files(rng, 4000))

    with tempfile.TemporaryDirectory() as tmp:
        # Missing-file case (unreadable -> []).
        missing = os.path.join(tmp, "does-not-exist")
        try:
            ours = _parse_proc_net_wireless(missing)
        except Exception as e:  # noqa: BLE001 - any raise is a defect here
            mismatches.append(("missing-file", f"EXCEPTION: {type(e).__name__}: {e}", "[]"))
        else:
            if ours != []:
                mismatches.append(("missing-file", repr(ours), "[]"))

        for i, content in enumerate(files):
            path = os.path.join(tmp, f"wireless-{i}")
            with open(path, "wb") as handle:
                handle.write(content)
            try:
                ours = _parse_proc_net_wireless(path)
            except Exception as e:  # noqa: BLE001 - any raise is a defect here
                mismatches.append((f"case#{i}", f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
                continue
            oracle = oracle_parse_proc_net_wireless(path)
            if not _rows_equal(ours, oracle):
                mismatches.append((f"case#{i} content={content!r}", repr(ours), repr(oracle)))

    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────


def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    print("Verifying _parse_proc_net_wireless...", file=sys.stderr)
    mismatches = verify_parse()
    if mismatches:
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
        print(f"\n=== TOTAL MISMATCHES: {len(mismatches)} ===", file=sys.stderr)
        for label, ours, oracle in mismatches[:20]:
            print(f"  {label} => ours={ours}, oracle={oracle}", file=sys.stderr)
        if len(mismatches) > 20:
            print(f"  ... and {len(mismatches) - 20} more", file=sys.stderr)
        return 1

    print("  OK", file=sys.stderr)
    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())