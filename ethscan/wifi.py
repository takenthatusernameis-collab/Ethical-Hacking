"""Wi-Fi reconnaissance module for ethscan.

Lists nearby Wi-Fi access points (SSID, BSSID, channel, encryption, signal strength).
On Linux, parses /proc/net/wireless and uses iwlist/iw scan output (shell out with
graceful fallback when tools unavailable). On other platforms, reports platform not supported.
"""
from __future__ import annotations

import io
import json
import platform
import re
import subprocess
from typing import Any

from ethscan.fileio import read_text, csv_writer


def _is_linux() -> bool:
    """Check if running on Linux."""
    return platform.system().lower() == "linux"


_ENCRYPTION_RANK = {"unknown": 0, "open": 1, "wep": 2, "wpa": 3, "wpa2": 4, "wpa3": 5}


def _stronger_encryption(current: str, candidate: str) -> str:
    if _ENCRYPTION_RANK[candidate] > _ENCRYPTION_RANK[current]:
        return candidate
    return current


def _parse_proc_net_wireless(filepath: str = "/proc/net/wireless") -> list[dict[str, Any]]:
    """Parse /proc/net/wireless for interface status.

    The file is read leniently: a byte that is not valid UTF-8 is replaced
    instead of raising, so a hostile or mangled file is used as far as it can
    be read and the command reports what it makes of the result.

    Args:
        filepath: Path to the file.

    Returns:
        The interfaces parsed from the file, or an empty list when it cannot
        be read.
    """
    interfaces: list[dict[str, Any]] = []
    try:
        lines = read_text(filepath).split("\n")
    except OSError:
        return interfaces

    # Skip header lines (first 2 lines)
    for line in lines[2:]:
        line = line.strip()
        if not line:
            continue
        # Format: "face | sta- | Quality | link level noise | nwid crypt frag retry misc | beacon | WE"
        # Example: "wlan0: 0000  45.  -45.  -256    0      0   0   0   0        0"
        parts = line.split()
        if len(parts) < 9:
            continue
        iface = parts[0].rstrip(":")
        try:
            status = int(parts[1])
            link_quality = float(parts[2].rstrip("."))
            signal_level = float(parts[3].rstrip("."))
            noise_level = float(parts[4].rstrip("."))
            interfaces.append({
                "interface": iface,
                "status": status,
                "link_quality": link_quality,
                "signal_level": signal_level,
                "noise_level": noise_level,
            })
        except (ValueError, IndexError):
            continue
    return interfaces


def _run_iwlist_scan(interface: str) -> list[dict[str, Any]]:
    """Run iwlist scan on the given interface and parse results."""
    aps: list[dict[str, Any]] = []
    try:
        result = subprocess.run(
            ["iwlist", interface, "scan"],
            capture_output=True,
            text=True,
            # An SSID is an arbitrary 32-byte string, so the output of the
            # tool can hold bytes that are not valid UTF-8. They are replaced
            # instead of raising a UnicodeDecodeError, which would reach the
            # user as a raw traceback.
            errors="replace",
            timeout=10,
            check=False,
        )
        if result.returncode != 0:
            return aps
        output = result.stdout
    # A failure of the tool is a scan that found nothing, never a crash of the
    # command: the tool that is missing, the tool that fails, the output that
    # cannot be decoded and the failure of a type this module does not know
    # are all reported the same way.
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        OSError,
        UnicodeDecodeError,
    ):
        return aps

    # Parse iwlist output
    # Cell 01 - Address: 00:11:22:33:44:55
    # ESSID:"MyNetwork"
    # Protocol:IEEE 802.11bgn
    # Mode:Master
    # Frequency:2.412 GHz (Channel 1)
    # Encryption key:on
    # Bit Rates:1 Mb/s; 2 Mb/s; ...
    # Quality=45/70  Signal level=-65 dBm
    cell_header_pattern = re.compile(r"Cell\s+\d+\s+-\s+Address:\s+([0-9A-Fa-f:]{17})")
    cell_start_pattern = re.compile(r"Cell\s+\d+")
    essid_pattern = re.compile(r'ESSID:"([^"]*)"')
    freq_pattern = re.compile(r"Frequency:([\d.]+)\s+GHz\s+\(Channel\s+(\d+)\)")
    channel_pattern = re.compile(r"Channel\s+(\d+)")
    enc_pattern = re.compile(r"Encryption key:(on|off)")
    quality_pattern = re.compile(r"Quality=(\d+)/(\d+)\s+Signal level=(-?\d+)\s*dBm")
    wpa_pattern = re.compile(r"\bWPA\b", re.IGNORECASE)
    wpa2_pattern = re.compile(r"\bWPA2\b|WPA Version 2\b", re.IGNORECASE)
    wpa3_pattern = re.compile(r"\bWPA3\b|WPA Version 3\b", re.IGNORECASE)

    current_ap: dict[str, Any] | None = None
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if cell_start_pattern.match(line):
            if current_ap is not None and current_ap["bssid"]:
                aps.append(current_ap)
            current_ap = {"bssid": "", "ssid": "", "channel": None, "frequency": None, "encryption": "unknown", "signal_dbm": None, "quality": None}
            header = cell_header_pattern.match(line)
            if header:
                current_ap["bssid"] = header.group(1).upper()
            continue
        if current_ap is None:
            continue
        m = essid_pattern.search(line)
        if m:
            current_ap["ssid"] = m.group(1)
            # The SSID is an arbitrary string: it must not be scanned for
            # encryption markers, or a network named "WPA2-..." would be
            # reported as WPA2 even when its key is open.
            continue
        m = freq_pattern.search(line)
        if m:
            current_ap["frequency"] = float(m.group(1))
            current_ap["channel"] = int(m.group(2))
        else:
            m = channel_pattern.search(line)
            if m and current_ap["channel"] is None:
                current_ap["channel"] = int(m.group(1))
        m = enc_pattern.search(line)
        if m:
            candidate = "open" if m.group(1) == "off" else "wep"
            current_ap["encryption"] = _stronger_encryption(current_ap["encryption"], candidate)
        m = quality_pattern.search(line)
        if m:
            current_ap["quality"] = f"{m.group(1)}/{m.group(2)}"
            current_ap["signal_dbm"] = int(m.group(3))
        wpa_candidate: str | None = None
        if wpa3_pattern.search(line):
            wpa_candidate = "wpa3"
        elif wpa2_pattern.search(line):
            wpa_candidate = "wpa2"
        elif wpa_pattern.search(line):
            wpa_candidate = "wpa"
        if wpa_candidate is not None:
            current_ap["encryption"] = _stronger_encryption(current_ap["encryption"], wpa_candidate)
    if current_ap is not None and current_ap["bssid"]:
        aps.append(current_ap)
    return aps


def _run_iw_scan(interface: str) -> list[dict[str, Any]]:
    """Run iw scan on the given interface and parse results (modern alternative to iwlist)."""
    aps: list[dict[str, Any]] = []
    try:
        result = subprocess.run(
            ["iw", "dev", interface, "scan"],
            capture_output=True,
            text=True,
            # An SSID is an arbitrary 32-byte string, so the output of the
            # tool can hold bytes that are not valid UTF-8. They are replaced
            # instead of raising a UnicodeDecodeError, which would reach the
            # user as a raw traceback.
            errors="replace",
            timeout=10,
            check=False,
        )
        if result.returncode != 0:
            return aps
        output = result.stdout
    # A failure of the tool is a scan that found nothing, never a crash of the
    # command: the tool that is missing, the tool that fails, the output that
    # cannot be decoded and the failure of a type this module does not know
    # are all reported the same way.
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        OSError,
        UnicodeDecodeError,
    ):
        return aps

    # Parse iw output (similar structure to iwlist but different format)
    # BSS 00:11:22:33:44:55(on wlan0)
    # TSF: 123456789
    # freq: 2412
    # beacon interval: 100
    # capability: ESS Privacy ShortSlotTime (0x0411)
    # signal: -65.00 dBm
    # SSID: MyNetwork
    # Supported rates: 1.0* 2.0* 5.5* 11.0*
    # DS Parameter set: channel 1
    # RSN: ... (indicates WPA2)
    # WPA: ... (indicates WPA1)
    bss_header_pattern = re.compile(r"BSS\s+([0-9A-Fa-f:]{17})")
    freq_pattern = re.compile(r"freq:\s+(\d+)")
    signal_pattern = re.compile(r"signal:\s+(-?\d+\.?\d*)\s*dBm")
    ssid_pattern = re.compile(r"SSID:\s+(.+)")
    channel_pattern = re.compile(r"DS Parameter set:\s+channel\s+(\d+)")
    cap_pattern = re.compile(r"capability:\s+(.+)")
    wpa1_pattern = re.compile(r"WPA:\s+.*")
    wpa2_pattern = re.compile(r"RSN:\s+.*")

    current_ap: dict[str, Any] | None = None
    for line in output.split("\n"):
        line = line.strip()
        m = bss_header_pattern.match(line)
        if m:
            if current_ap and current_ap["bssid"]:
                aps.append(current_ap)
            current_ap = {"bssid": m.group(1).upper(), "ssid": "", "channel": None, "frequency": None, "encryption": "unknown", "signal_dbm": None, "quality": None}
            continue
        if not current_ap:
            continue
        m = ssid_pattern.search(line)
        if m:
            current_ap["ssid"] = m.group(1)
            # The SSID is an arbitrary string: it must not be scanned for
            # encryption markers, or a network named "RSN: ..." would be
            # reported as WPA2 even on an open network.
            continue
        m = freq_pattern.search(line)
        if m:
            current_ap["frequency"] = int(m.group(1)) / 1000.0
        m = signal_pattern.search(line)
        if m:
            current_ap["signal_dbm"] = float(m.group(1))
        m = channel_pattern.search(line)
        if m:
            current_ap["channel"] = int(m.group(1))
        m = cap_pattern.search(line)
        if m:
            caps = m.group(1).lower()
            candidate = "wep" if "privacy" in caps else "open"
            current_ap["encryption"] = _stronger_encryption(current_ap["encryption"], candidate)
        if wpa2_pattern.search(line):
            current_ap["encryption"] = _stronger_encryption(current_ap["encryption"], "wpa2")
        elif wpa1_pattern.search(line):
            current_ap["encryption"] = _stronger_encryption(current_ap["encryption"], "wpa")
    if current_ap and current_ap["bssid"]:
        aps.append(current_ap)
    return aps


def _scan_interface(interface: str) -> list[dict[str, Any]]:
    """Scan a single interface using available tools."""
    # Try iw first (modern), then iwlist (legacy)
    aps = _run_iw_scan(interface)
    if aps:
        return aps
    return _run_iwlist_scan(interface)


def run_wifi(interface: str | None = None) -> dict[str, Any]:
    """Run Wi-Fi reconnaissance.

    Args:
        interface: Optional specific interface to scan. If None, scans all available interfaces.

    Returns:
        Dictionary with scan results including interfaces, access_points, notes, and platform info.
    """
    result: dict[str, Any] = {
        "platform": platform.system(),
        "platform_supported": _is_linux(),
        "interfaces": [],
        "access_points": [],
        "notes": [],
    }

    if not _is_linux():
        result["notes"].append("Platform not supported: Wi-Fi scanning only implemented for Linux.")
        return result

    # Get interface status from /proc/net/wireless
    iface_status = _parse_proc_net_wireless()
    result["interfaces"] = iface_status

    if not iface_status:
        result["notes"].append("No wireless interfaces found in /proc/net/wireless.")
        return result

    # Determine which interfaces to scan
    target_interfaces: list[str] = []
    if interface:
        # User specified an interface - check if it exists
        iface_names = [i["interface"] for i in iface_status]
        if interface in iface_names:
            target_interfaces = [interface]
        else:
            result["notes"].append(f"Specified interface '{interface}' not found in /proc/net/wireless.")
            return result
    else:
        # Scan all interfaces
        target_interfaces = [i["interface"] for i in iface_status]

    # Scan each interface
    all_aps: list[dict[str, Any]] = []
    for iface in target_interfaces:
        try:
            aps = _scan_interface(iface)
        # A scan tool that fails in a way the module does not know is a tool
        # that cannot scan: the failure is named in the notes of the report,
        # never raised.
        except Exception as exc:  # noqa: BLE001 - a scan tool can fail in any way
            result["notes"].append(f"Scan of interface '{iface}' failed: {exc}")
            continue
        if aps:
            for ap in aps:
                ap["interface"] = iface
            all_aps.extend(aps)
        else:
            result["notes"].append(f"No scan results for interface '{iface}' (tools may be unavailable or require root).")

    result["access_points"] = all_aps

    # Deduplicate by BSSID (keep strongest signal)
    seen: dict[str, dict[str, Any]] = {}
    for ap in all_aps:
        bssid = ap.get("bssid")
        if not bssid:
            continue
        if bssid not in seen:
            seen[bssid] = ap
        else:
            sig_new = ap.get("signal_dbm")
            sig_old = seen[bssid].get("signal_dbm")
            if isinstance(sig_new, (int, float)) and isinstance(sig_old, (int, float)) and sig_new > sig_old:
                seen[bssid] = ap
    result["access_points"] = list(seen.values())

    return result


def format_wifi_report_json(results: dict[str, Any]) -> str:
    """Format Wi-Fi scan results as JSON."""
    return json.dumps(results, indent=2, default=str)


def format_wifi_report_markdown(results: dict[str, Any]) -> str:
    """Format Wi-Fi scan results as Markdown."""
    if not isinstance(results, dict):
        results = {}
    lines = ["# Wi-Fi Reconnaissance Report", ""]

    # Platform info
    lines.append("## Platform")
    lines.append(f"- **OS:** {results.get('platform')}")
    lines.append(f"- **Supported:** {'Yes' if results.get('platform_supported') else 'No'}")
    lines.append("")

    # Interfaces
    lines.append("## Wireless Interfaces")
    interfaces = results.get("interfaces") or []
    if not isinstance(interfaces, list):
        interfaces = []
    if interfaces:
        lines.append("| Interface | Status | Link Quality | Signal (dBm) | Noise (dBm) |")
        lines.append("|-----------|--------|--------------|--------------|-------------|")
        for iface in interfaces:
            if not isinstance(iface, dict):
                continue
            lines.append(f"| {iface.get('interface')} | {iface.get('status')} | {iface.get('link_quality')} | {iface.get('signal_level')} | {iface.get('noise_level')} |")
    else:
        lines.append("*No wireless interfaces found.*")
    lines.append("")

    # Access Points
    lines.append("## Access Points")
    access_points = results.get("access_points") or []
    if not isinstance(access_points, list):
        access_points = []
    if access_points:
        lines.append("| Interface | BSSID | SSID | Channel | Freq (GHz) | Encryption | Signal (dBm) | Quality |")
        lines.append("|-----------|-------|------|---------|------------|------------|--------------|---------|")
        for ap in access_points:
            if not isinstance(ap, dict):
                continue
            ssid = ap.get("ssid") if ap.get("ssid") else "<hidden>"
            freq_val = ap.get("frequency")
            freq = f"{freq_val:.3f}" if isinstance(freq_val, (int, float)) else "N/A"
            channel = str(ap.get("channel")) if ap.get("channel") else "N/A"
            signal_val = ap.get("signal_dbm")
            signal = str(signal_val) if signal_val is not None else "N/A"
            quality = ap.get("quality") if ap.get("quality") else "N/A"
            lines.append(f"| {ap.get('interface')} | {ap.get('bssid')} | {ssid} | {channel} | {freq} | {ap.get('encryption')} | {signal} | {quality} |")
    else:
        lines.append("*No access points discovered.*")
    lines.append("")

    # Notes
    notes = results.get("notes") or []
    if not isinstance(notes, list):
        notes = []
    if notes:
        lines.append("## Notes")
        for note in notes:
            lines.append(f"- {note}")

    return "\n".join(lines)


def format_wifi_report_csv(results: dict[str, Any]) -> str:
    """Format Wi-Fi scan results as CSV."""
    if not isinstance(results, dict):
        results = {}
    output = io.StringIO()
    writer = csv_writer(output)

    # Platform info
    writer.writerow(["field", "value"])
    writer.writerow(["platform", results.get("platform", "")])
    writer.writerow(["platform_supported", "true" if results.get("platform_supported") else "false"])

    # Interfaces
    interfaces = results.get("interfaces") or []
    if not isinstance(interfaces, list):
        interfaces = []
    writer.writerow([])
    writer.writerow(["interface", "status", "link_quality", "signal_level", "noise_level"])
    for iface in interfaces:
        if not isinstance(iface, dict):
            continue
        writer.writerow([
            iface.get("interface", ""),
            iface.get("status", ""),
            iface.get("link_quality", ""),
            iface.get("signal_level", ""),
            iface.get("noise_level", ""),
        ])

    # Access Points
    access_points = results.get("access_points") or []
    if not isinstance(access_points, list):
        access_points = []
    writer.writerow([])
    writer.writerow(["interface", "bssid", "ssid", "channel", "frequency_ghz", "encryption", "signal_dbm", "quality"])
    for ap in access_points:
        if not isinstance(ap, dict):
            continue
        ssid = ap.get("ssid", "") if ap.get("ssid") else "<hidden>"
        freq_val = ap.get("frequency")
        freq = f"{freq_val:.3f}" if isinstance(freq_val, (int, float)) else "N/A"
        channel = str(ap.get("channel")) if ap.get("channel") else "N/A"
        signal_val = ap.get("signal_dbm")
        signal = str(signal_val) if signal_val is not None else "N/A"
        quality = ap.get("quality", "") if ap.get("quality") else "N/A"
        writer.writerow([
            ap.get("interface", ""),
            ap.get("bssid", ""),
            ssid,
            channel,
            freq,
            ap.get("encryption", ""),
            signal,
            quality,
        ])

    # Notes
    notes = results.get("notes") or []
    if not isinstance(notes, list):
        notes = []
    if notes:
        writer.writerow([])
        writer.writerow(["note"])
        for note in notes:
            writer.writerow([note])

    return output.getvalue().rstrip("\r\n")