"""Property tests for ethscan.ssl._parse_cert (pure, no network).

Encodes the stable invariants of certificate parsing: a fixed output key
set, always-a-list sorted-and-deduplicated SANs, dict subject/issuer maps,
and the subject/issuer fallback chain (commonName -> RDN string -> None).
"""


from ethscan.ssl import _parse_cert

_EXPECTED_KEYS = {
    "subject",
    "subject_dict",
    "issuer",
    "issuer_dict",
    "sans",
    "not_before",
    "not_after",
    "signature_algorithm",
    "key_size",
}


def test_parse_cert_output_key_set_is_stable() -> None:
    for cert in ({}, None, "not a certificate", {"subject": ()}):
        parsed = _parse_cert(cert)
        assert set(parsed) == _EXPECTED_KEYS, cert


def test_parse_cert_sans_are_always_a_sorted_deduplicated_list() -> None:
    cases = [
        (
            {"subjectAltName": (("DNS", "b.example.com"), ("DNS", "a.example.com"), ("DNS", "a.example.com"))},
            ["a.example.com", "b.example.com"],
        ),
        ({"subjectAltName": ()}, []),
        ({"subjectAltName": (("DNS", "x"), ("IP", "1.2.3.4"))}, ["x"]),
        ({}, []),
    ]
    for cert, expected in cases:
        parsed = _parse_cert(cert)
        assert isinstance(parsed["sans"], list)
        assert parsed["sans"] == expected
        assert parsed["sans"] == sorted(set(parsed["sans"]))


def test_parse_cert_subject_and_issuer_are_dicts() -> None:
    for cert in (
        {},
        {"subject": ((("commonName", "example.com"),),)},
        {"issuer": ((("organization", "Example"), ("commonName", "example.com")),)},
    ):
        parsed = _parse_cert(cert)
        assert isinstance(parsed["subject_dict"], dict)
        assert isinstance(parsed["issuer_dict"], dict)


def test_parse_cert_subject_falls_back_to_rdn_then_none() -> None:
    # commonName wins.
    assert (
        _parse_cert({"subject": ((("commonName", "cn"), ("organization", "org")),)})["subject"]
        == "cn"
    )
    # No commonName: rendered RDN string.
    assert (
        _parse_cert({"subject": ((("organization", "org"),),)})["subject"] == "organization=org"
    )
    # No usable subject at all: None.
    assert _parse_cert({"subject": ()})["subject"] is None
    assert _parse_cert({})["subject"] is None


def test_parse_cert_issuer_falls_back_to_rdn_then_none() -> None:
    assert (
        _parse_cert({"issuer": ((("commonName", "cn"), ("organization", "org")),)})["issuer"]
        == "cn"
    )
    assert (
        _parse_cert({"issuer": ((("organization", "org"),),)})["issuer"] == "organization=org"
    )
    assert _parse_cert({"issuer": ()})["issuer"] is None
    assert _parse_cert({})["issuer"] is None


def test_parse_cert_signature_algorithm_normalizes_tuples() -> None:
    assert (
        _parse_cert({"signatureAlgorithm": ("sha256WithRSAEncryption",)})["signature_algorithm"]
        == "sha256WithRSAEncryption"
    )
    assert _parse_cert({"signatureAlgorithm": "sha256WithRSAEncryption"})["signature_algorithm"] == "sha256WithRSAEncryption"
    assert _parse_cert({"signatureAlgorithm": ()})["signature_algorithm"] == ()
    assert _parse_cert({})["signature_algorithm"] is None
