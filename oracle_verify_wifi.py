#!/usr/bin/env python3
"""Independent oracle verification for ethscan.wifi's parsers.

This script verifies the Wi-Fi parsers
``ethscan.wifi._parse_proc_net_wireless``, ``_run_iwlist_scan`` and
``_run_iw_scan`` against stdlib-only oracles over hostile matrices.

The parsers are deterministic and perform no network I/O: the first reads a
file leniently (invalid UTF-8 is replaced, not raised), while the other two
parse captured ``iwlist``/``iw`` scan output. For the latter two the tool
invocation is stubbed in this script, so the parsing is exercised offline.

The parsers skip headers, ignore malformed lines, and report each access point
with ``bssid``/``ssid``/``channel``/``frequency``/``encryption``/
``signal_dbm``/``quality``. Encryption is the strongest of the observed
WEP/WPA/WPA2/WPA3 markers, with an open network inferred from a capability
line that lacks Privacy.

The oracle below re-implements that contract from scratch using only the
standard library and never calls into ``ethscan`` beyond the function under
test. A mismatch indicates a genuine defect in either the implementation or
the oracle.

The script runs silently on success, prints mismatches on failure, and exits
with a non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from typing import Any, Iterator
from unittest.mock import patch

import ethscan.wifi as wifi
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


def _new_ap(bssid: str) -> dict[str, Any]:
    return {
        "bssid": bssid,
        "ssid": "",
        "channel": None,
        "frequency": None,
        "encryption": "unknown",
        "signal_dbm": None,
        "quality": None,
    }


_ENCRYPTION_RANK = {"unknown": 0, "open": 1, "wep": 2, "wpa": 3, "wpa2": 4, "wpa3": 5}


def _stronger(current: str, candidate: str) -> str:
    if _ENCRYPTION_RANK[candidate] > _ENCRYPTION_RANK[current]:
        return candidate
    return current


def oracle_parse_iwlist(output: str) -> list[dict[str, Any]]:
    """Oracle for the iwlist scanner output parser (stdlib only)."""
    aps: list[dict[str, Any]] = []
    ap: dict[str, Any] | None = None
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if re.match(r"Cell\s+\d+", line):
            if ap is not None and ap["bssid"]:
                aps.append(ap)
            ap = _new_ap("")
            header = re.match(r"Cell\s+\d+\s+-\s+Address:\s+([0-9A-Fa-f:]{17})", line)
            if header:
                ap["bssid"] = header.group(1).upper()
            continue
        if ap is None:
            continue
        m = re.search(r'ESSID:"([^"]*)"', line)
        if m:
            ap["ssid"] = m.group(1)
            # The SSID is arbitrary data: never scan it for encryption markers.
            continue
        m = re.search(r"Frequency:([\d.]+)\s+GHz\s+\(Channel\s+(\d+)\)", line)
        if m:
            ap["frequency"] = float(m.group(1))
            ap["channel"] = int(m.group(2))
        else:
            m = re.search(r"Channel\s+(\d+)", line)
            if m and ap["channel"] is None:
                ap["channel"] = int(m.group(1))
        m = re.search(r"Encryption key:(on|off)", line)
        if m:
            candidate = "open" if m.group(1) == "off" else "wep"
            ap["encryption"] = _stronger(ap["encryption"], candidate)
        m = re.search(r"Quality=(\d+)/(\d+)\s+Signal level=(-?\d+)\s*dBm", line)
        if m:
            ap["quality"] = f"{m.group(1)}/{m.group(2)}"
            ap["signal_dbm"] = int(m.group(3))
        if re.search(r"\bWPA3\b|WPA Version 3\b", line, re.IGNORECASE):
            ap["encryption"] = _stronger(ap["encryption"], "wpa3")
        elif re.search(r"\bWPA2\b|WPA Version 2\b", line, re.IGNORECASE):
            ap["encryption"] = _stronger(ap["encryption"], "wpa2")
        elif re.search(r"\bWPA\b", line, re.IGNORECASE):
            ap["encryption"] = _stronger(ap["encryption"], "wpa")
    if ap is not None and ap["bssid"]:
        aps.append(ap)
    return aps


def oracle_parse_iw(output: str) -> list[dict[str, Any]]:
    """Oracle for the iw scanner output parser (stdlib only)."""
    aps: list[dict[str, Any]] = []
    ap: dict[str, Any] | None = None
    for raw_line in output.splitlines():
        line = raw_line.strip()
        m = re.match(r"BSS\s+([0-9A-Fa-f:]{17})", line)
        if m:
            if ap is not None and ap["bssid"]:
                aps.append(ap)
            ap = _new_ap(m.group(1).upper())
            continue
        if ap is None:
            continue
        m = re.search(r"SSID:\s+(.+)", line)
        if m:
            ap["ssid"] = m.group(1)
            # The SSID is arbitrary data: never scan it for encryption markers.
            continue
        m = re.search(r"freq:\s+(\d+)", line)
        if m:
            ap["frequency"] = int(m.group(1)) / 1000.0
        m = re.search(r"signal:\s+(-?\d+\.?\d*)\s*dBm", line)
        if m:
            ap["signal_dbm"] = float(m.group(1))
        m = re.search(r"DS Parameter set:\s+channel\s+(\d+)", line)
        if m:
            ap["channel"] = int(m.group(1))
        m = re.search(r"capability:\s+(.*)", line, re.IGNORECASE)
        if m:
            caps = m.group(1).lower()
            candidate = "wep" if "privacy" in caps else "open"
            ap["encryption"] = _stronger(ap["encryption"], candidate)
        if re.search(r"RSN:\s+", line, re.IGNORECASE):
            ap["encryption"] = _stronger(ap["encryption"], "wpa2")
        elif re.search(r"WPA:\s+", line, re.IGNORECASE):
            ap["encryption"] = _stronger(ap["encryption"], "wpa")
    if ap is not None and ap["bssid"]:
        aps.append(ap)
    return aps


def _ap_rows_equal(ours: list[dict[str, Any]], oracle: list[dict[str, Any]]) -> bool:
    if len(ours) != len(oracle):
        return False
    for o_row, e_row in zip(ours, oracle, strict=False):
        if set(o_row) != set(e_row):
            return False
        for key in o_row:
            if key in ("frequency", "signal_dbm"):
                if not _float_eq(o_row[key], e_row[key]):
                    return False
            elif o_row[key] != e_row[key]:
                return False
    return True


@contextmanager
def _stub_tool_output(output: str) -> Iterator[None]:
    def fake_run(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0, output, "")

    with patch.object(wifi.subprocess, "run", fake_run):
        yield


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


def _iwlist_cell(
    number: int,
    bssid: str,
    ssid: str,
    *,
    key: str | None = "on",
    ieee_lines: list[str] | None = None,
    freq: float | None = 2.412,
    channel: int | None = 1,
    signal: int | None = -65,
    quality: str | None = "45/70",
    include_key: bool = True,
    include_quality: bool = True,
) -> str:
    lines = [f"Cell {number:02d} - Address: {bssid}", f'ESSID:"{ssid}"']
    if freq is not None and channel is not None:
        lines.append(f"Frequency:{freq} GHz (Channel {channel})")
    elif channel is not None:
        lines.append(f"Channel {channel}")
    if include_key and key is not None:
        lines.append(f"Encryption key:{key}")
    if include_quality and signal is not None and quality is not None:
        lines.append(f"Quality={quality}  Signal level={signal} dBm")
    lines.extend(ieee_lines or [])
    return "\n".join(lines) + "\n"


def _iw_bss(
    bssid: str,
    ssid: str,
    *,
    freq: int | None = 2412,
    channel: int | None = 1,
    signal: float | None = -65.0,
    capability: str | None = "ESS Privacy ShortSlotTime (0x0411)",
    rsn: bool = False,
    wpa: bool = False,
    extra: list[str] | None = None,
) -> str:
    lines = [f"BSS {bssid}(on wlan0)"]
    if freq is not None:
        lines.append(f"freq: {freq}")
    if channel is not None:
        lines.append(f"DS Parameter set: channel {channel}")
    if capability is not None:
        lines.append(f"capability: {capability}")
    if signal is not None:
        lines.append(f"signal: {signal} dBm")
    lines.append(f"SSID: {ssid}")
    if rsn:
        lines.append("RSN:     * Version: 1")
    if wpa:
        lines.append("WPA:     * Version: 1")
    lines.extend(extra or [])
    return "\n".join(lines) + "\n"


def generate_iwlist_outputs() -> list[str]:
    """Return a matrix of realistic and hostile iwlist scan outputs."""
    outputs: list[str] = [
        _iwlist_cell(1, "00:11:22:33:44:55", "OpenNet", key="off"),
        _iwlist_cell(1, "00:11:22:33:44:55", "WEPNet", key="on"),
        _iwlist_cell(1, "00:11:22:33:44:55", "WPANet", key="on", ieee_lines=["IE: WPA Version 1"]),
        _iwlist_cell(1, "00:11:22:33:44:55", "WPA2NetA", key="on", ieee_lines=["IE: WPA2 Version 1"]),
        _iwlist_cell(1, "00:11:22:33:44:55", "WPA2NetB", key="on", ieee_lines=["IE: IEEE 802.11i/WPA2 Version 1"]),
        _iwlist_cell(1, "00:11:22:33:44:55", "WPA2NetC", key="on", ieee_lines=["IE: WPA Version 2"]),
        _iwlist_cell(1, "00:11:22:33:44:55", "WPA3Net", key="on", ieee_lines=["IE: WPA3 Version 1"]),
        _iwlist_cell(1, "00:11:22:33:44:55", "WPA2ThenWPA", key="on", ieee_lines=["IE: IEEE 802.11i/WPA2 Version 1", "IE: WPA Version 1"]),
        _iwlist_cell(1, "00:11:22:33:44:55", "WPAThenWPA2", key="on", ieee_lines=["IE: WPA Version 1", "IE: WPA2 Version 1"]),
        _iwlist_cell(1, "00:11:22:33:44:55", "OpenThenWPA2", key="off", ieee_lines=["IE: WPA2 Version 1"]),
        _iwlist_cell(1, "00:11:22:33:44:55", "WPA2-Free Public", key="off"),
        "Cell 01 - Address: 00:11:22:33:44:55\n"
        'ESSID:"KeyAfter"\n'
        "Frequency:2.412 GHz (Channel 1)\n"
        "IE: WPA2 Version 1\n"
        "Encryption key:off\n",
        _iwlist_cell(1, "00:11:22:33:44:55", "MissingFields", key=None, freq=None, channel=None, signal=None, quality=None, include_key=False, include_quality=False),
        _iwlist_cell(1, "00:11:22:33:44:55", "ChannelFallback", key="off", freq=None, channel=6, include_quality=False),
        _iwlist_cell(1, "00:11:22:33:44:55", "Cell Tower", key="off"),
        _iwlist_cell(1, "00:11:22:33:44:55", "Cell 01 - Address: FF:EE:DD:CC:BB:AA", key="on"),
        _iwlist_cell(1, "00:11:22:33:44:55", "Home Network", key="on", ieee_lines=["IE: WPA2 Version 1"]),
        _iwlist_cell(1, "00:11:22:33:44:55", "Café WiFi", key="off"),
        _iwlist_cell(1, "00:11:22:33:44:55", "", key="off"),
        _iwlist_cell(1, "00:11:22:33:44:55", "A B C", key="on", ieee_lines=["IE: WPA3 Version 1"]),
        _iwlist_cell(1, "00:11:22:33:44:55", "Open", key="off")
        + _iwlist_cell(2, "AA:BB:CC:DD:EE:FF", "WPA2", key="on", ieee_lines=["IE: WPA2 Version 1"]),
        "wlan0 Scan completed :\n"
        + _iwlist_cell(1, "00:11:22:33:44:55", "OpenNet", key="off").replace("\n", "\r\n"),
        "Cell 01 - Address: 00:11:22:33:44:55\n"
        'ESSID:"MalformedHeader"\n'
        "Frequency:2.412 GHz (Channel 1)\n"
        "Encryption key:off\n"
        "Cell 99 - Address: not-a-mac\n"
        "Quality=45/70  Signal level=-65 dBm\n",
        _iwlist_cell(1, "00:11:22:33:44:55", "First", key="off")
        + _iwlist_cell(2, "00:11:22:33:44:55", "Second", key="on", ieee_lines=["IE: WPA2 Version 1"]),
        "",
        "Cell 01 - Address: 00:11:22:33:44:55\n",
        "Cell 01 - Address: 00:11:22:33:44:55\nESSID:\"NoNewline",
        "garbage\nCell 02 - Address: AA:BB:CC:DD:EE:FF\nESSID:\"X\"\n",
        "Cell 01 - Address: 00:11:22:33:44:55\n"
        'ESSID:"Cell 02 - Address: AA:BB:CC:DD:EE:FF"\n'
        "Encryption key:off\n",
    ]

    rng = random.Random(20261226)
    field_lines = [
        "ESSID:\"RandomNet\"",
        "ESSID:\"Cell Tower\"",
        "ESSID:\"\"",
        "Encryption key:on",
        "Encryption key:off",
        "Frequency:2.437 GHz (Channel 11)",
        "Channel 6",
        "Quality=42/70  Signal level=-70 dBm",
        "IE: WPA Version 1",
        "IE: WPA2 Version 1",
        "IE: IEEE 802.11i/WPA2 Version 1",
        "IE: WPA3 Version 1",
        "IE: WPA Version 2",
        "IE: WPA Version 3",
        "Bit Rates:1 Mb/s",
        "Mode:Master",
        "Extra:tsf=1",
        "",
    ]
    for _ in range(400):
        lines = [
            f"Cell {rng.randint(1, 3):02d} - Address: "
            f"{rng.choice(['00:11:22:33:44:55', 'AA:BB:CC:DD:EE:FF', 'FF:EE:DD:CC:BB:AA'])}"
        ]
        for _ in range(rng.randint(1, 8)):
            lines.append(rng.choice(field_lines))
        text = "\n".join(lines)
        if rng.random() < 0.8:
            text += "\n"
        if rng.random() < 0.2:
            text = text.replace("\n", "\r\n")
        outputs.append(text)
    return outputs


def generate_iw_outputs() -> list[str]:
    """Return a matrix of realistic and hostile iw scan outputs."""
    outputs: list[str] = [
        _iw_bss("00:11:22:33:44:55", "OpenNet", capability="ESS ShortSlotTime (0x0411)"),
        _iw_bss("00:11:22:33:44:55", "BSS 00:11:22:33:44:55", capability="ESS ShortSlotTime (0x0411)"),
        _iw_bss("00:11:22:33:44:55", "WEPNet", capability="Privacy"),
        _iw_bss("00:11:22:33:44:55", "WPANet", capability="ESS Privacy ShortSlotTime (0x0411)", wpa=True),
        _iw_bss("00:11:22:33:44:55", "WPA2Net", capability="ESS Privacy ShortSlotTime (0x0411)", rsn=True),
        _iw_bss("00:11:22:33:44:55", "RSNThenWPA", capability=None, extra=["RSN:     * Version: 1", "WPA:     * Version: 1"]),
        _iw_bss("00:11:22:33:44:55", "WPAThenRSN", capability=None, extra=["WPA:     * Version: 1", "RSN:     * Version: 1"]),
        _iw_bss("00:11:22:33:44:55", "OpenThenRSN", capability="ESS ShortSlotTime (0x0411)", extra=["RSN:     * Version: 1"]),
        _iw_bss("00:11:22:33:44:55", "RSN: Free Public", capability="ESS ShortSlotTime (0x0411)"),
        _iw_bss("00:11:22:33:44:55", "NoCapability", capability=None),
        _iw_bss("00:11:22:33:44:55", "MissingFields", capability=None, freq=None, channel=None, signal=None),
        _iw_bss("00:11:22:33:44:55", "Open", capability="ESS ShortSlotTime (0x0411)")
        + _iw_bss("AA:BB:CC:DD:EE:FF", "WPA2", capability="ESS Privacy ShortSlotTime (0x0411)", rsn=True),
        "stray line\n"
        + _iw_bss("00:11:22:33:44:55", "OpenNet", capability="ESS ShortSlotTime (0x0411)"),
        "BSS zz:zz:zz:zz:zz:zz(on wlan0)\nSSID: Bad\n"
        + _iw_bss("00:11:22:33:44:55", "OpenNet", capability="ESS ShortSlotTime (0x0411)"),
        _iw_bss("00:11:22:33:44:55", "OpenNet", capability="ESS ShortSlotTime (0x0411)").replace("\n", "\r\n"),
        "",
        "BSS 00:11:22:33:44:55(on wlan0)\n",
        "BSS 00:11:22:33:44:55(on wlan0)\nSSID:\"NoNewline",
    ]

    rng = random.Random(20261227)
    field_lines = [
        "freq: 2412",
        "freq: 5180",
        "signal: -65.00 dBm",
        "signal: -70 dBm",
        "SSID: Net",
        "SSID: ",
        "DS Parameter set: channel 6",
        "capability: ESS Privacy ShortSlotTime (0x0411)",
        "capability: ESS ShortSlotTime (0x0411)",
        "capability: Privacy",
        "RSN:     * Version: 1",
        "WPA:     * Version: 1",
        "Supported rates: 1.0* 2.0*",
        "",
    ]
    for _ in range(400):
        lines = [f"BSS {rng.choice(['00:11:22:33:44:55', 'AA:BB:CC:DD:EE:FF', 'FF:EE:DD:CC:BB:AA'])}(on wlan0)"]
        for _ in range(rng.randint(1, 8)):
            lines.append(rng.choice(field_lines))
        text = "\n".join(lines)
        if rng.random() < 0.8:
            text += "\n"
        if rng.random() < 0.2:
            text = text.replace("\n", "\r\n")
        outputs.append(text)
    return outputs


def verify_runners() -> list[tuple[str, str, str]]:
    """Verify the iwlist/iw runners against the oracles over the matrix."""
    mismatches: list[tuple[str, str, str]] = []
    for i, output in enumerate(generate_iwlist_outputs()):
        with _stub_tool_output(output):
            ours = wifi._run_iwlist_scan("wlan0")
        oracle = oracle_parse_iwlist(output)
        if not _ap_rows_equal(ours, oracle):
            mismatches.append((f"iwlist#{i} output={output!r}", repr(ours), repr(oracle)))
    for i, output in enumerate(generate_iw_outputs()):
        with _stub_tool_output(output):
            ours = wifi._run_iw_scan("wlan0")
        oracle = oracle_parse_iw(output)
        if not _ap_rows_equal(ours, oracle):
            mismatches.append((f"iw#{i} output={output!r}", repr(ours), repr(oracle)))
    return mismatches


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
    print("Verifying iwlist/iw runners...", file=sys.stderr)
    mismatches.extend(verify_runners())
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