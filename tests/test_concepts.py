"""The concept check: every type and view of the code has one home in docs/concepts.md."""

import ast
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parents[1]
CONCEPTS = (ROOT / "docs" / "concepts.md").read_text(encoding="utf-8")
TREES = [ast.parse(path.read_text(encoding="utf-8")) for path in (ROOT / "src").rglob("*.py")]
VIEWS = re.compile(r"(?im)^create (?:or replace )?view (\w+)")
# A home line with its indented continuation, and the third cell of a row of three cells.
HOMES = re.findall(r"(?m)^- home: (.*(?:\n  .*)*)", CONCEPTS) + re.findall(
    r"(?m)^\|[^|\n]*\|[^|\n]*\|([^|\n]*)\|$", CONCEPTS
)
NAMED = [re.findall(r"`([^`]+)`", home) for home in HOMES]
OPERATIONS = re.findall(
    r"(?m)^  - `([\w.]+)`", "".join(re.findall(r"(?m)^- operations:\n((?:  .*\n)*)", CONCEPTS))
)


def types_and_views() -> list[str]:
    """Each class, type alias and view that the code defines, once per definition."""
    names = [
        node.name if isinstance(node, ast.ClassDef) else ast.unparse(node.name)
        for tree in TREES
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef | ast.TypeAlias)
    ] + [
        ast.unparse(node.target)
        for tree in TREES
        for node in ast.walk(tree)
        if isinstance(node, ast.AnnAssign) and ast.unparse(node.annotation).endswith("TypeAlias")
    ]
    for path in (ROOT / "src").rglob("*.sql"):
        names += VIEWS.findall(path.read_text(encoding="utf-8"))
    return names


def test_every_type_and_view_has_one_home() -> None:
    """Each class, type alias and view is named by the home of exactly one entry."""
    homes = Counter(name for names in NAMED for name in set(names))
    assert [name for name in types_and_views() if homes[name] != 1] == []


def test_every_home_names_what_exists() -> None:
    """A home names only types and views that the code defines."""
    defined = set(types_and_views())
    assert [name for names in NAMED for name in names if name not in defined] == []


def test_no_name_defined_twice() -> None:
    """No class, type alias or view is defined twice."""
    assert [name for name, count in Counter(types_and_views()).items() if count > 1] == []


def test_operations_name_functions() -> None:
    """Each operations item names a function of a module, or a method of a type."""
    functions = {
        node.name for tree in TREES for node in tree.body if isinstance(node, ast.FunctionDef)
    }
    functions |= {
        f"{node.name}.{method.name}"
        for tree in TREES
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        for method in node.body
        if isinstance(method, ast.FunctionDef)
    }
    assert [item for item in OPERATIONS if item not in functions] == []
