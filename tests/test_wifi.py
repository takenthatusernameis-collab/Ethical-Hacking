"""Tests for the ethscan wifi module."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from ethscan.wifi import (
    _is_linux,
    _parse_proc_net_wireless,
    _run_iw_scan,
    _run_iwlist_scan,
    _scan_interface,
    format_wifi_report_csv,
    format_wifi_report_json,
    format_wifi_report_markdown,
    run_wifi,
)

# ---------------------------------------------------------------------------
# Platform detection
# ---------------------------------------------------------------------------


def test_is_linux() -> None:
    assert isinstance(_is_linux(), bool)


# ---------------------------------------------------------------------------
# /proc/net/wireless parsing
# ---------------------------------------------------------------------------


def test_parse_proc_net_wireless_missing_file(tmp_path: Path) -> None:
    result = _parse_proc_net_wireless("/nonexistent/path")
    assert result == []


def test_parse_proc_net_wireless_empty(tmp_path: Path) -> None:
    content = "Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE\n face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22\n"
    f = tmp_path / "wireless"
    f.write_text(content)
    result = _parse_proc_net_wireless(str(f))
    assert result == []


def test_parse_proc_net_wireless_valid(tmp_path: Path) -> None:
    content = """Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE
 face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22
 wlan0: 0000  45.  -45.  -256    0      0   0   0   0        0
 wlan1: 0000  30.  -60.  -200    0      0   0   0   0        0
"""
    f = tmp_path / "wireless"
    f.write_text(content)
    result = _parse_proc_net_wireless(str(f))
    assert len(result) == 2
    assert result[0]["interface"] == "wlan0"
    assert result[0]["status"] == 0
    assert result[0]["link_quality"] == 45.0
    assert result[0]["signal_level"] == -45.0
    assert result[0]["noise_level"] == -256.0
    assert result[1]["interface"] == "wlan1"


def test_parse_proc_net_wireless_malformed_lines(tmp_path: Path) -> None:
    content = """Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE
 face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22
 wlan0: 0000  45.  -45.  -256    0      0   0   0   0        0
 invalid line
 wlan1: not numbers
"""
    f = tmp_path / "wireless"
    f.write_text(content)
    result = _parse_proc_net_wireless(str(f))
    assert len(result) == 1
    assert result[0]["interface"] == "wlan0"


def test_parse_proc_net_wireless_with_empty_lines(tmp_path: Path) -> None:
    content = """Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE
 face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22
 wlan0: 0000  45.  -45.  -256    0      0   0   0   0        0

 wlan1: 0000  30.  -60.  -200    0      0   0   0   0        0
"""
    f = tmp_path / "wireless"
    f.write_text(content)
    result = _parse_proc_net_wireless(str(f))
    assert len(result) == 2
    assert result[0]["interface"] == "wlan0"
    assert result[1]["interface"] == "wlan1"


def test_parse_proc_net_wireless_unparseable_numbers(tmp_path: Path) -> None:
    content = """Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE
 face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22
 wlan0: not_a_number  45.  -45.  -256    0      0   0   0   0        0
 wlan1: 0000  30.  -60.  -200    0      0   0   0   0        0
"""
    f = tmp_path / "wireless"
    f.write_text(content)
    result = _parse_proc_net_wireless(str(f))
    assert len(result) == 1
    assert result[0]["interface"] == "wlan1"


def test_parse_proc_net_wireless_not_utf8(tmp_path: Path) -> None:
    """A file with a byte that is not valid UTF-8 is read leniently."""
    content = (
        b"Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE\n"
        b" face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22\n"
        b" wlan0: 0000  45.  -45.  -256    0      0   0   0   0        0 \xff bad\n"
    )
    f = tmp_path / "wireless"
    f.write_bytes(content)
    result = _parse_proc_net_wireless(str(f))
    assert len(result) == 1
    assert result[0]["interface"] == "wlan0"


def test_parse_proc_net_wireless_null_byte(tmp_path: Path) -> None:
    """A file with a null byte is read leniently."""
    content = (
        b"Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE\n"
        b" face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22\n"
        b" wlan0: 0000  45.  -45.  -256    0      0   0   0   0        0 \x00 bad\n"
    )
    f = tmp_path / "wireless"
    f.write_bytes(content)
    result = _parse_proc_net_wireless(str(f))
    assert len(result) == 1
    assert result[0]["interface"] == "wlan0"


# ---------------------------------------------------------------------------
# iwlist scan parsing
# ---------------------------------------------------------------------------


def test_run_iwlist_scan_not_found() -> None:
    with patch("subprocess.run", side_effect=FileNotFoundError):
        result = _run_iwlist_scan("wlan0")
        assert result == []


def test_run_iwlist_scan_error() -> None:
    mock_result = MagicMock(returncode=1, stdout="", stderr="error")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iwlist_scan("wlan0")
        assert result == []


def test_run_iwlist_scan_valid() -> None:
    output = """wlan0     Scan completed :
          Cell 01 - Address: 00:11:22:33:44:55
                    ESSID:"TestNetwork"
                    Protocol:IEEE 802.11bgn
                    Mode:Master
                    Frequency:2.412 GHz (Channel 1)
                    Encryption key:on
                    Bit Rates:1 Mb/s; 2 Mb/s; 5.5 Mb/s; 11 Mb/s
                    Quality=45/70  Signal level=-65 dBm
                    Extra:tsf=0000000000000000
          Cell 02 - Address: AA:BB:CC:DD:EE:FF
                    ESSID:"OpenNetwork"
                    Protocol:IEEE 802.11bgn
                    Mode:Master
                    Frequency:2.437 GHz (Channel 6)
                    Encryption key:off
                    Bit Rates:1 Mb/s; 2 Mb/s; 5.5 Mb/s; 11 Mb/s
                    Quality=30/70  Signal level=-80 dBm
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iwlist_scan("wlan0")
        assert len(result) == 2
        assert result[0]["bssid"] == "00:11:22:33:44:55"
        assert result[0]["ssid"] == "TestNetwork"
        assert result[0]["channel"] == 1
        assert result[0]["frequency"] == 2.412
        assert result[0]["encryption"] == "wep"
        assert result[0]["signal_dbm"] == -65
        assert result[0]["quality"] == "45/70"
        assert result[1]["bssid"] == "AA:BB:CC:DD:EE:FF"
        assert result[1]["ssid"] == "OpenNetwork"
        assert result[1]["encryption"] == "open"


def test_run_iwlist_scan_wpa() -> None:
    output = """wlan0     Scan completed :
          Cell 01 - Address: 00:11:22:33:44:55
                    ESSID:"WPANetwork"
                    Protocol:IEEE 802.11bgn
                    Mode:Master
                    Frequency:2.412 GHz (Channel 1)
                    Encryption key:on
                    Quality=45/70  Signal level=-65 dBm
                    IE: WPA Version 1
                    IE: IEEE 802.11i/WPA2 Version 1
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iwlist_scan("wlan0")
        assert len(result) == 1
        assert result[0]["encryption"] == "wpa2"  # WPA2 takes precedence


def test_run_iwlist_scan_wpa2_wpa3_standard_lines() -> None:
    output = """Cell 01 - Address: 00:11:22:33:44:55
        ESSID:"WPA2Network"
        Frequency:2.412 GHz (Channel 1)
        Encryption key:on
        Quality=45/70  Signal level=-65 dBm
        IE: WPA2 Version 1
Cell 02 - Address: AA:BB:CC:DD:EE:FF
        ESSID:"WPA3Network"
        Frequency:2.437 GHz (Channel 6)
        Encryption key:on
        Quality=30/70  Signal level=-80 dBm
        IE: WPA3 Version 1
Cell 03 - Address: 11:22:33:44:55:66
        ESSID:"WPAVersion3Network"
        Frequency:2.462 GHz (Channel 11)
        Encryption key:on
        Quality=20/70  Signal level=-90 dBm
        IE: WPA Version 3
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iwlist_scan("wlan0")
        assert len(result) == 3
        assert result[0]["encryption"] == "wpa2"
        assert result[1]["encryption"] == "wpa3"
        assert result[2]["encryption"] == "wpa3"


def test_run_iwlist_scan_encryption_precedence() -> None:
    output = """Cell 01 - Address: 00:11:22:33:44:55
        ESSID:"Precedence"
        Frequency:2.412 GHz (Channel 1)
        Encryption key:on
        Quality=45/70  Signal level=-65 dBm
        IE: IEEE 802.11i/WPA2 Version 1
        IE: WPA Version 1
        Encryption key:off
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iwlist_scan("wlan0")
        assert len(result) == 1
        assert result[0]["encryption"] == "wpa2"


def test_run_iwlist_scan_ssid_containing_cell() -> None:
    output = """Cell 01 - Address: 00:11:22:33:44:55
        ESSID:"Cell Tower"
        Frequency:2.412 GHz (Channel 1)
        Encryption key:off
        Quality=45/70  Signal level=-65 dBm
Cell 02 - Address: AA:BB:CC:DD:EE:FF
        ESSID:"Cell 01 - Address: FF:EE:DD:CC:BB:AA"
        Frequency:2.437 GHz (Channel 6)
        Encryption key:on
        Quality=30/70  Signal level=-80 dBm
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iwlist_scan("wlan0")
        assert len(result) == 2
        assert result[0]["ssid"] == "Cell Tower"
        assert result[0]["encryption"] == "open"
        assert result[1]["ssid"] == "Cell 01 - Address: FF:EE:DD:CC:BB:AA"
        assert result[1]["encryption"] == "wep"


def test_run_iwlist_scan_ssid_containing_wpa_marker() -> None:
    output = """Cell 01 - Address: 00:11:22:33:44:55
        ESSID:"WPA2-Free Public"
        Frequency:2.412 GHz (Channel 1)
        Encryption key:off
        Quality=45/70  Signal level=-65 dBm
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iwlist_scan("wlan0")
        assert len(result) == 1
        assert result[0]["ssid"] == "WPA2-Free Public"
        assert result[0]["encryption"] == "open"



def test_run_iwlist_scan_channel_fallback() -> None:
    output = """wlan0     Scan completed :
          Cell 01 - Address: 00:11:22:33:44:55
                    ESSID:"TestNetwork"
                    Protocol:IEEE 802.11bgn
                    Mode:Master
                    Channel 6
                    Encryption key:off
                    Bit Rates:1 Mb/s; 2 Mb/s; 5.5 Mb/s; 11 Mb/s
                    Quality=45/70  Signal level=-65 dBm
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iwlist_scan("wlan0")
        assert len(result) == 1
        assert result[0]["channel"] == 6
        assert result[0]["frequency"] is None


def test_run_iwlist_scan_wpa3() -> None:
    output = """wlan0     Scan completed :
          Cell 01 - Address: 00:11:22:33:44:55
                    ESSID:"WPA3Network"
                    Protocol:IEEE 802.11bgn
                    Mode:Master
                    Frequency:2.412 GHz (Channel 1)
                    Encryption key:on
                    Quality=45/70  Signal level=-65 dBm
        IE: WPA3 Version 1
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iwlist_scan("wlan0")
        assert len(result) == 1
        assert result[0]["encryption"] == "wpa3"


# ---------------------------------------------------------------------------
# iw scan parsing
# ---------------------------------------------------------------------------


def test_run_iw_scan_not_found() -> None:
    with patch("subprocess.run", side_effect=FileNotFoundError):
        result = _run_iw_scan("wlan0")
        assert result == []


def test_run_iw_scan_error() -> None:
    mock_result = MagicMock(returncode=1, stdout="", stderr="error")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iw_scan("wlan0")
        assert result == []


def test_run_iw_scan_valid() -> None:
    output = """BSS 00:11:22:33:44:55(on wlan0)
        TSF: 123456789
        freq: 2412
        beacon interval: 100
        capability: ESS Privacy ShortSlotTime (0x0411)
        signal: -65.00 dBm
        SSID: TestNetwork
        Supported rates: 1.0* 2.0* 5.5* 11.0*
        DS Parameter set: channel 1
        RSN:     * Version: 1
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iw_scan("wlan0")
        assert len(result) == 1
        assert result[0]["bssid"] == "00:11:22:33:44:55"
        assert result[0]["ssid"] == "TestNetwork"
        assert result[0]["channel"] == 1
        assert result[0]["frequency"] == 2.412
        assert result[0]["signal_dbm"] == -65.0
        assert result[0]["encryption"] == "wpa2"  # RSN indicates WPA2


def test_run_iw_scan_wpa() -> None:
    output = """BSS 00:11:22:33:44:55(on wlan0)
        freq: 2412
        signal: -65.00 dBm
        SSID: WPANetwork
        DS Parameter set: channel 1
        WPA:     * Version: 1
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iw_scan("wlan0")
        assert len(result) == 1
        assert result[0]["encryption"] == "wpa"


def test_run_iw_scan_multiple_bss() -> None:
    output = """BSS 00:11:22:33:44:55(on wlan0)
        TSF: 123456789
        freq: 2412
        beacon interval: 100
        capability: ESS Privacy ShortSlotTime (0x0411)
        signal: -65.00 dBm
        SSID: Network1
        Supported rates: 1.0* 2.0* 5.5* 11.0*
        DS Parameter set: channel 1
        RSN:     * Version: 1
BSS AA:BB:CC:DD:EE:FF(on wlan0)
        TSF: 987654321
        freq: 2437
        beacon interval: 100
        capability: ESS Privacy ShortSlotTime (0x0411)
        signal: -80.00 dBm
        SSID: Network2
        Supported rates: 1.0* 2.0* 5.5* 11.0*
        DS Parameter set: channel 6
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iw_scan("wlan0")
        assert len(result) == 2
        assert result[0]["bssid"] == "00:11:22:33:44:55"
        assert result[0]["ssid"] == "Network1"
        assert result[1]["bssid"] == "AA:BB:CC:DD:EE:FF"
        assert result[1]["ssid"] == "Network2"


def test_run_iw_scan_stray_line_before_bss() -> None:
    output = """Some random line before any BSS
BSS 00:11:22:33:44:55(on wlan0)
        freq: 2412
        signal: -65.00 dBm
        SSID: TestNetwork
        DS Parameter set: channel 1
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iw_scan("wlan0")
        assert len(result) == 1
        assert result[0]["bssid"] == "00:11:22:33:44:55"


def test_run_iw_scan_privacy_wep_no_wpa() -> None:
    output = """BSS 00:11:22:33:44:55(on wlan0)
        freq: 2412
        signal: -65.00 dBm
        SSID: TestNetwork
        DS Parameter set: channel 1
        capability: Privacy
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iw_scan("wlan0")
        assert len(result) == 1
        assert result[0]["encryption"] == "wep"


def test_run_iw_scan_capability_without_privacy() -> None:
    """A capability line without Privacy describes an open network."""
    output = """BSS 00:11:22:33:44:55(on wlan0)
        freq: 2412
        signal: -65.00 dBm
        SSID: TestNetwork
        DS Parameter set: channel 1
        capability: ESS ShortSlotTime (0x0411)
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iw_scan("wlan0")
        assert len(result) == 1
        assert result[0]["encryption"] == "open"


def test_run_iw_scan_encryption_precedence() -> None:
    output = """BSS 00:11:22:33:44:55(on wlan0)
        freq: 2412
        signal: -65.00 dBm
        SSID: Precedence
        DS Parameter set: channel 1
        capability: ESS Privacy ShortSlotTime (0x0411)
        RSN:     * Version: 1
        WPA:     * Version: 1
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iw_scan("wlan0")
        assert len(result) == 1
        assert result[0]["encryption"] == "wpa2"


def test_run_iw_scan_ssid_containing_bss() -> None:
    output = """BSS 00:11:22:33:44:55(on wlan0)
        freq: 2412
        signal: -65.00 dBm
        SSID: BSS 00:11:22:33:44:55
        DS Parameter set: channel 1
        capability: ESS ShortSlotTime (0x0411)
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iw_scan("wlan0")
        assert len(result) == 1
        assert result[0]["ssid"] == "BSS 00:11:22:33:44:55"
        assert result[0]["encryption"] == "open"
        assert result[0]["channel"] == 1
        assert result[0]["frequency"] == 2.412
        assert result[0]["signal_dbm"] == -65.0


def test_run_iw_scan_ssid_containing_encryption_marker() -> None:
    output = """BSS 00:11:22:33:44:55(on wlan0)
        freq: 2412
        signal: -65.00 dBm
        SSID: RSN: Free Public
        DS Parameter set: channel 1
        capability: ESS ShortSlotTime (0x0411)
"""
    mock_result = MagicMock(returncode=0, stdout=output, stderr="")
    with patch("subprocess.run", return_value=mock_result):
        result = _run_iw_scan("wlan0")
        assert len(result) == 1
        assert result[0]["ssid"] == "RSN: Free Public"
        assert result[0]["encryption"] == "open"



# ---------------------------------------------------------------------------
# Output that is not valid UTF-8
#
# An SSID is an arbitrary 32-byte string, so the output of the Wi-Fi tools can
# hold a byte that is not valid UTF-8. The tools are really run, so their
# output is really decoded: the module has to replace the byte instead of
# letting a UnicodeDecodeError escape.
# ---------------------------------------------------------------------------


#: The output of the iw tool for one access point whose SSID holds a byte
#: that is not valid UTF-8.
IW_OUTPUT_WITH_INVALID_UTF8 = (
    b"BSS 00:11:22:33:44:55(on wlan0)\n"
    b"        freq: 2412\n"
    b"        signal: -65.00 dBm\n"
    b"        SSID: caf\xff\n"
)

#: The output of the iwlist tool for one access point whose SSID holds a byte
#: that is not valid UTF-8.
IWLIST_OUTPUT_WITH_INVALID_UTF8 = (
    b"Cell 01 - Address: 00:11:22:33:44:55\n"
    b"        ESSID:\"caf\xff\"\n"
)


def _run_tool_with_invalid_utf8(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    name: str,
    payload: bytes,
) -> None:
    """Make the Wi-Fi tool of *name* print *payload*.

    The tool is really run, so its output is really decoded. The encoding is
    forced to UTF-8 so that the check does not depend on the locale of the
    machine that runs it; the way the bytes that are not valid UTF-8 are
    handled is the module's own choice and is not forced here.
    """
    script = tmp_path / f"{name}.py"
    script.write_bytes(
        b"import sys\nsys.stdout.buffer.write(" + repr(payload).encode("ascii") + b")\n"
    )
    real_run = subprocess.run

    def fake_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, (list, tuple)) and cmd and cmd[0] in ("iw", "iwlist"):
            cmd = [sys.executable, str(script)]
            kwargs["encoding"] = "utf-8"
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr("ethscan.wifi.subprocess.run", fake_run)


def test_run_iw_scan_reads_output_that_is_not_utf8(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The iw output that is not valid UTF-8 is read leniently."""
    _run_tool_with_invalid_utf8(
        monkeypatch, tmp_path, "iw", IW_OUTPUT_WITH_INVALID_UTF8
    )

    result = _run_iw_scan("wlan0")

    assert len(result) == 1
    assert result[0]["bssid"] == "00:11:22:33:44:55"
    assert result[0]["ssid"].startswith("caf")


def test_run_iwlist_scan_reads_output_that_is_not_utf8(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The iwlist output that is not valid UTF-8 is read leniently."""
    _run_tool_with_invalid_utf8(
        monkeypatch, tmp_path, "iwlist", IWLIST_OUTPUT_WITH_INVALID_UTF8
    )

    result = _run_iwlist_scan("wlan0")

    assert len(result) == 1
    assert result[0]["bssid"] == "00:11:22:33:44:55"
    assert result[0]["ssid"].startswith("caf")


# ---------------------------------------------------------------------------
# _scan_interface - tries iw first, then iwlist
# ---------------------------------------------------------------------------


def test_scan_interface_iw_success() -> None:
    with patch("ethscan.wifi._run_iw_scan", return_value=[{"bssid": "AA:BB:CC:DD:EE:FF", "ssid": "IWNetwork"}]) as mock_iw, patch("ethscan.wifi._run_iwlist_scan") as mock_iwlist:
            result = _scan_interface("wlan0")
            assert len(result) == 1
            assert result[0]["ssid"] == "IWNetwork"
            mock_iw.assert_called_once()
            mock_iwlist.assert_not_called()


def test_scan_interface_iw_fails_iwlist_success() -> None:
    with patch("ethscan.wifi._run_iw_scan", return_value=[]), patch("ethscan.wifi._run_iwlist_scan", return_value=[{"bssid": "00:11:22:33:44:55", "ssid": "IWListNetwork"}]) as mock_iwlist:
            result = _scan_interface("wlan0")
            assert len(result) == 1
            assert result[0]["ssid"] == "IWListNetwork"
            mock_iwlist.assert_called_once()


def test_scan_interface_both_fail() -> None:
    with patch("ethscan.wifi._run_iw_scan", return_value=[]), patch("ethscan.wifi._run_iwlist_scan", return_value=[]):
            result = _scan_interface("wlan0")
            assert result == []


# ---------------------------------------------------------------------------
# run_wifi
# ---------------------------------------------------------------------------


def test_run_wifi_non_linux() -> None:
    with patch("platform.system", return_value="Windows"):
        result = run_wifi()
        assert result["platform"] == "Windows"
        assert result["platform_supported"] is False
        assert "not supported" in result["notes"][0].lower()


def test_run_wifi_linux_no_interfaces() -> None:
    with patch("ethscan.wifi._parse_proc_net_wireless", return_value=[]), patch("platform.system", return_value="Linux"):
            result = run_wifi()
            assert result["platform_supported"] is True
            assert result["interfaces"] == []
            assert result["access_points"] == []
            assert "no wireless interfaces" in result["notes"][0].lower()


def test_run_wifi_linux_with_interfaces_no_scan_results() -> None:
    ifaces = [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}]
    with patch("ethscan.wifi._parse_proc_net_wireless", return_value=ifaces), patch("ethscan.wifi._scan_interface", return_value=[]), patch("platform.system", return_value="Linux"):
                result = run_wifi()
                assert len(result["interfaces"]) == 1
                assert result["access_points"] == []
                assert "no scan results" in result["notes"][0].lower()


def test_run_wifi_reports_a_scan_tool_that_fails() -> None:
    """A scan tool that fails in any way is reported, not raised."""
    ifaces = [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}]
    with patch("ethscan.wifi._parse_proc_net_wireless", return_value=ifaces), patch("ethscan.wifi._scan_interface", side_effect=RuntimeError("hostile transport")), patch("platform.system", return_value="Linux"):
                result = run_wifi()
                assert result["access_points"] == []
                assert "hostile transport" in result["notes"][0]


def test_run_wifi_linux_with_scan_results() -> None:
    ifaces = [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}]
    aps = [
        {"bssid": "00:11:22:33:44:55", "ssid": "Network1", "channel": 1, "frequency": 2.412, "encryption": "wpa2", "signal_dbm": -65, "quality": "45/70"},
        {"bssid": "AA:BB:CC:DD:EE:FF", "ssid": "Network2", "channel": 6, "frequency": 2.437, "encryption": "open", "signal_dbm": -80, "quality": "30/70"},
    ]
    with patch("ethscan.wifi._parse_proc_net_wireless", return_value=ifaces), patch("ethscan.wifi._scan_interface", return_value=aps), patch("platform.system", return_value="Linux"):
                result = run_wifi()
                assert len(result["interfaces"]) == 1
                assert len(result["access_points"]) == 2
                for ap in result["access_points"]:
                    assert ap["interface"] == "wlan0"


def test_run_wifi_drops_ap_without_bssid() -> None:
    """An access point without a BSSID is skipped during deduplication
    (ethscan/wifi.py:328)."""
    ifaces = [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}]
    aps = [
        {"ssid": "NoBssid", "channel": 1, "signal_dbm": -50},
        {"bssid": "00:11:22:33:44:55", "ssid": "Network1", "signal_dbm": -65},
    ]
    with patch("ethscan.wifi._parse_proc_net_wireless", return_value=ifaces), patch("ethscan.wifi._scan_interface", return_value=aps), patch("platform.system", return_value="Linux"):
                result = run_wifi()
                assert len(result["access_points"]) == 1
                assert result["access_points"][0]["bssid"] == "00:11:22:33:44:55"


def test_run_wifi_specific_interface() -> None:
    ifaces = [
        {"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0},
        {"interface": "wlan1", "status": 0, "link_quality": 30.0, "signal_level": -60.0, "noise_level": -200.0},
    ]
    aps = [{"bssid": "00:11:22:33:44:55", "ssid": "Network1", "channel": 1, "frequency": 2.412, "encryption": "wpa2", "signal_dbm": -65, "quality": "45/70"}]
    with patch("ethscan.wifi._parse_proc_net_wireless", return_value=ifaces), patch("ethscan.wifi._scan_interface", return_value=aps) as mock_scan, patch("platform.system", return_value="Linux"):
                result = run_wifi(interface="wlan0")
                assert len(result["interfaces"]) == 2
                mock_scan.assert_called_once_with("wlan0")


def test_run_wifi_specific_interface_not_found() -> None:
    ifaces = [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}]
    with patch("ethscan.wifi._parse_proc_net_wireless", return_value=ifaces), patch("platform.system", return_value="Linux"):
            result = run_wifi(interface="wlan99")
            assert "not found" in result["notes"][0].lower()


def test_run_wifi_deduplication_by_bssid() -> None:
    ifaces = [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}]
    aps = [
        {"bssid": "00:11:22:33:44:55", "ssid": "Network1", "channel": 1, "frequency": 2.412, "encryption": "wpa2", "signal_dbm": -65, "quality": "45/70"},
        {"bssid": "00:11:22:33:44:55", "ssid": "Network1", "channel": 1, "frequency": 2.412, "encryption": "wpa2", "signal_dbm": -50, "quality": "60/70"},  # Stronger
    ]
    with patch("ethscan.wifi._parse_proc_net_wireless", return_value=ifaces), patch("ethscan.wifi._scan_interface", return_value=aps), patch("platform.system", return_value="Linux"):
                result = run_wifi()
                assert len(result["access_points"]) == 1
                assert result["access_points"][0]["signal_dbm"] == -50  # Keeps stronger


# ---------------------------------------------------------------------------
# Formatters
# ---------------------------------------------------------------------------


def test_format_wifi_report_json() -> None:
    results = {
        "platform": "Linux",
        "platform_supported": True,
        "interfaces": [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}],
        "access_points": [{"interface": "wlan0", "bssid": "00:11:22:33:44:55", "ssid": "Test", "channel": 1, "frequency": 2.412, "encryption": "wpa2", "signal_dbm": -65, "quality": "45/70"}],
        "notes": [],
    }
    output = format_wifi_report_json(results)
    parsed = json.loads(output)
    assert parsed["platform"] == "Linux"
    assert len(parsed["access_points"]) == 1


def test_format_wifi_report_markdown_full() -> None:
    results = {
        "platform": "Linux",
        "platform_supported": True,
        "interfaces": [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}],
        "access_points": [{"interface": "wlan0", "bssid": "00:11:22:33:44:55", "ssid": "Test", "channel": 1, "frequency": 2.412, "encryption": "wpa2", "signal_dbm": -65, "quality": "45/70"}],
        "notes": ["Test note"],
    }
    output = format_wifi_report_markdown(results)
    assert "# Wi-Fi Reconnaissance Report" in output
    assert "## Platform" in output
    assert "Linux" in output
    assert "## Wireless Interfaces" in output
    assert "wlan0" in output
    assert "## Access Points" in output
    assert "00:11:22:33:44:55" in output
    assert "Test" in output
    assert "wpa2" in output
    assert "## Notes" in output
    assert "Test note" in output


def test_format_wifi_report_markdown_no_aps() -> None:
    results = {
        "platform": "Linux",
        "platform_supported": True,
        "interfaces": [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}],
        "access_points": [],
        "notes": ["No APs found"],
    }
    output = format_wifi_report_markdown(results)
    assert "*No access points discovered.*" in output


def test_format_wifi_report_markdown_no_interfaces() -> None:
    results = {
        "platform": "Linux",
        "platform_supported": True,
        "interfaces": [],
        "access_points": [],
        "notes": [],
    }
    output = format_wifi_report_markdown(results)
    assert "*No wireless interfaces found.*" in output


def test_format_wifi_report_markdown_hidden_ssid() -> None:
    results = {
        "platform": "Linux",
        "platform_supported": True,
        "interfaces": [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}],
        "access_points": [{"interface": "wlan0", "bssid": "00:11:22:33:44:55", "ssid": "", "channel": 1, "frequency": 2.412, "encryption": "wpa2", "signal_dbm": -65, "quality": "45/70"}],
        "notes": [],
    }
    output = format_wifi_report_markdown(results)
    assert "<hidden>" in output


def test_format_wifi_report_markdown_missing_optional_fields() -> None:
    results = {
        "platform": "Linux",
        "platform_supported": True,
        "interfaces": [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}],
        "access_points": [{"interface": "wlan0", "bssid": "00:11:22:33:44:55", "ssid": "Test", "channel": None, "frequency": None, "encryption": "wpa2", "signal_dbm": None, "quality": None}],
        "notes": [],
    }
    output = format_wifi_report_markdown(results)
    assert "N/A" in output


def test_format_wifi_report_markdown_non_dict_interface() -> None:
    """A non-dict interface entry is skipped (ethscan/wifi.py:368)."""
    results = {
        "platform": "Linux",
        "platform_supported": True,
        "interfaces": ["not-a-dict"],
        "access_points": [],
        "notes": [],
    }
    output = format_wifi_report_markdown(results)
    assert "## Wireless Interfaces" in output
    assert "not-a-dict" not in output


def test_format_wifi_report_markdown_non_dict_access_point() -> None:
    """A non-dict access point entry is skipped (ethscan/wifi.py:384)."""
    results = {
        "platform": "Linux",
        "platform_supported": True,
        "interfaces": [{"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}],
        "access_points": ["not-a-dict"],
        "notes": [],
    }
    output = format_wifi_report_markdown(results)
    assert "## Access Points" in output
    assert "not-a-dict" not in output


# ---------------------------------------------------------------------------
# CSV formatter
# ---------------------------------------------------------------------------


def test_format_wifi_report_csv_basic() -> None:
    data = {
        "platform": "linux",
        "platform_supported": True,
        "interfaces": [
            {"interface": "wlan0", "status": "UP", "link_quality": 70, "signal_level": -40, "noise_level": -90},
        ],
        "access_points": [
            {
                "interface": "wlan0",
                "bssid": "00:11:22:33:44:55",
                "ssid": "MyNetwork",
                "channel": 6,
                "frequency": 2.437,
                "encryption": "WPA2",
                "signal_dbm": -40,
                "quality": 70,
            },
        ],
    }
    output = format_wifi_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "platform,linux" in lines
    assert "platform_supported,true" in lines
    assert "interface,status,link_quality,signal_level,noise_level" in lines
    assert "wlan0,UP,70,-40,-90" in lines
    assert "interface,bssid,ssid,channel,frequency_ghz,encryption,signal_dbm,quality" in lines
    assert "wlan0,00:11:22:33:44:55,MyNetwork,6,2.437,WPA2,-40,70" in lines


def test_format_wifi_report_csv_empty() -> None:
    data = {"platform": "linux", "platform_supported": False}
    output = format_wifi_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "platform,linux" in lines
    assert "platform_supported,false" in lines


def test_format_wifi_report_csv_missing_fields() -> None:
    data: dict[str, Any] = {}
    output = format_wifi_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"


def test_format_wifi_report_csv_hidden_ssid() -> None:
    data = {
        "platform": "linux",
        "access_points": [
            {
                "interface": "wlan0",
                "bssid": "00:11:22:33:44:55",
                "ssid": None,
                "channel": 1,
                "frequency": 2.412,
                "encryption": "open",
                "signal_dbm": -50,
                "quality": 50,
            },
        ],
    }
    output = format_wifi_report_csv(data)
    assert "<hidden>" in output


def test_format_wifi_report_csv_escaping() -> None:
    data = {
        "platform": "linux",
        "access_points": [
            {
                "interface": "wlan0",
                "bssid": "00:11:22:33:44:55",
                "ssid": "Net,work",
                "channel": 6,
                "frequency": 2.437,
                "encryption": "WPA2",
                "signal_dbm": -40,
                "quality": 70,
            },
        ],
    }
    output = format_wifi_report_csv(data)
    assert '"Net,work"' in output


def test_format_wifi_report_csv_with_notes() -> None:
    data = {
        "platform": "linux",
        "platform_supported": True,
        "interfaces": [],
        "access_points": [],
        "notes": ["Note one", "Note two"],
    }
    output = format_wifi_report_csv(data)
    lines = output.splitlines()
    assert "note" in lines
    assert "Note one" in output
    assert "Note two" in output