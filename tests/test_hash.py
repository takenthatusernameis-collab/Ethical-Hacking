"""Tests for the ethscan password hash module."""

import hashlib
import json
import pytest

from pathlib import Path
from typing import Any, cast

from ethscan.hash import (
    MD4_AVAILABLE,
    _compute_blake2b,
    _compute_blake2s,
    _compute_hash,
    _compute_md4,
    _compute_md5,
    _compute_ntlm,
    _compute_password_hash,
    _compute_pbkdf2_hash,
    _compute_peppered_hash,
    _compute_sha1,
    _compute_sha224,
    _compute_sha256,
    _compute_sha384,
    _compute_sha3_224,
    _compute_sha3_256,
    _compute_sha3_384,
    _compute_sha3_512,
    _compute_sha512,
    _candidate_algorithms,
    _hashlib_name,
    _infer_algorithm,
    _normalize_algorithm,
    _normalize_passwords,
    _supported_algorithms,
    format_check_report_csv,
    format_check_report_json,
    format_check_report_markdown,
    format_hash_report_csv,
    format_hash_report_json,
    format_hash_report_markdown,
    load_passwords_from_file,
    run_check,
    run_hash,
)

# ---------------------------------------------------------------------------
# Algorithm normalization
# ---------------------------------------------------------------------------


def test_normalize_algorithm_md5() -> None:
    assert _normalize_algorithm("md5") == "md5"


def test_normalize_algorithm_case_insensitive() -> None:
    assert _normalize_algorithm("MD5") == "md5"
    assert _normalize_algorithm("SHA-256") == "sha256"
    assert _normalize_algorithm("Sha1") == "sha1"


def test_normalize_algorithm_aliases() -> None:
    assert _normalize_algorithm("sha-1") == "sha1"
    assert _normalize_algorithm("sha-256") == "sha256"
    assert _normalize_algorithm("sha-512") == "sha512"


def test_normalize_algorithm_ntlm() -> None:
    assert _normalize_algorithm("ntlm") == "ntlm"


def test_normalize_algorithm_strips_whitespace() -> None:
    assert _normalize_algorithm("  md5  ") == "md5"


def test_normalize_algorithm_unsupported_raises() -> None:
    try:
        _normalize_algorithm("ripemd160")
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass


# ---------------------------------------------------------------------------
# Hashlib name / supported algorithms
# ---------------------------------------------------------------------------


def test_hashlib_name_known() -> None:
    assert _hashlib_name("md5") == "md5"
    assert _hashlib_name("sha256") == "sha256"


def test_hashlib_name_ntlm_returns_none() -> None:
    assert _hashlib_name("ntlm") is None


def test_supported_algorithms_includes_basics() -> None:
    algos = _supported_algorithms()
    for name in ("md5", "sha1", "sha256", "sha512", "ntlm"):
        assert name in algos


# ---------------------------------------------------------------------------
# Password normalization
# ---------------------------------------------------------------------------


def test_normalize_passwords_strips_whitespace() -> None:
    assert _normalize_passwords(["  password  ", ""]) == ["password"]


def test_normalize_passwords_drops_empty() -> None:
    assert _normalize_passwords(["", "x", ""]) == ["x"]


def test_normalize_passwords_non_list_returns_empty() -> None:
    # Non-list/tuple input should return empty list (line 382 branch)
    assert _normalize_passwords(cast(Any, "not a list")) == []
    assert _normalize_passwords(cast(Any, {"a": 1})) == []
    assert _normalize_passwords(cast(Any, None)) == []
    assert _normalize_passwords(cast(Any, 123)) == []


# ---------------------------------------------------------------------------
# Password file loading
# ---------------------------------------------------------------------------


def test_load_passwords_from_file_basic(tmp_path: Path) -> None:
    path = tmp_path / "passwords.txt"
    path.write_text("password\n123456\n", encoding="utf-8")
    assert load_passwords_from_file(str(path)) == ["password", "123456"]


def test_load_passwords_from_file_strips_and_skips_empty(tmp_path: Path) -> None:
    path = tmp_path / "passwords.txt"
    path.write_text("  password  \n\n   \nsecret\n", encoding="utf-8")
    assert load_passwords_from_file(str(path)) == ["password", "secret"]


def test_load_passwords_from_file_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "empty.txt"
    path.write_text("", encoding="utf-8")
    assert load_passwords_from_file(str(path)) == []


def test_load_passwords_from_file_missing_raises(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist.txt"
    with pytest.raises(FileNotFoundError):
        load_passwords_from_file(str(missing))


def test_load_passwords_from_file_preserves_special_characters(tmp_path: Path) -> None:
    path = tmp_path / "passwords.txt"
    path.write_text("p@ss|word\n#notacomment\n", encoding="utf-8")
    assert load_passwords_from_file(str(path)) == ["p@ss|word", "#notacomment"]


# ---------------------------------------------------------------------------
# Individual hash computations
# ---------------------------------------------------------------------------


def test_compute_md5_known_value() -> None:
    assert _compute_md5("password") == "5f4dcc3b5aa765d61d8327deb882cf99"


def test_compute_md5_empty() -> None:
    assert _compute_md5("") == "d41d8cd98f00b204e9800998ecf8427e"


def test_compute_sha1_known_value() -> None:
    assert _compute_sha1("password") == "5baa61e4c9b93f3f0682250b6cf8331b7ee68fd8"


def test_compute_sha256_known_value() -> None:
    assert (
        _compute_sha256("password")
        == "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8"
    )


def test_compute_sha512_known_value() -> None:
    assert _compute_sha512("password") == (
        "b109f3bbbc244eb82441917ed06d618b9008dd09b3befd1b5e07394c706a8bb98"
        "0b1d7785e5976ec049b46df5f1326af5a2ea6d103fd07c95385ffab0cacbc86"
    )


def test_compute_hash_dispatch_md5() -> None:
    assert _compute_hash("password", "md5") == _compute_md5("password")


def test_compute_hash_dispatch_sha256() -> None:
    assert _compute_hash("password", "sha256") == _compute_sha256("password")


def test_compute_ntlm_uses_md4_of_utf16le() -> None:
    # NTLM("password") is the well-known MD4 of the UTF-16LE encoding.
    assert _compute_ntlm("password") == "8846f7eaee8fb117ad06bdd830b7586c"
    try:
        native = hashlib.new("md4", "password".encode("utf-16-le")).hexdigest()
    except (ValueError, TypeError):
        return
    assert _compute_ntlm("password") == native


def test_compute_md4_known_vectors() -> None:
    # RFC 1320 test suite.
    vectors = {
        "": "31d6cfe0d16ae931b73c59d7e0c089c0",
        "a": "bde52cb31de33e46245e05fbdbd6fb24",
        "abc": "a448017aaf21d8525fc10ae87aa6729d",
        "message digest": "d9130a8164549fe818874806e1c7014b",
        "abcdefghijklmnopqrstuvwxyz": "d79e1c308aa5bbcdeea8ed63df412da9",
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789": (
            "043f8582f241db351ce627e153e7f0e4"
        ),
        "1234567890" * 8: "e33b4ddc9c38f2199c3e7b164fcc0536",
    }
    for message, digest in vectors.items():
        assert _compute_md4(message) == digest


def test_compute_sha224_known_value() -> None:
    assert _compute_sha224("password") == "d63dc919e201d7bc4c825630d2cf25fdc93d4b2f0d46706d29038d01"


def test_compute_sha384_known_value() -> None:
    assert _compute_sha384("password") == (
        "a8b64babd0aca91a59bdbb7761b421d4f2bb38280d3a75ba0f21f2bebc45583d"
        "446c598660c94ce680c47d19c30783a7"
    )


def test_compute_sha3_224_known_value() -> None:
    assert _compute_sha3_224("password") == "c3f847612c3780385a859a1993dfd9fe7c4e6d7f477148e527e9374c"


def test_compute_sha3_256_known_value() -> None:
    assert _compute_sha3_256("password") == (
        "c0067d4af4e87f00dbac63b6156828237059172d1bbeac67427345d6a9fda484"
    )


def test_compute_sha3_384_known_value() -> None:
    assert _compute_sha3_384("password") == (
        "9c1565e99afa2ce7800e96a73c125363c06697c5674d59f227b3368fd00b85ea"
        "d506eefa90702673d873cb2c9357eafc"
    )


def test_compute_sha3_512_known_value() -> None:
    assert _compute_sha3_512("password") == (
        "e9a75486736a550af4fea861e2378305c4a555a05094dee1dca2f68afea49cc3"
        "a50e8de6ea131ea521311f4d6fb054a146e8282f8e35ff2e6368c1a62e909716"
    )


def test_compute_blake2s_known_value() -> None:
    assert _compute_blake2s("password") == "4c81099df884bd6e14a639d648bccd808512e48af211ae4f44d545ea6d5e5f2b"


def test_compute_blake2b_known_value() -> None:
    assert _compute_blake2b("password") == (
        "7c863950ac93c93692995e4732ce1e1466ad74a775352ffbaaf2a4a4ce9b549d"
        "0b414a1f3150452be6c7c72c694a7cb46f76452917298d33e67611f0a42addb8"
    )


def test_compute_hash_dispatch_sha224() -> None:
    assert _compute_hash("password", "sha224") == _compute_sha224("password")


def test_compute_hash_dispatch_sha384() -> None:
    assert _compute_hash("password", "sha384") == _compute_sha384("password")


def test_compute_hash_dispatch_sha3_224() -> None:
    assert _compute_hash("password", "sha3_224") == _compute_sha3_224("password")


def test_compute_hash_dispatch_sha3_256() -> None:
    assert _compute_hash("password", "sha3_256") == _compute_sha3_256("password")


def test_compute_hash_dispatch_sha3_384() -> None:
    assert _compute_hash("password", "sha3_384") == _compute_sha3_384("password")


def test_compute_hash_dispatch_sha3_512() -> None:
    assert _compute_hash("password", "sha3_512") == _compute_sha3_512("password")


def test_compute_hash_dispatch_blake2s() -> None:
    assert _compute_hash("password", "blake2s") == _compute_blake2s("password")


def test_compute_hash_dispatch_blake2b() -> None:
    assert _compute_hash("password", "blake2b") == _compute_blake2b("password")


def test_compute_hash_dispatch_aliases() -> None:
    assert _compute_hash("password", "sha-224") == _compute_sha224("password")
    assert _compute_hash("password", "sha-384") == _compute_sha384("password")
    assert _compute_hash("password", "sha3-224") == _compute_sha3_224("password")
    assert _compute_hash("password", "sha3-256") == _compute_sha3_256("password")
    assert _compute_hash("password", "sha3-384") == _compute_sha3_384("password")
    assert _compute_hash("password", "sha3-512") == _compute_sha3_512("password")
    assert _compute_hash("password", "blake2-s") == _compute_blake2s("password")
    assert _compute_hash("password", "blake2-b") == _compute_blake2b("password")


def test_md4_available_everywhere() -> None:
    assert MD4_AVAILABLE is True
    assert "md4" in _supported_algorithms()


def test_compute_hash_ntlm_known_value() -> None:
    assert _compute_hash("password", "ntlm") == _compute_ntlm("password")


# ---------------------------------------------------------------------------
# run_hash
# ---------------------------------------------------------------------------


def test_run_hash_md5_basic() -> None:
    result = run_hash(["password"], "md5")
    assert result["algorithm"] == "md5"
    assert result["passwords_hashed"] == 1
    assert result["results"][0]["password"] == "password"
    assert result["results"][0]["hash"] == "5f4dcc3b5aa765d61d8327deb882cf99"
    assert result["results"][0]["error"] is None


def test_run_hash_multiple_passwords() -> None:
    result = run_hash(["password", "123456"], "sha256")
    assert result["passwords_hashed"] == 2
    assert len(result["results"]) == 2


def test_run_hash_drops_empty_passwords() -> None:
    result = run_hash(["  ", "password", ""], "md5")
    assert result["passwords_hashed"] == 1
    assert result["results"][0]["password"] == "password"


def test_run_hash_default_algorithm_md5() -> None:
    result = run_hash(["password"])
    assert result["algorithm"] == "md5"


def test_run_hash_normalizes_algorithm() -> None:
    result = run_hash(["password"], "SHA-256")
    assert result["algorithm"] == "sha256"


def test_run_hash_unsupported_algorithm_raises() -> None:
    try:
        run_hash(["password"], "ripemd160")
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass


def test_run_hash_ntlm_known_value() -> None:
    result = run_hash(["password"], "ntlm")
    assert result["results"][0]["hash"] == "8846f7eaee8fb117ad06bdd830b7586c"
    assert result["results"][0]["error"] is None
    assert result["notes"] == []


def test_run_hash_md4_known_value() -> None:
    result = run_hash(["password"], "md4")
    assert result["results"][0]["hash"] == "8a9d093f14f8701df17732b2bb182c74"
    assert result["results"][0]["error"] is None
    assert result["notes"] == []


def test_run_hash_empty_passwords() -> None:
    result = run_hash([], "md5")
    assert result["passwords_hashed"] == 0
    assert result["results"] == []


def test_run_hash_all_algorithms() -> None:
    for algo in (
        "md5",
        "sha1",
        "sha224",
        "sha256",
        "sha384",
        "sha512",
        "sha3_224",
        "sha3_256",
        "sha3_384",
        "sha3_512",
        "blake2s",
        "blake2b",
        "ntlm",
        "md4",
    ):
        result = run_hash(["password"], algo)
        assert result["algorithm"] == algo
        assert result["results"][0]["hash"] is not None


# ---------------------------------------------------------------------------
# JSON formatter
# ---------------------------------------------------------------------------


def test_format_hash_report_json_basic() -> None:
    data = run_hash(["password"], "md5")
    output = format_hash_report_json(data)
    parsed = json.loads(output)
    assert parsed["algorithm"] == "md5"
    assert parsed["passwords_hashed"] == 1
    assert parsed["results"][0]["hash"] == "5f4dcc3b5aa765d61d8327deb882cf99"


def test_format_hash_report_json_empty() -> None:
    data = run_hash([], "md5")
    output = format_hash_report_json(data)
    parsed = json.loads(output)
    assert parsed["passwords_hashed"] == 0
    assert parsed["results"] == []


def test_format_hash_report_json_includes_notes() -> None:
    data = run_hash(["password"], "ntlm")
    output = format_hash_report_json(data)
    parsed = json.loads(output)
    assert "notes" in parsed


# ---------------------------------------------------------------------------
# Markdown formatter
# ---------------------------------------------------------------------------


def test_format_hash_report_markdown_basic() -> None:
    data = run_hash(["password"], "md5")
    output = format_hash_report_markdown(data)
    assert "Password Hash Report" in output
    assert "md5" in output
    assert "5f4dcc3b5aa765d61d8327deb882cf99" in output
    assert "password" in output


def test_format_hash_report_markdown_empty() -> None:
    data = run_hash([], "md5")
    output = format_hash_report_markdown(data)
    assert "Password Hash Report" in output
    assert "No passwords provided for hashing" in output


def test_format_hash_report_markdown_pipe_escape() -> None:
    data = run_hash(["pass|word"], "md5")
    output = format_hash_report_markdown(data)
    assert "pass\\|word" in output


def test_format_hash_report_markdown_includes_ntlm_notes() -> None:
    data = run_hash(["password"], "ntlm")
    output = format_hash_report_markdown(data)
    assert "8846f7eaee8fb117ad06bdd830b7586c" in output


def test_format_hash_report_markdown_multiple_algorithms() -> None:
    data = run_hash(["password"], "sha256")
    output = format_hash_report_markdown(data)
    assert "sha256" in output
    assert "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8" in output


def test_format_hash_report_markdown_non_dict_data() -> None:
    output = format_hash_report_markdown(cast(Any, None))
    assert "Password Hash Report" in output
    assert "Algorithm:** None" in output
    assert "Passwords Hashed:** None" in output


def test_format_hash_report_markdown_non_dict_entry_in_results() -> None:
    data = {
        "algorithm": "md5",
        "passwords_hashed": 1,
        "salt": False,
        "pepper": False,
        "iterations": None,
        "salt_value": None,
        "results": ["not a dict", {"password": "pwd", "algorithm": "md5", "hash": "abc"}],
        "notes": [],
    }
    output = format_hash_report_markdown(data)
    assert "Password Hash Report" in output
    assert "pwd" in output
    assert "abc" in output


def test_format_hash_report_markdown_notes_all_invalid_type() -> None:
    data = run_hash(["password"], "md5")
    data["notes"] = cast(Any, [None, None, None])
    output = format_hash_report_markdown(data)
    assert "## Notes" in output
    # All notes are None, so no bullet points should be added
    assert output.count("-") == 0 or "- None" not in output


def test_format_hash_report_markdown_note_invalid_type_in_list() -> None:
    data = run_hash(["password"], "md5")
    data["notes"] = cast(Any, ["valid note", None, 42])
    output = format_hash_report_markdown(data)
    assert "## Notes" in output
    assert "- valid note" in output
    assert "- 42" in output
    # None should be skipped
    assert "\n- None" not in output


def test_format_hash_report_markdown_empty_notes_list() -> None:
    data = run_hash(["password"], "md5")
    data["notes"] = []
    output = format_hash_report_markdown(data)
    # Empty notes list should not add Notes section
    assert "## Notes" not in output


# ---------------------------------------------------------------------------
# Password check (run_check)
# ---------------------------------------------------------------------------


def test_run_check_md5_match() -> None:
    result = run_check("password", "5f4dcc3b5aa765d61d8327deb882cf99")
    assert result["match"] is True
    assert result["algorithm"] == "md5"
    assert result["computed"] == "5f4dcc3b5aa765d61d8327deb882cf99"
    assert result["error"] is None
    assert result["password"] == "password"


def test_run_check_md5_mismatch() -> None:
    result = run_check("wrongpass", "5f4dcc3b5aa765d61d8327deb882cf99")
    assert result["match"] is False
    assert result["computed"] != "5f4dcc3b5aa765d61d8327deb882cf99"


def test_run_check_sha256_match() -> None:
    result = run_check(
        "password",
        "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",
    )
    assert result["match"] is True
    assert result["algorithm"] == "sha256"


def test_run_check_explicit_algorithm() -> None:
    result = run_check(
        "password",
        "5f4dcc3b5aa765d61d8327deb882cf99",
        algorithm="md5",
    )
    assert result["match"] is True
    assert result["algorithm"] == "md5"


def test_run_check_md4_iterations_cap_reports_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ethscan.hash

    monkeypatch.delitem(ethscan.hash._HASHLIB_ALGORITHMS, "md4", raising=False)
    result = run_check(
        "password",
        "1a87747a9ec8f83f194a7b279d89e593",
        algorithm="md4",
        salt="s",
        iterations=100_001,
    )
    assert result["computed"] is None
    assert result["match"] is None
    assert result["error"] is not None
    assert "<= 100000" in result["error"]


def test_run_check_case_insensitive_digest() -> None:
    result = run_check("password", "5F4DCC3B5AA765D61D8327DEB882CF99")
    assert result["match"] is True


def test_run_check_infers_sha1_from_length() -> None:
    result = run_check("password", "5baa61e4c9b93f3f0682250b6cf8331b7ee68fd8")
    assert result["match"] is True
    assert result["algorithm"] == "sha1"


def test_run_check_infers_sha512_from_length() -> None:
    sha512 = (
        "b109f3bbbc244eb82441917ed06d618b9008dd09b3befd1b5e07394c706a8bb98"
        "0b1d7785e5976ec049b46df5f1326af5a2ea6d103fd07c95385ffab0cacbc86"
    )
    result = run_check("password", sha512)
    assert result["match"] is True
    assert result["algorithm"] == "sha512"


def test_run_check_unknown_length_error() -> None:
    result = run_check("password", "deadbeef")
    assert result["match"] is None
    assert result["error"] is not None
    assert "Could not infer algorithm" in result["error"]


def test_run_check_non_hex_digest_known_length_error() -> None:
    # A 32-char garbage digest must not be silently treated as md5.
    result = run_check("password", "z" * 32)
    assert result["match"] is None
    assert result["algorithm"] is None
    assert result["computed"] is None
    assert result["error"] is not None
    assert "Could not infer algorithm" in result["error"]


def test_run_check_unsupported_algorithm_error() -> None:
    result = run_check("password", "5f4dcc3b5aa765d61d8327deb882cf99", algorithm="ripemd160")
    assert result["match"] is None
    assert result["error"] is not None


def test_run_check_md4_explicit_digest() -> None:
    # 32-char digest with explicit md4 algorithm (MD4("password")).
    result = run_check(
        "password",
        "8a9d093f14f8701df17732b2bb182c74",
        algorithm="md4",
    )
    assert result["algorithm"] == "md4"
    assert result["match"] is True
    assert result["error"] is None


def test_run_check_infers_md4_from_length() -> None:
    # MD4 and MD5 share the 32-character length; implicit inference must
    # try MD4 and report MATCH instead of preferring MD5 blindly.
    result = run_check("password", "8a9d093f14f8701df17732b2bb182c74")
    assert result["match"] is True
    assert result["algorithm"] == "md4"
    assert result["computed"] == "8a9d093f14f8701df17732b2bb182c74"
    assert result["error"] is None


def test_run_check_infers_ntlm_from_length() -> None:
    # NTLM also shares the 32-character length with MD5.
    result = run_check("password", "8846f7eaee8fb117ad06bdd830b7586c")
    assert result["match"] is True
    assert result["algorithm"] == "ntlm"
    assert result["error"] is None


def test_run_check_infers_sha3_256_from_length() -> None:
    # SHA3-256, SHA-256 and BLAKE2s share the 64-character length.
    digest = hashlib.sha3_256(b"password").hexdigest()
    result = run_check("password", digest)
    assert result["match"] is True
    assert result["algorithm"] == "sha3_256"
    assert result["error"] is None


def test_run_check_infers_blake2s_from_length() -> None:
    digest = hashlib.blake2s(b"password").hexdigest()
    result = run_check("password", digest)
    assert result["match"] is True
    assert result["algorithm"] == "blake2s"
    assert result["error"] is None


def test_run_check_infers_blake2b_from_length() -> None:
    # BLAKE2b, SHA-512 and SHA3-512 share the 128-character length.
    digest = hashlib.blake2b(b"password").hexdigest()
    result = run_check("password", digest)
    assert result["match"] is True
    assert result["algorithm"] == "blake2b"
    assert result["error"] is None


def test_run_check_infers_md4_pbkdf2_from_length() -> None:
    # PBKDF2-HMAC-MD4("password", "saltvalue", 1000), verified against PHP.
    # Implicit inference must try MD4 (and skip NTLM, which cannot be
    # iterated) and report MATCH.
    result = run_check(
        "password",
        "1a87747a9ec8f83f194a7b279d89e593",
        salt="saltvalue",
        iterations=1000,
    )
    assert result["match"] is True
    assert result["algorithm"] == "md4"
    assert result["error"] is None


def test_run_check_implicit_mismatch_skips_unsupported_candidate() -> None:
    # With a pepper, NTLM cannot be computed and must be skipped; the
    # preferred MD5 candidate still yields a deterministic mismatch.
    result = run_check(
        "wrongpass",
        "5f4dcc3b5aa765d61d8327deb882cf99",
        pepper="pepper",
    )
    assert result["match"] is False
    assert result["algorithm"] == "md5"
    assert result["error"] is None


def test_run_check_explicit_algorithm_mismatch_does_not_fall_back() -> None:
    # An explicit --algorithm is authoritative: no implicit fallback.
    result = run_check(
        "wrongpass",
        "5f4dcc3b5aa765d61d8327deb882cf99",
        algorithm="md5",
    )
    assert result["match"] is False
    assert result["algorithm"] == "md5"
    assert result["error"] is None


# ---------------------------------------------------------------------------
# Check formatters
# ---------------------------------------------------------------------------


def test_format_check_report_json_basic() -> None:
    result = run_check("password", "5f4dcc3b5aa765d61d8327deb882cf99")
    output = format_check_report_json(result)
    parsed = json.loads(output)
    assert parsed["match"] is True
    assert parsed["algorithm"] == "md5"


def test_format_check_report_json_mismatch() -> None:
    result = run_check("wrongpass", "5f4dcc3b5aa765d61d8327deb882cf99")
    output = format_check_report_json(result)
    parsed = json.loads(output)
    assert parsed["match"] is False


def test_format_check_report_json_error() -> None:
    result = run_check("password", "deadbeef")
    output = format_check_report_json(result)
    parsed = json.loads(output)
    assert parsed["match"] is None
    assert parsed["error"] is not None


def test_format_check_report_markdown_match() -> None:
    result = run_check("password", "5f4dcc3b5aa765d61d8327deb882cf99")
    output = format_check_report_markdown(result)
    assert "Password Check Report" in output
    assert "MATCH" in output
    assert "md5" in output


def test_format_check_report_markdown_mismatch() -> None:
    result = run_check("wrongpass", "5f4dcc3b5aa765d61d8327deb882cf99")
    output = format_check_report_markdown(result)
    assert "MISMATCH" in output


def test_format_check_report_markdown_error() -> None:
    result = run_check("password", "deadbeef")
    output = format_check_report_markdown(result)
    assert "UNKNOWN" in output
    assert "Error" in output


def test_format_check_report_markdown_pipe_escape() -> None:
    result = run_check("pass|word", "5f4dcc3b5aa765d61d8327deb882cf99")
    output = format_check_report_markdown(result)
    assert "pass\\|word" in output


def test_format_check_report_markdown_no_algorithm() -> None:
    result = run_check("password", "deadbeef")
    output = format_check_report_markdown(result)
    # algorithm is None -> no Algorithm line
    assert "**Algorithm:**" not in output


def test_format_check_report_markdown_non_dict_data() -> None:
    output = format_check_report_markdown(cast(Any, None))
    assert "Password Check Report" in output
    assert "**Password:**" in output
    assert "**Digest:**" in output
    assert "**Algorithm:**" not in output


# ---------------------------------------------------------------------------
# Salt / pepper (salted & peppered hashing)
# ---------------------------------------------------------------------------


def test_compute_peppered_hash_known_value() -> None:
    import hmac

    expected = hmac.new(b"secretpepper", b"password", "sha256").hexdigest()
    assert _compute_peppered_hash("password", "sha256", "secretpepper") == expected


def test_compute_peppered_hash_matches_inline() -> None:
    assert (
        _compute_peppered_hash("password", "sha256", "secretpepper")
        == "e8bb12880be0eb5b568514ffa2acaa9b74648dadcebe545a07585fee8ea552ad"
    )


def test_compute_peppered_hash_unsupported_algorithm() -> None:
    try:
        _compute_peppered_hash("password", "ntlm", "pepper")
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass


def test_compute_peppered_hash_md4_known_vectors() -> None:
    # HMAC-MD4 (RFC 2104 construction) checked against an independent
    # implementation; works even when OpenSSL does not expose MD4.
    assert (
        _compute_peppered_hash("Hi There", "md4", "\x0b" * 16)
        == "90a79458f58f437e21f169cdba283da6"
    )
    assert (
        _compute_peppered_hash("Test With Truncation", "md4", "\xaa" * 80)
        == "0d4e5ccdf8842346e08b673beec9d498"
    )
    assert (
        _compute_password_hash("password", "md4", salt="saltvalue", pepper="secretpepper")
        == "5ac4dd6e10c55875bbed60bfe5b7a059"
    )


def test_compute_password_hash_no_salt_no_pepper() -> None:
    assert _compute_password_hash("password", "md5") == _compute_md5("password")


def test_compute_password_hash_salt_prepends() -> None:
    # salt+password via standard hash
    assert _compute_password_hash("password", "md5", salt="saltvalue") == (
        "e137588f7bb4aa4f0c24592088b82f31"
    )


def test_compute_password_hash_pepper_is_hmac() -> None:
    assert _compute_password_hash("password", "sha256", pepper="secretpepper") == (
        "e8bb12880be0eb5b568514ffa2acaa9b74648dadcebe545a07585fee8ea552ad"
    )


def test_compute_password_hash_salt_and_pepper_combined() -> None:
    # HMAC(pepper, salt+password, sha256)
    assert _compute_password_hash("password", "sha256", salt="saltvalue", pepper="secretpepper") == (
        "862e3f4b4c304c5da6c560833847a8434f110c55c23dfba9bff2982238c8fc59"
    )


def test_compute_password_hash_pepper_unsupported_raises() -> None:
    try:
        _compute_password_hash("password", "ntlm", pepper="pepper")
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass


# ---------------------------------------------------------------------------
# PBKDF2 iterations
# ---------------------------------------------------------------------------


def test_compute_pbkdf2_hash_known_value() -> None:
    import hashlib

    expected = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    assert _compute_pbkdf2_hash("password", "sha256", "saltvalue", 1000) == expected


def test_compute_pbkdf2_hash_unsupported_algorithm() -> None:
    try:
        _compute_pbkdf2_hash("password", "ntlm", "saltvalue", 1000)
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass


def test_compute_pbkdf2_hash_non_positive_iterations() -> None:
    try:
        _compute_pbkdf2_hash("password", "sha256", "saltvalue", 0)
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass
    try:
        _compute_pbkdf2_hash("password", "sha256", "saltvalue", -5)
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass


def test_compute_pbkdf2_hash_sha256_iteration_cap() -> None:
    try:
        _compute_pbkdf2_hash("password", "sha256", "saltvalue", 1_000_001)
        raise AssertionError("Expected ValueError")
    except ValueError as exc:
        assert "<= 1000000" in str(exc)


def test_compute_pbkdf2_hash_md4_pure_python_iteration_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ethscan.hash

    # Force the pure-Python path: platforms whose OpenSSL exposes MD4 would
    # otherwise use the higher hashlib ceiling and compute instead of reject.
    monkeypatch.delitem(ethscan.hash._HASHLIB_ALGORITHMS, "md4", raising=False)
    try:
        _compute_pbkdf2_hash("password", "md4", "saltvalue", 100_001)
        raise AssertionError("Expected ValueError")
    except ValueError as exc:
        assert "<= 100000" in str(exc)

    # Boundary: 100000 is allowed on the pure-Python path; stub the expensive
    # KDF so the boundary is checked without a ~9s computation.
    calls: list[int] = []

    def fake_pbkdf2_md4(
        password: bytes, salt: bytes, iterations: int, dklen: int = 16
    ) -> bytes:
        calls.append(iterations)
        return b"\x00" * dklen

    monkeypatch.setattr(ethscan.hash, "_pbkdf2_hmac_md4", fake_pbkdf2_md4)
    assert _compute_pbkdf2_hash("password", "md4", "saltvalue", 100_000) == (
        "00" * 16
    )
    assert calls == [100_000]


def test_compute_pbkdf2_hash_md4_hashlib_iteration_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ethscan.hash

    # When hashlib exposes MD4, the implementation-aware ceiling is 1M.
    monkeypatch.setitem(ethscan.hash._HASHLIB_ALGORITHMS, "md4", "md4")
    calls: list[tuple[str, int]] = []

    def fake_pbkdf2(
        name: str,
        password: bytes,
        salt: bytes,
        iterations: int,
    ) -> bytes:
        calls.append((name, iterations))
        return b"\x00" * 16

    monkeypatch.setattr(ethscan.hash.hashlib, "pbkdf2_hmac", fake_pbkdf2)
    # 100001 is allowed on the hashlib path (below the 1M ceiling).
    assert _compute_pbkdf2_hash("password", "md4", "saltvalue", 100_001) == (
        "00" * 16
    )
    assert calls == [("md4", 100_001)]

    # 1000001 exceeds the hashlib ceiling and is rejected before computing.
    try:
        _compute_pbkdf2_hash("password", "md4", "saltvalue", 1_000_001)
        raise AssertionError("Expected ValueError")
    except ValueError as exc:
        assert "<= 1000000" in str(exc)
    assert calls == [("md4", 100_001)]


def test_run_hash_md4_iterations_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ethscan.hash

    monkeypatch.delitem(ethscan.hash._HASHLIB_ALGORITHMS, "md4", raising=False)
    result = run_hash(["password"], "md4", salt="s", iterations=100_001)
    assert result["results"][0]["error"] is not None
    assert result["results"][0]["hash"] is None


def test_compute_pbkdf2_hash_wraps_hashlib_errors() -> None:
    from unittest.mock import patch

    for exc in (OverflowError("overflow"), ValueError("bad digest")):
        with patch("ethscan.hash.hashlib.pbkdf2_hmac", side_effect=exc):
            try:
                _compute_pbkdf2_hash("password", "sha256", "saltvalue", 1000)
            except ValueError as caught:
                assert str(caught) == f"PBKDF2 computation failed: {exc}"
            else:
                raise AssertionError("Expected ValueError")


def test_compute_password_hash_iterations() -> None:
    import hashlib

    expected = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    assert _compute_password_hash(
        "password", "sha256", salt="saltvalue", iterations=1000
    ) == expected


def test_compute_password_hash_iterations_requires_salt() -> None:
    try:
        _compute_password_hash("password", "sha256", iterations=1000)
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass


def test_compute_password_hash_iterations_with_pepper() -> None:
    import hashlib
    import hmac

    pbkdf2_digest = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    expected = hmac.new(
        b"secretpepper",
        pbkdf2_digest.encode("utf-8"),
        "sha256",
    ).hexdigest()
    assert _compute_password_hash(
        "password",
        "sha256",
        salt="saltvalue",
        pepper="secretpepper",
        iterations=1000,
    ) == expected


def test_compute_password_hash_iterations_ntlm_error() -> None:
    try:
        _compute_password_hash(
            "password", "ntlm", salt="saltvalue", iterations=1000
        )
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass


def test_compute_pbkdf2_hash_md4_known_value() -> None:
    # PBKDF2-HMAC-MD4("password", "saltvalue", 1000, 16)
    # Verified against PHP: hash_pbkdf2("md4","password","saltvalue",1000,16,true)
    expected = "1a87747a9ec8f83f194a7b279d89e593"
    assert _compute_pbkdf2_hash("password", "md4", "saltvalue", 1000) == expected


def test_compute_password_hash_iterations_md4() -> None:
    expected = "1a87747a9ec8f83f194a7b279d89e593"
    assert _compute_password_hash(
        "password", "md4", salt="saltvalue", iterations=1000
    ) == expected


def test_compute_password_hash_iterations_md4_with_pepper() -> None:
    # Uses hex PBKDF2 digest as HMAC message (consistent with SHA256 behavior)
    pbkdf2_digest = "1a87747a9ec8f83f194a7b279d89e593"
    from ethscan.hash import _md4_hmac_hex

    expected = _md4_hmac_hex(b"secretpepper", pbkdf2_digest.encode("utf-8"))
    assert _compute_password_hash(
        "password",
        "md4",
        salt="saltvalue",
        pepper="secretpepper",
        iterations=1000,
    ) == expected


def test_compute_password_hash_iterations_md4_requires_salt() -> None:
    try:
        _compute_password_hash("password", "md4", iterations=1000)
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass


def test_pbkdf2_hmac_md4_dklen_too_large() -> None:
    from ethscan.hash import _pbkdf2_hmac_md4

    dklen = (2**32 - 1) * 16 + 1
    try:
        _pbkdf2_hmac_md4(b"password", b"saltvalue", 1, dklen)
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass


def test_run_hash_with_salt() -> None:
    result = run_hash(["password"], "md5", salt="saltvalue")
    assert result["salt"] is True
    assert result["pepper"] is False
    assert result["results"][0]["salt"] is True
    assert result["results"][0]["pepper"] is False
    assert result["results"][0]["hash"] == "e137588f7bb4aa4f0c24592088b82f31"
    assert any("Salt applied" in n for n in result["notes"])


def test_run_hash_with_pepper() -> None:
    result = run_hash(["password"], "sha256", pepper="secretpepper")
    assert result["salt"] is False
    assert result["pepper"] is True
    assert result["results"][0]["hash"] == "e8bb12880be0eb5b568514ffa2acaa9b74648dadcebe545a07585fee8ea552ad"
    assert any("Pepper applied" in n for n in result["notes"])


def test_run_hash_with_salt_and_pepper() -> None:
    result = run_hash(["password"], "sha256", salt="saltvalue", pepper="secretpepper")
    assert result["salt"] is True
    assert result["pepper"] is True
    assert result["results"][0]["hash"] == "862e3f4b4c304c5da6c560833847a8434f110c55c23dfba9bff2982238c8fc59"
    assert len(result["notes"]) == 2


def test_run_hash_salt_changes_hash_from_unsalted() -> None:
    unsalted = run_hash(["password"], "md5")["results"][0]["hash"]
    salted = run_hash(["password"], "md5", salt="saltvalue")["results"][0]["hash"]
    assert unsalted != salted


def test_run_hash_pepper_not_in_salt_only_mode() -> None:
    result = run_hash(["password"], "sha256", salt="saltvalue")
    assert result["pepper"] is False
    assert result["results"][0]["pepper"] is False


def test_run_hash_pepper_not_in_pepper_only_mode() -> None:
    result = run_hash(["password"], "sha256", pepper="secretpepper")
    assert result["salt"] is False
    assert result["results"][0]["salt"] is False


def test_run_hash_ntlm_with_pepper_graceful_error() -> None:
    result = run_hash(["password"], "ntlm", pepper="pepper")
    assert result["results"][0]["error"] is not None
    assert result["results"][0]["hash"] is None


def test_run_hash_md5_pepper_known_value() -> None:
    assert run_hash(["password"], "md5", pepper="secretpepper")["results"][0]["hash"] == (
        "6f356fbe1394b2277fac9a919342967d"
    )


def test_run_hash_salt_multiple_passwords() -> None:
    result = run_hash(["password", "123456"], "sha256", salt="s")
    assert result["passwords_hashed"] == 2
    assert result["salt"] is True
    assert result["results"][0]["salt"] is True
    assert result["results"][1]["salt"] is True


def test_format_hash_report_json_includes_salt_pepper() -> None:
    data = run_hash(["password"], "sha256", salt="s", pepper="p")
    parsed = json.loads(format_hash_report_json(data))
    assert parsed["salt"] is True
    assert parsed["pepper"] is True
    assert parsed["results"][0]["salt"] is True
    assert parsed["results"][0]["pepper"] is True


def test_format_hash_report_markdown_shows_salt_and_pepper() -> None:
    data = run_hash(["password"], "sha256", salt="s", pepper="p")
    output = format_hash_report_markdown(data)
    assert "Salt" in output
    assert "Pepper" in output


def test_format_hash_report_markdown_no_salt_no_pepper_lines() -> None:
    data = run_hash(["password"], "md5")
    output = format_hash_report_markdown(data)
    assert "**Salt:**" not in output
    assert "**Pepper:**" not in output


# ---------------------------------------------------------------------------
# run_check with salt / pepper
# ---------------------------------------------------------------------------


def test_run_check_with_salt_match() -> None:
    digest = "e137588f7bb4aa4f0c24592088b82f31"
    result = run_check("password", digest, algorithm="md5", salt="saltvalue")
    assert result["match"] is True
    assert result["salt"] is True
    assert result["pepper"] is False


def test_run_check_with_salt_mismatch() -> None:
    digest = "e137588f7bb4aa4f0c24592088b82f31"
    result = run_check("wrongpass", digest, algorithm="md5", salt="saltvalue")
    assert result["match"] is False


def test_run_check_with_pepper_match() -> None:
    digest = "e8bb12880be0eb5b568514ffa2acaa9b74648dadcebe545a07585fee8ea552ad"
    result = run_check(
        "password", digest, algorithm="sha256", pepper="secretpepper"
    )
    assert result["match"] is True
    assert result["pepper"] is True
    assert result["salt"] is False


def test_run_check_with_salt_and_pepper_match() -> None:
    digest = "862e3f4b4c304c5da6c560833847a8434f110c55c23dfba9bff2982238c8fc59"
    result = run_check(
        "password",
        digest,
        algorithm="sha256",
        salt="saltvalue",
        pepper="secretpepper",
    )
    assert result["match"] is True
    assert result["salt"] is True
    assert result["pepper"] is True


def test_run_check_pepper_unsupported_algorithm_error() -> None:
    result = run_check("password", "5f4dcc3b5aa765d61d8327deb882cf99", algorithm="ntlm", pepper="p")
    assert result["match"] is None
    assert result["error"] is not None


def test_format_check_report_json_includes_salt_pepper() -> None:
    digest = "e137588f7bb4aa4f0c24592088b82f31"
    result = run_check("password", digest, algorithm="md5", salt="saltvalue")
    parsed = json.loads(format_check_report_json(result))
    assert parsed["salt"] is True
    assert parsed["pepper"] is False


def test_format_check_report_markdown_shows_salt_and_pepper() -> None:
    digest = "862e3f4b4c304c5da6c560833847a8434f110c55c23dfba9bff2982238c8fc59"
    result = run_check(
        "password",
        digest,
        algorithm="sha256",
        salt="saltvalue",
        pepper="secretpepper",
    )
    output = format_check_report_markdown(result)
    assert "Salt" in output
    assert "Pepper" in output
    assert "MATCH" in output


def test_format_check_report_markdown_no_salt_no_pepper_lines() -> None:
    result = run_check("password", "5f4dcc3b5aa765d61d8327deb882cf99")
    output = format_check_report_markdown(result)
    assert "**Salt:**" not in output
    assert "**Pepper:**" not in output


# ---------------------------------------------------------------------------
# PBKDF2 iterations (run_hash / run_check / formatters)
# ---------------------------------------------------------------------------


def test_run_hash_iterations() -> None:
    import hashlib

    expected = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    result = run_hash(["password"], "sha256", salt="saltvalue", iterations=1000)
    assert result["iterations"] == 1000
    assert result["salt"] is True
    assert result["salt_value"] == "saltvalue"
    assert result["results"][0]["iterations"] == 1000
    assert result["results"][0]["salt_value"] == "saltvalue"
    assert result["results"][0]["hash"] == expected
    assert any("PBKDF2" in n for n in result["notes"])


def test_run_hash_iterations_requires_salt() -> None:
    result = run_hash(["password"], "sha256", iterations=1000)
    assert result["results"][0]["error"] is not None
    assert "PBKDF2" in result["results"][0]["error"]
    assert result["results"][0]["hash"] is None


def test_run_hash_iterations_ntlm_error() -> None:
    result = run_hash(["password"], "ntlm", salt="saltvalue", iterations=1000)
    assert result["results"][0]["error"] is not None
    assert result["results"][0]["hash"] is None


def test_run_hash_iterations_with_pepper() -> None:
    import hashlib
    import hmac

    pbkdf2_digest = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    expected = hmac.new(
        b"secretpepper",
        pbkdf2_digest.encode("utf-8"),
        "sha256",
    ).hexdigest()
    result = run_hash(
        ["password"],
        "sha256",
        salt="saltvalue",
        pepper="secretpepper",
        iterations=1000,
    )
    assert result["results"][0]["hash"] == expected
    assert result["results"][0]["pepper"] is True
    assert result["results"][0]["iterations"] == 1000


def test_run_hash_iterations_zero_or_negative() -> None:
    for bad in (0, -1):
        result = run_hash(["password"], "sha256", salt="s", iterations=bad)
        assert result["results"][0]["error"] is not None
        assert result["results"][0]["hash"] is None


def test_run_check_iterations_match() -> None:
    import hashlib

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    result = run_check(
        "password",
        digest,
        algorithm="sha256",
        salt="saltvalue",
        iterations=1000,
    )
    assert result["match"] is True
    assert result["iterations"] == 1000
    assert result["salt_value"] == "saltvalue"


def test_run_check_iterations_mismatch() -> None:
    import hashlib

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    result = run_check(
        "wrongpass",
        digest,
        algorithm="sha256",
        salt="saltvalue",
        iterations=1000,
    )
    assert result["match"] is False
    assert result["iterations"] == 1000


def test_run_check_iterations_requires_salt() -> None:
    result = run_check(
        "password",
        "5f4dcc3b5aa765d61d8327deb882cf99",
        algorithm="md5",
        iterations=1000,
    )
    assert result["match"] is None
    assert result["error"] is not None
    assert "PBKDF2" in result["error"]


def _peppered_pbkdf2_digest(password: str, salt: str, pepper: str, iterations: int, algorithm: str = "sha256") -> str:
    import hashlib
    import hmac

    pbkdf2 = hashlib.pbkdf2_hmac(algorithm, password.encode("utf-8"), salt.encode("utf-8"), iterations).hex()
    return hmac.new(pepper.encode("utf-8"), pbkdf2.encode("utf-8"), algorithm).hexdigest()


def test_run_check_iterations_with_pepper_match() -> None:
    digest = _peppered_pbkdf2_digest("password", "saltvalue", "peppervalue", 1000)
    result = run_check(
        "password",
        digest,
        algorithm="sha256",
        salt="saltvalue",
        pepper="peppervalue",
        iterations=1000,
    )
    assert result["match"] is True
    assert result["iterations"] == 1000
    assert result["salt_value"] == "saltvalue"
    assert result["pepper"] is True


def test_run_check_iterations_with_pepper_mismatch() -> None:
    digest = _peppered_pbkdf2_digest("password", "saltvalue", "peppervalue", 1000)
    result = run_check(
        "wrongpass",
        digest,
        algorithm="sha256",
        salt="saltvalue",
        pepper="peppervalue",
        iterations=1000,
    )
    assert result["match"] is False
    assert result["iterations"] == 1000
    assert result["salt_value"] == "saltvalue"
    assert result["pepper"] is True


def test_format_hash_report_json_includes_iterations() -> None:
    data = run_hash(["password"], "sha256", salt="saltvalue", iterations=1000)
    parsed = json.loads(format_hash_report_json(data))
    assert parsed["iterations"] == 1000
    assert parsed["salt_value"] == "saltvalue"
    assert parsed["results"][0]["iterations"] == 1000
    assert parsed["results"][0]["salt_value"] == "saltvalue"


def test_format_hash_report_markdown_shows_iterations() -> None:
    data = run_hash(["password"], "sha256", salt="saltvalue", iterations=1000)
    output = format_hash_report_markdown(data)
    assert "Iterations" in output
    assert "1000" in output
    assert "Salt Value" in output


def test_format_hash_report_markdown_no_iterations_lines() -> None:
    data = run_hash(["password"], "md5")
    output = format_hash_report_markdown(data)
    assert "**Iterations:**" not in output
    assert "**Salt Value:**" not in output


def test_format_check_report_json_includes_iterations() -> None:
    import hashlib

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    result = run_check(
        "password",
        digest,
        algorithm="sha256",
        salt="saltvalue",
        iterations=1000,
    )
    parsed = json.loads(format_check_report_json(result))
    assert parsed["iterations"] == 1000
    assert parsed["salt_value"] == "saltvalue"


def test_format_check_report_markdown_shows_iterations() -> None:
    import hashlib

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    result = run_check(
        "password",
        digest,
        algorithm="sha256",
        salt="saltvalue",
        iterations=1000,
    )
    output = format_check_report_markdown(result)
    assert "Iterations" in output
    assert "1000" in output
    assert "Salt Value" in output
    assert "MATCH" in output


def test_format_check_report_markdown_no_iterations_lines() -> None:
    result = run_check("password", "5f4dcc3b5aa765d61d8327deb882cf99")
    output = format_check_report_markdown(result)
    assert "**Iterations:**" not in output
    assert "**Salt Value:**" not in output


# ---------------------------------------------------------------------------
# CSV formatter (hash mode)
# ---------------------------------------------------------------------------


def test_format_hash_report_csv_basic() -> None:
    data = run_hash(["password"], "md5")
    output = format_hash_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "password,hash,algorithm,salt,pepper,iterations,error"
    assert "password" in lines[1]
    assert "5f4dcc3b5aa765d61d8327deb882cf99" in lines[1]
    assert "md5" in lines[1]
    assert "false" in lines[1]  # salt=false
    assert "false" in lines[1]  # pepper=false


def test_format_hash_report_csv_multiple_passwords() -> None:
    data = run_hash(["password", "123456"], "sha256")
    output = format_hash_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert len(lines) == 3  # header + 2 rows
    assert "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8" in lines[1]


def test_format_hash_report_csv_empty() -> None:
    data = run_hash([], "md5")
    output = format_hash_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "password,hash,algorithm,salt,pepper,iterations,error"


def test_format_hash_report_csv_with_salt_pepper() -> None:
    data = run_hash(["password"], "sha256", salt="saltvalue", pepper="secretpepper")
    output = format_hash_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert "true" in lines[1]  # salt=true
    assert "true" in lines[1]  # pepper=true


def test_format_hash_report_csv_with_iterations() -> None:
    import hashlib

    expected = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    data = run_hash(["password"], "sha256", salt="saltvalue", iterations=1000)
    output = format_hash_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert expected in lines[1]
    assert "1000" in lines[1]


def test_format_hash_report_csv_pipe_escaping() -> None:
    data = run_hash(["pass|word"], "md5")
    output = format_hash_report_csv(data)

    # With QUOTE_MINIMAL, pipe characters don't require quoting
    assert "pass|word" in output


# ---------------------------------------------------------------------------
# CSV formatter (check mode)
# ---------------------------------------------------------------------------


def test_format_check_report_csv_match() -> None:
    result = run_check("password", "5f4dcc3b5aa765d61d8327deb882cf99")
    output = format_check_report_csv(result)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "password,digest,algorithm,salt,pepper,iterations,computed,match,error"
    assert "true" in lines[1]  # match=true


def test_format_check_report_csv_mismatch() -> None:
    result = run_check("wrongpass", "5f4dcc3b5aa765d61d8327deb882cf99")
    output = format_check_report_csv(result)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert "false" in lines[1]  # match=false


def test_format_check_report_csv_error() -> None:
    result = run_check("password", "deadbeef")
    output = format_check_report_csv(result)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert "Could not infer algorithm" in lines[1]


def test_format_check_report_csv_with_salt_pepper() -> None:
    digest = "e137588f7bb4aa4f0c24592088b82f31"
    result = run_check("password", digest, algorithm="md5", salt="saltvalue")
    output = format_check_report_csv(result)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert "true" in lines[1]  # salt=true
    assert "saltvalue" not in output  # salt value not echoed for security


def test_format_check_report_csv_pipe_escaping() -> None:
    result = run_check("pass|word", "5f4dcc3b5aa765d61d8327deb882cf99")
    output = format_check_report_csv(result)

    # With QUOTE_MINIMAL, pipe characters don't require quoting
    assert "pass|word" in output


def test_format_hash_report_csv_non_dict_data() -> None:
    output = format_hash_report_csv(cast(Any, None))
    lines = output.strip().split("\n")
    assert lines[0] == "password,hash,algorithm,salt,pepper,iterations,error"
    assert len(lines) == 1  # only header


def test_format_hash_report_csv_non_dict_entry_in_results() -> None:
    data = {
        "algorithm": "md5",
        "salt": False,
        "pepper": False,
        "iterations": None,
        "results": ["not a dict", {"password": "pwd", "hash": "abc", "algorithm": "md5", "salt": False, "pepper": False, "iterations": None}],
    }
    output = format_hash_report_csv(data)
    lines = output.strip().split("\n")
    assert len(lines) == 2  # header + 1 valid row
    assert "pwd" in lines[1]
    assert "abc" in lines[1]


def test_format_check_report_csv_non_dict_data() -> None:
    output = format_check_report_csv(cast(Any, None))
    lines = output.strip().split("\n")
    assert lines[0] == "password,digest,algorithm,salt,pepper,iterations,computed,match,error"
    assert len(lines) == 1  # only header


# ---------------------------------------------------------------------------
# Remaining error paths (unsupported algorithms / edge cases)
# ---------------------------------------------------------------------------


def test_compute_hash_unsupported_algorithm_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported algorithm"):
        _compute_hash("password", "ripemd160")


def test_compute_password_hash_salt_and_pepper_unsupported_algorithm_raises() -> None:
    with pytest.raises(ValueError, match="does not support HMAC"):
        _compute_password_hash("password", "ntlm", salt="saltvalue", pepper="pepper")


def test_infer_algorithm_empty_digest() -> None:
    assert _infer_algorithm("") is None


def test_infer_algorithm_whitespace_only_digest() -> None:
    assert _infer_algorithm("   ") is None


def test_infer_algorithm_rejects_non_hex_digests() -> None:
    for length in (32, 40, 64, 128):
        assert _infer_algorithm("z" * length) is None


def test_infer_algorithm_rejects_digest_with_inner_whitespace() -> None:
    assert _infer_algorithm("5f4dcc3b5aa765d61d8327e b882cf99") is None


def test_infer_algorithm_rejects_underscored_digest() -> None:
    # ``int(..., 16)`` accepts underscores; the hex check must not.
    assert _infer_algorithm("1_" * 16) is None


def test_infer_algorithm_accepts_uppercase_hex() -> None:
    assert _infer_algorithm("A" * 32) == "md5"
    assert _infer_algorithm("A" * 40) == "sha1"
    assert _infer_algorithm("A" * 64) == "sha256"
    assert _infer_algorithm("A" * 128) == "sha512"


def test_infer_algorithm_accepts_surrounding_whitespace() -> None:
    assert _infer_algorithm("  " + "a" * 32 + "\n") == "md5"


def test_infer_algorithm_multiple_matches_without_md5(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ethscan.hash

    # Two distinct keys share a length and neither is md5, so the
    # "prefer md5" branch is skipped and matches[0] is returned.
    monkeypatch.setattr(ethscan.hash, "_DIGEST_LENGTHS", {"foo": 8, "bar": 8})
    assert _infer_algorithm("aabbccdd") == "foo"


# ---------------------------------------------------------------------------
# Candidate algorithm enumeration
# ---------------------------------------------------------------------------


def test_candidate_algorithms_empty_digest() -> None:
    assert _candidate_algorithms("") == []
    assert _candidate_algorithms("   ") == []


def test_candidate_algorithms_rejects_non_hex_digests() -> None:
    for length in (32, 40, 64, 128):
        assert _candidate_algorithms("z" * length) == []


def test_candidate_algorithms_known_length_returns_candidates() -> None:
    assert _candidate_algorithms("a" * 32) == ["md5", "ntlm", "md4"]
    assert _candidate_algorithms("a" * 40) == ["sha1"]
    assert _candidate_algorithms("a" * 64) == [
        "sha256",
        "sha3_256",
        "blake2s",
    ]
    assert _candidate_algorithms("a" * 128) == [
        "sha512",
        "sha3_512",
        "blake2b",
    ]


def test_candidate_algorithms_unknown_length_returns_empty() -> None:
    assert _candidate_algorithms("a" * 33) == []
    assert _candidate_algorithms("a" * 100) == []
