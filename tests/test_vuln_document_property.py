"""Property tests locking the ``vuln`` document validators.

``_service_document`` / ``_tls_document`` / ``_certificate_document`` coerce a
hostile ``services`` / ``tls`` / ``ssl`` document (the JSON produced by the
``service`` / ``tls`` / ``ssl`` commands, or a hand-written file) into a
readable ``(document, reason)`` pair. ``run_vuln`` feeds each result into the
report formatters; a document that holds the wrong shape must never raise, and
the returned ``reason`` must name what could not be read so the report can say
which file was unusable.

The existing ``test_vuln*`` tests only reach these helpers indirectly through
``run_vuln`` with a handful of fixed documents, so a regression that let a
hostile shape raise (or that dropped the ``reason``/priority rules) would still
pass them. These tests use an *independent* from-scratch oracle (none of them
call the production helpers) plus a seeded hostile-shape fuzz and a never-raise
sweep over arbitrary objects.
"""

from __future__ import annotations

import copy
import random
from typing import Any

import pytest

from ethscan.vuln import (
    _certificate_document,
    _service_document,
    _tls_document,
)

_PROPERTY_SEED = 20261202


# ---------------------------------------------------------------------------
# Independent from-scratch oracles (never call the production helpers)
# ---------------------------------------------------------------------------


def _oracle_service_document(services: Any) -> tuple[dict[str, object] | None, str | None]:
    if services is None:
        return None, None
    if not isinstance(services, dict):
        return {"results": []}, "Service data is not a JSON object"
    results = services.get("results")
    if not isinstance(results, list):
        return {"results": []}, "Service data holds no 'results' list"
    entries = [entry for entry in results if isinstance(entry, dict)]
    if len(entries) != len(results):
        return {"results": entries}, "Service data holds entries that are not objects"
    return {"results": entries}, None


def _oracle_tls_document(tls_data: Any) -> tuple[dict[str, object] | None, str | None]:
    if tls_data is None:
        return None, None
    if not isinstance(tls_data, dict):
        return (
            {"supported_versions": [], "supported_ciphers": []},
            "TLS data is not a JSON object",
        )
    versions = tls_data.get("supported_versions")
    ciphers = tls_data.get("supported_ciphers")
    note = None
    if not isinstance(versions, list):
        versions = []
        note = "TLS data holds no 'supported_versions' list"
    if not isinstance(ciphers, list):
        ciphers = []
        if note is None:
            note = "TLS data holds no 'supported_ciphers' list"
    return {"supported_versions": versions, "supported_ciphers": ciphers}, note


def _oracle_certificate_document(
    certificate: Any,
) -> tuple[dict[str, object] | None, str | None]:
    if certificate is None:
        return None, None
    if not isinstance(certificate, dict):
        return {"cert": {}}, "Certificate data is not a JSON object"
    cert = certificate.get("cert")
    if not isinstance(cert, dict):
        return {"cert": {}}, "Certificate data holds no 'cert' object"
    return {"cert": cert}, None


# ---------------------------------------------------------------------------
# Spec vectors: service document
# ---------------------------------------------------------------------------

_SERVICE_SPEC_VECTORS: list[tuple[Any, tuple[dict[str, object] | None, str | None]]] = [
    (None, (None, None)),
    (1, ({"results": []}, "Service data is not a JSON object")),
    ("x", ({"results": []}, "Service data is not a JSON object")),
    ([], ({"results": []}, "Service data is not a JSON object")),
    ({}, ({"results": []}, "Service data holds no 'results' list")),
    ({"results": 5}, ({"results": []}, "Service data holds no 'results' list")),
    ({"results": ()}, ({"results": []}, "Service data holds no 'results' list")),
    ({"results": []}, ({"results": []}, None)),
    ({"results": [{"a": 1}]}, ({"results": [{"a": 1}]}, None)),
    (
        {"results": [{"a": 1}, {"b": 2}]},
        ({"results": [{"a": 1}, {"b": 2}]}, None),
    ),
    (
        {"results": [{"a": 1}, 5]},
        ({"results": [{"a": 1}]}, "Service data holds entries that are not objects"),
    ),
    (
        {"results": [5]},
        ({"results": []}, "Service data holds entries that are not objects"),
    ),
    (
        {"results": ["x", {"a": 1}]},
        ({"results": [{"a": 1}]}, "Service data holds entries that are not objects"),
    ),
    ({"results": [{"a": 1}], "other": 2}, ({"results": [{"a": 1}]}, None)),
]


@pytest.mark.parametrize(("value", "expected"), _SERVICE_SPEC_VECTORS)
def test_service_document_spec(value: Any, expected: tuple[dict[str, object] | None, str | None]) -> None:
    assert _service_document(value) == expected
    assert _service_document(value) == _oracle_service_document(value)


# ---------------------------------------------------------------------------
# Spec vectors: tls document
# ---------------------------------------------------------------------------

_TLS_SPEC_VECTORS: list[tuple[Any, tuple[dict[str, object] | None, str | None]]] = [
    (None, (None, None)),
    (
        1,
        (
            {"supported_versions": [], "supported_ciphers": []},
            "TLS data is not a JSON object",
        ),
    ),
    (
        {},
        (
            {"supported_versions": [], "supported_ciphers": []},
            "TLS data holds no 'supported_versions' list",
        ),
    ),
    (
        {"supported_versions": 5},
        (
            {"supported_versions": [], "supported_ciphers": []},
            "TLS data holds no 'supported_versions' list",
        ),
    ),
    (
        {"supported_ciphers": 5},
        (
            {"supported_versions": [], "supported_ciphers": []},
            "TLS data holds no 'supported_versions' list",
        ),
    ),
    (
        {"supported_versions": ["TLSv1.2"]},
        (
            {"supported_versions": ["TLSv1.2"], "supported_ciphers": []},
            "TLS data holds no 'supported_ciphers' list",
        ),
    ),
    (
        {"supported_ciphers": ["AES"]},
        (
            {"supported_versions": [], "supported_ciphers": ["AES"]},
            "TLS data holds no 'supported_versions' list",
        ),
    ),
    (
        {"supported_versions": ["TLSv1.2"], "supported_ciphers": ["AES"]},
        ({"supported_versions": ["TLSv1.2"], "supported_ciphers": ["AES"]}, None),
    ),
    (
        {"supported_versions": ["TLSv1.2"], "supported_ciphers": 5},
        (
            {"supported_versions": ["TLSv1.2"], "supported_ciphers": []},
            "TLS data holds no 'supported_ciphers' list",
        ),
    ),
    (
        {"supported_versions": 5, "supported_ciphers": ["AES"]},
        (
            {"supported_versions": [], "supported_ciphers": ["AES"]},
            "TLS data holds no 'supported_versions' list",
        ),
    ),
    (
        {"supported_versions": ["x"], "supported_ciphers": ["y"], "z": 1},
        ({"supported_versions": ["x"], "supported_ciphers": ["y"]}, None),
    ),
]


@pytest.mark.parametrize(("value", "expected"), _TLS_SPEC_VECTORS)
def test_tls_document_spec(value: Any, expected: tuple[dict[str, object] | None, str | None]) -> None:
    assert _tls_document(value) == expected
    assert _tls_document(value) == _oracle_tls_document(value)


# ---------------------------------------------------------------------------
# Spec vectors: certificate document
# ---------------------------------------------------------------------------

_CERT_SPEC_VECTORS: list[tuple[Any, tuple[dict[str, object] | None, str | None]]] = [
    (None, (None, None)),
    (1, ({"cert": {}}, "Certificate data is not a JSON object")),
    ("x", ({"cert": {}}, "Certificate data is not a JSON object")),
    ({}, ({"cert": {}}, "Certificate data holds no 'cert' object")),
    ({"cert": 5}, ({"cert": {}}, "Certificate data holds no 'cert' object")),
    ({"cert": []}, ({"cert": {}}, "Certificate data holds no 'cert' object")),
    ({"cert": {}}, ({"cert": {}}, None)),
    ({"cert": {"subject": "x"}}, ({"cert": {"subject": "x"}}, None)),
    ({"cert": {"a": 1}, "other": 2}, ({"cert": {"a": 1}}, None)),
]


@pytest.mark.parametrize(("value", "expected"), _CERT_SPEC_VECTORS)
def test_certificate_document_spec(value: Any, expected: tuple[dict[str, object] | None, str | None]) -> None:
    assert _certificate_document(value) == expected
    assert _certificate_document(value) == _oracle_certificate_document(value)


# ---------------------------------------------------------------------------
# Return-shape guarantees
# ---------------------------------------------------------------------------


def test_documents_return_pair_shape() -> None:
    samples: list[Any] = [None, 1, "x", [], {}, {"results": []}, {"cert": {}}]
    for value in samples:
        for helper in (_service_document, _tls_document, _certificate_document):
            result = helper(value)
            assert type(result) is tuple
            assert len(result) == 2
            document, reason = result
            assert document is None or type(document) is dict
            assert reason is None or type(reason) is str


def test_documents_none_in_none_out() -> None:
    for helper in (_service_document, _tls_document, _certificate_document):
        assert helper(None) == (None, None)


def test_documents_do_not_mutate_input() -> None:
    samples: list[Any] = [
        {"results": [{"a": 1}, 5]},
        {"supported_versions": ["TLSv1.2"], "supported_ciphers": 5},
        {"cert": {"subject": "x"}},
        {"results": []},
        {},
    ]
    for helper in (_service_document, _tls_document, _certificate_document):
        for value in samples:
            snapshot = copy.deepcopy(value)
            helper(value)
            assert value == snapshot


def test_documents_are_document_idempotent() -> None:
    # Re-feeding a returned document yields the same document (the reason may
    # normalise to None, but the readable document is a fixed point).
    samples: list[Any] = [
        None,
        1,
        "x",
        {},
        {"results": [{"a": 1}, 5]},
        {"results": []},
        {"supported_versions": ["TLSv1.2"], "supported_ciphers": 5},
        {"supported_versions": 5, "supported_ciphers": ["AES"]},
        {"cert": {"subject": "x"}},
        {"cert": []},
    ]
    for helper in (_service_document, _tls_document, _certificate_document):
        for value in samples:
            document, _ = helper(value)
            if document is None:
                continue
            again, _ = helper(document)
            assert again == document


# ---------------------------------------------------------------------------
# Seeded fuzz: production must agree with the independent oracle
# ---------------------------------------------------------------------------

_HOSTILE_SHAPES: list[Any] = [
    None,
    True,
    False,
    0,
    1,
    -1,
    2**32,
    3.5,
    float("nan"),
    float("inf"),
    "",
    "results",
    b"bytes",
    (),
    (1, "a"),
    [],
    ["a", 1, None],
    {},
    {"a": 1},
    set(),
    {"x"},
    object(),
]


def _random_document(rng: random.Random) -> dict[str, Any]:
    """Build a random dict whose well-known keys hold hostile values."""
    doc: dict[str, Any] = {}
    for key in ("results", "supported_versions", "supported_ciphers", "cert"):
        if rng.random() < 0.6:
            choice = rng.randint(0, 5)
            if choice == 0:
                doc[key] = rng.choice(_HOSTILE_SHAPES)
            elif choice == 1:
                doc[key] = [
                    rng.choice(_HOSTILE_SHAPES) for _ in range(rng.randint(0, 3))
                ]
            elif choice == 2:
                doc[key] = [
                    {"k": rng.randint(0, 9)} for _ in range(rng.randint(0, 3))
                ]
            elif choice == 3:
                doc[key] = rng.randint(-(2**40), 2**40)
            elif choice == 4:
                doc[key] = rng.choice(["TLSv1.2", "AES", "x"])
            else:
                doc[key] = tuple(rng.randint(0, 9) for _ in range(rng.randint(0, 3)))
    if rng.random() < 0.3:
        doc["extra"] = rng.choice(_HOSTILE_SHAPES)
    return doc


def test_documents_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        roll = rng.random()
        if roll < 0.4:
            value: Any = _random_document(rng)
        else:
            value = rng.choice(_HOSTILE_SHAPES)
        assert _service_document(value) == _oracle_service_document(value)
        assert _tls_document(value) == _oracle_tls_document(value)
        assert _certificate_document(value) == _oracle_certificate_document(value)


def test_documents_never_raise_on_arbitrary_objects() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(3000):
        value = (
            rng.choice(_HOSTILE_SHAPES)
            if rng.random() < 0.5
            else _random_document(rng)
        )
        for helper in (_service_document, _tls_document, _certificate_document):
            document, reason = helper(value)
            assert document is None or type(document) is dict
            assert reason is None or type(reason) is str
            # The report only reads ``document`` when ``reason`` is None.
            if reason is None and document is not None:
                assert isinstance(document, dict)