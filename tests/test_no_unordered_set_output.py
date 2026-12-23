"""Regression guard for deterministic output ordering.

``list(set(...))`` has no defined iteration order: it depends on the process
hash seed (``PYTHONHASHSEED``), so the same input could produce JSON/CSV with
different row orders in different processes. That was real in
``ethscan/ssh.py`` (fixed with ``dict.fromkeys`` over two ordered lists) and
this test prevents the pattern from coming back.

It parses every module under ``ethscan/`` and fails on:

* ``list(...)`` / ``tuple(...)`` wrapping a set, set comprehension, or
  ``set(...)`` call directly -- an unordered conversion;
* ``dict.fromkeys(...)`` wrapping a set/set comprehension/set() call --
  ``dict.fromkeys`` preserves the order of its input, and a set's order is
  hash-dependent, so this is just as unstable as ``list(set(...))``;
* an ordered container (list/dict comprehension or generator expression)
  whose source iterable is a set value, including ``list(x for x in s)``;
* a loop that iterates a set value and accumulates into an ordered container
  (``append``/``extend``/``insert``/subscript/``+=``), e.g.
  ``result = []; for x in s: result.append(x); return result``;
* returning a set/set comprehension/set() call, or returning a value built
  from one (directly or through an ordered conversion such as ``list(...)``),
  without wrapping it in ``sorted(...)``.

A second test applies only the direct conversion checks to the shipped
``oracle_verify_*.py`` scripts: several of them intentionally embed a bare
set as a hostile fixture value, which the return analysis above would
misclassify as serialized output.

The checks are AST-based and therefore version independent (the package
supports Python 3.10-3.14).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = REPO_ROOT / "ethscan"

_UNORDERED_CONTAINERS = {"list", "tuple"}


def _source_files() -> list[Path]:
    return sorted(SOURCE_DIR.rglob("*.py"))


def _is_set_expression(node: ast.AST) -> bool:
    if isinstance(node, (ast.Set, ast.SetComp)):
        return True
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "set"
    )


def _is_sorted_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "sorted"
    )


def _conversion_arg(node: ast.AST) -> ast.AST | None:
    """Return the first argument of list/tuple/dict.fromkeys, if any."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _UNORDERED_CONTAINERS
        and node.args
    ):
        return node.args[0]
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "fromkeys"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "dict"
        and node.args
    ):
        return node.args[0]
    return None


_EXPOSURE_SKIPPED = (ast.Compare, ast.BoolOp, ast.UnaryOp)


def _contains_unsorted_set(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    """True when ``node`` contains a set value not wrapped in ``sorted``.

    A set used only as an operand of a comparison, boolean, or unary
    expression does not escape as a value (``set(x) <= digits`` still yields
    a bool), so those are not violations.
    """
    for candidate in ast.walk(node):
        if not _is_set_expression(candidate):
            continue
        if any(
            _is_sorted_call(call) and _contains(call, candidate)
            for call in ast.walk(node)
        ):
            continue
        if isinstance(parents.get(candidate), _EXPOSURE_SKIPPED):
            continue
        return True
    return False


def _contains(container: ast.AST, target: ast.AST) -> bool:
    return any(item is target for item in ast.walk(container))


def _container_generators(node: ast.AST) -> list[ast.comprehension] | None:
    """The generators of an ordered container comprehension/generator, or
    None when ``node`` is not an ordered container built from an iterable."""
    if isinstance(node, (ast.ListComp, ast.DictComp, ast.GeneratorExp)):
        return node.generators
    return None


def _iter_is_unordered(
    node: ast.AST, entries: dict[str, list[tuple[int, ast.expr, bool]]], line: int
) -> bool:
    """True when iterating ``node`` consumes an unordered set value.

    A direct set expression is unordered, as is a name last bound (earlier
    in the function, before ``line``) to an unordered value.
    """
    if _is_set_expression(node):
        return True
    if isinstance(node, ast.Name):
        return _last_assignment(entries, node.id, line) is True
    return False


def _empty_ordered_literal(node: ast.AST) -> bool:
    """True for ``[]`` / ``()`` / ``{}`` / ``list()`` / ``tuple()`` / ``dict()``."""
    if isinstance(node, ast.List) and not node.elts:
        return True
    if isinstance(node, ast.Tuple) and not node.elts:
        return True
    if isinstance(node, ast.Dict) and not node.keys and not node.values:
        return True
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in {"list", "tuple", "dict"}
        and not node.args
        and not node.keywords
    ):
        return True
    return False


def _accumulated_ordered_names(
    fn: ast.AST, found: dict[str, list[tuple[int, ast.expr, bool]]]
) -> dict[str, int]:
    """Names assigned an empty ordered literal that a loop over an unordered
    set accumulates into, mapped to the earliest such loop line."""
    accum: dict[str, int] = {}
    for loop in ast.walk(fn):
        if not isinstance(loop, (ast.For, ast.AsyncFor)):
            continue
        if not _iter_is_unordered(loop.iter, found, loop.lineno):
            continue
        mutated: set[str] = set()
        for stmt in ast.walk(loop):
            if isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name):
                mutated.add(stmt.target.id)
            elif (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Call)
                and isinstance(stmt.value.func, ast.Attribute)
                and stmt.value.func.attr in {"append", "extend", "insert"}
                and isinstance(stmt.value.func.value, ast.Name)
            ):
                mutated.add(stmt.value.func.value.id)
            elif (
                isinstance(stmt, ast.Assign)
                and stmt.targets
                and isinstance(stmt.targets[0], ast.Subscript)
                and isinstance(stmt.targets[0].value, ast.Name)
            ):
                mutated.add(stmt.targets[0].value.id)
        for name in mutated:
            if name not in accum or loop.lineno < accum[name]:
                accum[name] = loop.lineno
    return accum


def _assignment_map(
    fn: ast.AST, parents: dict[ast.AST, ast.AST]
) -> dict[str, list[tuple[int, ast.expr, bool]]]:
    """Map bound names to (line, value, bound to an unordered value).

    A name is unordered when bound to a set expression, to an ordered
    container (list/dict comprehension or generator) whose source iterable
    is unordered, to an ordered conversion of an unordered value, or to an
    empty ordered literal that a later loop over an unordered set accumulates
    into.
    """
    found: dict[str, list[tuple[int, ast.expr, bool]]] = {}
    assignment_nodes = [
        node
        for node in ast.walk(fn)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        and (isinstance(node, ast.Assign) or node.value is not None)
    ]
    assignment_nodes.sort(key=lambda node: node.lineno)
    for node in assignment_nodes:
        if isinstance(node, ast.Assign):
            value = node.value
            target_list = list(node.targets)
        else:
            assert node.value is not None
            value = node.value
            target_list = [node.target]
        unordered = _contains_unsorted_set(value, parents)
        if not unordered:
            gens = _container_generators(value)
            if gens:
                for gen in gens:
                    if _iter_is_unordered(gen.iter, found, node.lineno):
                        unordered = True
                        break
        for target in target_list:
            if isinstance(target, ast.Name):
                found.setdefault(target.id, []).append(
                    (node.lineno, value, unordered)
                )
    # Mark empty ordered literals that a later unordered-set loop accumulates
    # into (e.g. ``result = []; for x in s: result.append(x)``).
    accumulators = _accumulated_ordered_names(fn, found)
    for name, loop_line in accumulators.items():
        entries = found.get(name)
        if not entries:
            continue
        for index, (line, value, unordered) in enumerate(entries):
            if unordered or line >= loop_line:
                continue
            if _empty_ordered_literal(value):
                entries[index] = (line, value, True)
    # Propagate through ordered conversions of already-unordered values, e.g.
    # ``ips = sorted(ips_set)`` is fine but ``values = list(ips_set)`` is not.
    changed = True
    while changed:
        changed = False
        for entries in found.values():
            for index, (line, value, unordered) in enumerate(entries):
                if unordered:
                    continue
                arg = _conversion_arg(value)
                if isinstance(arg, ast.Name):
                    prior = [
                        (entry_line, entry_unordered)
                        for entry_line, _, entry_unordered in found.get(arg.id, [])
                        if entry_line < line
                    ]
                    if prior and max(prior, key=lambda item: item[0])[1]:
                        entries[index] = (line, value, True)
                        changed = True
                        continue
                if arg is not None:
                    gens = _container_generators(arg)
                    if gens:
                        for gen in gens:
                            if _iter_is_unordered(gen.iter, found, line):
                                entries[index] = (line, value, True)
                                changed = True
                                break
    return found


def _last_assignment(
    entries: dict[str, list[tuple[int, ast.expr, bool]]], name: str, line: int
) -> bool | None:
    prior = [
        (entry_line, entry_unordered)
        for entry_line, _, entry_unordered in entries.get(name, [])
        if entry_line < line
    ]
    if not prior:
        return None
    return max(prior, key=lambda item: item[0])[1]


def _return_violations(
    fn: ast.FunctionDef | ast.AsyncFunctionDef,
    entries: dict[str, list[tuple[int, ast.expr, bool]]],
    parents: dict[ast.AST, ast.AST],
) -> list[str]:
    violations: list[str] = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Return) or node.value is None:
            continue
        problems: list[str] = []
        if _contains_unsorted_set(node.value, parents):
            problems.append("returns an unordered set expression")
        # Names inside sorted(...) are ordered, so ignore them when looking
        # for values that were last bound to an unordered set.
        ordered_names = {
            name.id
            for call in ast.walk(node.value)
            if _is_sorted_call(call)
            for name in ast.walk(call)
            if isinstance(name, ast.Name)
        }
        for name in {n.id for n in ast.walk(node.value) if isinstance(n, ast.Name)}:
            if name in ordered_names:
                continue
            unordered = _last_assignment(entries, name, node.lineno)
            if unordered:
                problems.append(f"returns {name!r}, last bound to an unordered value")
        if problems:
            violations.append(
                f"{fn.name} line {node.lineno}: " + "; ".join(problems)
            )
    return violations


def _direct_violations(path: Path, tree: ast.AST) -> list[str]:
    violations: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _UNORDERED_CONTAINERS
            and node.args
            and _is_set_expression(node.args[0])
        ):
            violations.append(
                f"{path.name} line {node.lineno}: "
                f"{node.func.id}({ast.unparse(node.args[0])[:80]})"
            )
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "fromkeys"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "dict"
            and node.args
            and _is_set_expression(node.args[0])
        ):
            violations.append(
                f"{path.name} line {node.lineno}: "
                f"dict.fromkeys({ast.unparse(node.args[0])[:80]})"
            )
    return violations


def _return_violations_for_file(path: Path, tree: ast.AST) -> list[str]:
    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            violations.extend(
                _return_violations(node, _assignment_map(node, parents), parents)
            )
    return violations


def _scan_file(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return _direct_violations(path, tree) + _return_violations_for_file(path, tree)


def _verifier_scripts() -> list[Path]:
    return sorted(REPO_ROOT.glob("oracle_verify_*.py"))


@pytest.mark.parametrize("path", _source_files(), ids=lambda p: p.name)
def test_no_unordered_set_in_output(path: Path) -> None:
    violations = _scan_file(path)
    assert not violations, (
        "Unordered set data could reach serialized output; wrap it in "
        "sorted(...) or build it from an ordered sequence:\n"
        + "\n".join(violations)
    )


@pytest.mark.parametrize("path", _verifier_scripts(), ids=lambda p: p.name)
def test_no_unordered_set_conversion_in_verifier_scripts(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    violations = _direct_violations(path, tree)
    assert not violations, (
        "Unordered set data could reach verifier output; build it from an "
        "ordered sequence or sorted(...):\n" + "\n".join(violations)
    )


# Synthetic snippets that reproduce the SSH hash-seed ordering defect through
# constructions the original guard did not catch: ordered containers or
# accumulators built by iterating an unordered set value.
_VIOLATION_SNIPPETS = [
    pytest.param(
        "for_loop_append",
        """
def f(items):
    s = set(items)
    result = []
    for x in s:
        result.append(x)
    return result
""",
        id="for_loop_append",
    ),
    pytest.param(
        "listcomp_assign_return",
        """
def f(items):
    s = set(items)
    result = [x for x in s]
    return result
""",
        id="listcomp_assign_return",
    ),
    pytest.param(
        "dictcomp_assign_return",
        """
def f(items):
    s = set(items)
    result = {x: x for x in s}
    return result
""",
        id="dictcomp_assign_return",
    ),
    pytest.param(
        "genexp_list",
        """
def f(items):
    s = set(items)
    result = list(x for x in s)
    return result
""",
        id="genexp_list",
    ),
    pytest.param(
        "list_set_direct",
        """
def f(items):
    return list(set(items))
""",
        id="list_set_direct",
    ),
]


# Benign constructions that must not be flagged: ordered output produced from
# an ordered source, sorted(...) wrapping, or a loop that does not build an
# ordered container from a set.
_SAFE_SNIPPETS = [
    pytest.param(
        "sorted_wrapper",
        """
def f(items):
    return sorted(set(items))
""",
        id="sorted_wrapper",
    ),
    pytest.param(
        "membership_loop_int",
        """
def f(items):
    s = set(items)
    n = 0
    for x in s:
        n += 1
    return n
""",
        id="membership_loop_int",
    ),
    pytest.param(
        "empty_list_no_loop",
        """
def f(items):
    result = []
    return result
""",
        id="empty_list_no_loop",
    ),
    pytest.param(
        "list_over_ordered_source",
        """
def f(items):
    result = [x for x in items]
    return result
""",
        id="list_over_ordered_source",
    ),
]


def _scan_source(source: str) -> list[str]:
    import tempfile
    from pathlib import Path

    path = Path(tempfile.mkstemp(suffix=".py")[1])
    try:
        path.write_text(source, encoding="utf-8")
        return _scan_file(path)
    finally:
        path.unlink()


@pytest.mark.parametrize("name,source", _VIOLATION_SNIPPETS)
def test_ordered_container_from_set_detected(name: str, source: str) -> None:
    violations = _scan_source(source)
    assert violations, (
        f"expected {name!r} to be flagged as an unordered-set output path "
        f"but no violation was reported"
    )


@pytest.mark.parametrize("name,source", _SAFE_SNIPPETS)
def test_ordered_container_from_set_safe(name: str, source: str) -> None:
    violations = _scan_source(source)
    assert not violations, (
        f"unexpected violation for safe snippet {name!r}:\n"
        + "\n".join(violations)
    )