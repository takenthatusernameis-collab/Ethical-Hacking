"""Independent oracle for ethscan.osdetect pure helpers.

Re-implements _match_os_from_banner, _match_os_from_ttl, and
_match_os_from_behavior from scratch using a separately defined signature
table, then compares against the implementation over a hostile matrix.
"""
import random
import re
import sys
from typing import Mapping

from ethscan.osdetect import (
    OS_SIGNATURES as IMPL_SIGS,
    _match_os_from_banner,
    _match_os_from_ttl,
    _match_os_from_behavior,
)

# Independent signature table (re-derived from spec, not imported).
ORACLE_SIGS = [
    ("Linux", [re.compile(r"Linux", re.IGNORECASE), re.compile(r"Ubuntu|Debian|CentOS|Fedora|Red Hat|SUSE", re.IGNORECASE)], (64, 64)),
    ("Windows", [re.compile(r"Microsoft|Windows", re.IGNORECASE), re.compile(r"WinSock|MSNP", re.IGNORECASE)], (128, 128)),
    ("macOS", [re.compile(r"Darwin|Mac OS|macOS", re.IGNORECASE)], (64, 64)),
    ("BSD", [re.compile(r"FreeBSD|OpenBSD|NetBSD", re.IGNORECASE)], (255, 255)),
    ("Solaris", [re.compile(r"SunOS|Solaris", re.IGNORECASE)], (255, 255)),
]


def o_banner(banner: str) -> list[str]:
    out = []
    for name, pats, _ in ORACLE_SIGS:
        for p in pats:
            if p.search(banner):
                out.append(name)
                break
    return out


def o_ttl(ttl: int) -> list[str]:
    out = []
    for name, _, (lo, hi) in ORACLE_SIGS:
        if lo <= ttl <= hi:
            out.append(name)
    return out


def o_behavior(behavior: Mapping[str, object]) -> list[str]:
    out = []
    response = str(behavior.get("response") or "")
    probe = str(behavior.get("probe_type", ""))
    if response == "RST" and "FIN" in probe:
        out.append("Windows")
    if response == "NO-RESPONSE" and "FIN" in probe:
        out.append("Linux")
    return out


def main() -> int:
    rng = random.Random(42)
    mism = 0
    cases = 0

    # banner matrix
    banners = ["", "Linux kernel 5.4", "Ubuntu Server", "Microsoft IIS", "WinSock 2.2",
               "Darwin 20.1", "FreeBSD 13", "SunOS 5.11", "random noise", "MSNP foo"]
    for b in banners:
        a = _match_os_from_banner(b)
        c = o_banner(b)
        cases += 1
        if a != c:
            mism += 1
            print("BANNER MISMATCH", repr(b), a, c)
    # random banners
    for _ in range(2000):
        b = "".join(chr(rng.choice(range(32, 127))) for _ in range(rng.randint(0, 60)))
        a = _match_os_from_banner(b)
        c = o_banner(b)
        cases += 1
        if a != c:
            mism += 1
            if mism < 10:
                print("BANNER MISMATCH", repr(b), a, c)

    # ttl matrix
    for ttl in list(range(-5, 260)) + [1000, -1000]:
        a = _match_os_from_ttl(ttl)
        c = o_ttl(ttl)
        cases += 1
        if a != c:
            mism += 1
            if mism < 10:
                print("TTL MISMATCH", ttl, a, c)

    # behavior matrix
    responses = ["RST", "NO-RESPONSE", "", "ACK", None]
    probes = ["FIN", "SYN", "", "FIN-ACK", None]
    for r in responses:
        for p in probes:
            beh = {"response": r, "probe_type": p}
            a = _match_os_from_behavior(beh)
            c = o_behavior(beh)
            cases += 1
            if a != c:
                mism += 1
                if mism < 10:
                    print("BEH MISMATCH", beh, a, c)
    # random behavior dicts
    for _ in range(2000):
        beh = {
            "response": rng.choice(["RST", "NO-RESPONSE", "ACK", ""]),
            "probe_type": rng.choice(["FIN", "SYN", "", "FIN-ACK"]),
            "extra": rng.randint(0, 5),  # type: ignore[dict-item]
        }
        a = _match_os_from_behavior(beh)
        c = o_behavior(beh)
        cases += 1
        if a != c:
            mism += 1
            if mism < 10:
                print("BEH MISMATCH", beh, a, c)

    # also verify impl signature table matches our independent one (sanity)
    impl_names = [e["name"] for e in IMPL_SIGS]
    oracle_names = [n for n, _, _ in ORACLE_SIGS]
    if impl_names != oracle_names:
        print("SIGNATURE NAME SET DIFFERS:", impl_names, oracle_names)
        mism += 1

    print(f"cases={cases} mismatches={mism}")
    if mism == 0:
        print("ALL VERIFICATIONS PASSED")
        return 0
    else:
        raise SystemExit(1)


if __name__ == "__main__":
    sys.exit(main())
