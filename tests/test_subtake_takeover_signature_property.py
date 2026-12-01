"""Property tests locking the pure ``subtake.check_takeover_signature`` helper.

``ethscan.subtake.check_takeover_signature`` decides whether a CNAME target
points at a service that is commonly vulnerable to subdomain takeover. Its
documented contract (``ethscan/subtake.py``) is small but has sharp edges:

* the match is a *case-insensitive substring* test (``pattern in cname.lower()``),
  not a suffix/hostname match -- so ``notgithub.io.evil.example`` matches the
  ``github.io`` pattern;
* the signature table is scanned *in order* and the *first* matching signature
  wins (``first-match-wins``), so a name carrying patterns from two services
  resolves to whichever service appears earliest in ``TAKEOVER_SIGNATURES``;
* on a match the returned dict echoes the *original* ``cname`` verbatim (case
  preserved) plus the signature's ``service`` / ``fingerprint`` / ``description``;
* a name matching no pattern returns ``None``.

The helper is only exercised through a handful of fixed examples in
``test_subtake.py`` (one per service, plus a single case-insensitivity check):
``subtake`` has no ``*_property.py`` and no ``oracle_verify_*`` counterpart, so a
regression in the substring semantics, the first-match-wins ordering, or the
verbatim-cname echo would slip past the existing suite.

These tests use an *independent* from-scratch oracle that re-derives the answer
directly from the documented contract and never calls
``check_takeover_signature``. Thousands of generated inputs are asserted to
agree exactly, and targeted cases pin the boundaries, the ordering, the
case-insensitivity, and the substring (non-suffix) behaviour.
"""

from __future__ import annotations

import random

import pytest

from ethscan.subtake import TAKEOVER_SIGNATURES, check_takeover_signature

_PROPERTY_SEED = 20261201


def _oracle(cname: str) -> dict[str, object] | None:
    """Re-derive ``check_takeover_signature`` from the spec (never calls it).

    Independent statement of the algorithm: lowercase the input, scan the
    signature table in order, and return the first signature whose any pattern
    is a substring of the lowercased name. The echoed ``cname`` is the original
    (untouched) argument.
    """
    cname_lower = cname.lower()
    for sig in TAKEOVER_SIGNATURES:
        for pattern in sig["cname_patterns"]:
            if pattern in cname_lower:
                return {
                    "service": sig["service"],
                    "cname": cname,
                    "fingerprint": sig["fingerprint"],
                    "description": sig["description"],
                }
    return None


# Curated spec vectors: (input, expected service or None) straight from the
# documented table. One representative pattern per service, plus the tricky
# substring / ordering / case edges.
_SPEC_VECTORS: list[tuple[str, str | None]] = [
    ("mybucket.s3.amazonaws.com", "AWS S3"),
    # The S3 website pattern is ``.s3-website.`` -- dots on *both* sides.
    ("site.s3-website.us-east-1.amazonaws.com", "AWS S3"),
    ("username.github.io", "GitHub Pages"),
    ("username.github.com", "GitHub Pages"),
    ("myapp.herokuapp.com", "Heroku"),
    ("myapp.herokudns.com", "Heroku"),
    ("myapp.azurewebsites.net", "Azure"),
    ("myapp.cloudapp.net", "Azure"),
    ("myapp.trafficmanager.net", "Azure"),
    ("myshop.myshopify.com", "Shopify"),
    ("site.pantheonsite.io", "Pantheon"),
    ("site.pantheon.io", "Pantheon"),
    ("repo.bitbucket.io", "Bitbucket"),
    ("blog.tumblr.com", "Tumblr"),
    ("blog.wordpress.com", "WordPress.com"),
    ("shop.squarespace.com", "Squarespace"),
    ("shop.wix.com", "Wix"),
    ("shop.wixsite.com", "Wix"),
    ("site.weebly.com", "Weebly"),
    ("site.surge.sh", "Surge.sh"),
    ("app.netlify.app", "Netlify"),
    ("app.netlify.com", "Netlify"),
    ("app.vercel.app", "Vercel"),
    ("app.now.sh", "Vercel"),
    ("app.firebaseapp.com", "Firebase"),
    ("app.web.app", "Firebase"),
    ("dist.cloudfront.net", "CloudFront"),
    ("app.fastly.net", "Fastly"),
    ("app.fastlylb.net", "Fastly"),
    ("app.pagelyhosting.com", "Pagely"),
    ("app.desk.com", "Desk.com"),
    ("docs.helpscoutdocs.com", "Help Scout"),
    ("app.statuspage.io", "Statuspage.io"),
    ("app.uservoice.com", "UserVoice"),
    # ``desk.com`` (Desk.com) precedes ``zendesk.com`` (Zendesk) in the table and
    # is a substring of it, so a Zendesk name resolves to Desk.com -- a direct
    # consequence of the substring + first-match-wins contract.
    ("app.zendesk.com", "Desk.com"),
    ("app.intercom.io", "Intercom"),
    ("app.intercom.com", "Intercom"),
    ("app.ghost.io", "Ghost"),
    ("app.readme.io", "ReadMe.io"),
    # ``desk.com`` also shadows ``freshdesk.com`` for the same reason.
    ("app.freshdesk.com", "Desk.com"),
    ("app.unbouncepages.com", "Unbounce"),
    ("shop.bigcartel.com", "BigCartel"),
    ("app.launchrock.com", "LaunchRock"),
    ("app.uptimerobot.com", "UptimeRobot"),
    ("book.simplebooklet.com", "Simplebooklet"),
    ("site.tilda.ws", "Tilda"),
    ("site.cargo.site", "Cargo"),
    ("site.cargocollective.com", "Cargo"),
    ("site.carrd.co", "Carrd"),
    # Case-insensitivity: the pattern is lowercased before the substring test.
    ("MYBUCKET.S3.AMAZONAWS.COM", "AWS S3"),
    ("UserName.GitHub.IO", "GitHub Pages"),
    # Substring (not suffix) semantics: the pattern need not be at the end.
    ("github.io.evil.example.com", "GitHub Pages"),
    ("x.s3.amazonaws.com.attacker.net", "AWS S3"),
    # First-match-wins ordering: AWS S3 precedes GitHub Pages in the table, so a
    # name carrying both patterns resolves to AWS S3.
    ("x.s3.amazonaws.com.github.io", "AWS S3"),
    # No pattern present.
    ("unknown.example.com", None),
    ("", None),
    ("example.com", None),
    ("s3", None),
    ("amazonaws", None),
]


def test_spec_vectors() -> None:
    """Every curated vector matches the independent oracle and the contract."""
    for name, expected_service in _SPEC_VECTORS:
        result = check_takeover_signature(name)
        oracle = _oracle(name)
        assert result == oracle, name
        if expected_service is None:
            assert result is None, name
        else:
            assert result is not None, name
            assert result["service"] == expected_service, name


def test_result_keys_on_match() -> None:
    """A match returns exactly the documented keys, echoing the input verbatim."""
    name = "MyBucket.S3.AmazonAWS.com"
    result = check_takeover_signature(name)
    assert result is not None
    assert set(result.keys()) == {"service", "cname", "fingerprint", "description"}
    # The original cname is echoed unchanged (case preserved).
    assert result["cname"] == name


def test_first_match_wins_ordering() -> None:
    """The earliest matching signature in table order is the one returned."""
    # Build a name that matches two services; the earlier table entry must win.
    first = TAKEOVER_SIGNATURES[0]
    second = TAKEOVER_SIGNATURES[1]
    p0 = first["cname_patterns"][0]
    p1 = second["cname_patterns"][0]
    combined = f"{p0}{p1}"
    result = check_takeover_signature(combined)
    assert result is not None
    assert result["service"] == first["service"]

    # Swapping the concatenation order does not change which service wins.
    combined2 = f"{p1}{p0}"
    result2 = check_takeover_signature(combined2)
    assert result2 is not None
    assert result2["service"] == first["service"]


@pytest.mark.parametrize(
    "name",
    ["", "example.com", "s3", "amazonaws", "github", "io", "co", "app", "web"],
)
def test_no_match_returns_none(name: str) -> None:
    """Names with no signature pattern yield ``None`` (never a false positive)."""
    assert check_takeover_signature(name) is None
    assert _oracle(name) is None


def test_seeded_fuzz_matches_oracle() -> None:
    """A large seeded fuzz of generated names agrees exactly with the oracle."""
    rng = random.Random(_PROPERTY_SEED)
    # Fragments drawn from real patterns plus adversarial noise, so the fuzz
    # exercises both the match and no-match branches and the ordering logic.
    fragments: list[str] = []
    for sig in TAKEOVER_SIGNATURES:
        fragments.extend(sig["cname_patterns"])
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789.-_ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    for _ in range(4000):
        parts: list[str] = []
        for _ in range(rng.randint(1, 5)):
            if rng.random() < 0.55:
                parts.append(rng.choice(fragments))
            else:
                parts.append(
                    "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 8)))
                )
        sep = rng.choice(["", ".", "-", "_"])
        name = sep.join(parts)
        assert check_takeover_signature(name) == _oracle(name), name


def test_case_folding_fuzz() -> None:
    """Random case permutations of a matching name still match the same service."""
    rng = random.Random(_PROPERTY_SEED + 1)
    for sig in TAKEOVER_SIGNATURES:
        pattern = sig["cname_patterns"][0]
        base = f"prefix{pattern}suffix"
        for _ in range(20):
            permuted = "".join(
                c.upper() if rng.random() < 0.5 else c.lower() for c in base
            )
            result = check_takeover_signature(permuted)
            # Must match, and agree with the oracle (which may resolve to an
            # earlier, overlapping signature rather than the originating one).
            assert result is not None, permuted
            assert result == _oracle(permuted), permuted


def test_never_raises_hostile_fuzz() -> None:
    """A hostile fuzz of arbitrary strings never raises and matches the oracle."""
    rng = random.Random(_PROPERTY_SEED + 2)
    alphabet = "abcXYZ019.-_@:/ \t\n\u00e9\u4e2d\U0001f600"
    for _ in range(3000):
        name = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
        # Must not raise for any str input.
        assert check_takeover_signature(name) == _oracle(name), repr(name)