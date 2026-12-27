"""Import scans: roots, packages, partial scans, and how the core reaches the extensions."""
from pathlib import Path

import codegraph


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def test_script_scan_is_root_invariant():
    tools = Path(__file__).resolve().parent
    nested = codegraph.scan(tools.parent, [tools.name])
    flat = codegraph.scan(tools)
    assert not nested["errors"] and not flat["errors"]
    assert {(a.split("/", 1)[1], b.split("/", 1)[1], p, k) for a, b, p, k in nested["edges"]} == set(flat["edges"])
    assert ("slots.py", "dispatch.py", "deferred", "bare") in flat["edges"]
    assert ("dispatch.py", "slots.py", "eager", "bare") in flat["edges"]


def test_roots_packages_and_partial_scans(tmp_path):
    put(tmp_path / "src/lib/__init__.py", "")
    put(tmp_path / "src/lib/a.py", "from .b import value\nfrom .missing import value")
    put(tmp_path / "src/lib/b.py", "if TYPE_CHECKING:\n    import lib.a")
    put(tmp_path / "app.py", "import lib.a\nimport conflict")
    put(tmp_path / "src/conflict.py", "")
    put(tmp_path / "alt/conflict.py", "")
    put(tmp_path / "broken.py", "if :")
    r = codegraph.scan(tmp_path, roots=["src", "alt"])
    assert ("src/lib/a.py", "src/lib/b.py", "eager", "relative") in r["edges"]
    assert ("src/lib/b.py", "src/lib/a.py", "type", "package") in r["edges"]
    assert ("app.py", "src/lib/a.py", "eager", "package") in r["edges"]
    assert not codegraph.cycles(codegraph.graph_of(r, ["eager"]))
    assert r["unresolved"] == ["src/lib/a.py:2: .missing"]
    assert len(r["errors"]) == 2 and "ambiguous" in r["errors"][0] and "broken.py" in r["errors"][1]


def test_partial_scan_and_package_root(tmp_path):
    put(tmp_path / "src/lib/__init__.py", "HELPER = 1")
    put(tmp_path / "src/lib/a.py", "from . import HELPER\nfrom .b import x")
    put(tmp_path / "src/lib/b.py", "x = 1")
    put(tmp_path / "src/ns/item.py", "")
    put(tmp_path / "tests/t.py", "import lib.a\nfrom ns import item")
    partial = codegraph.scan(tmp_path, ["tests"], ["src/lib/.."])
    assert not partial["errors"] and not partial["unresolved"]
    assert codegraph.graph_of(partial)["tests/t.py"] == {"src/lib/a.py", "src/ns/item.py"}
    package = codegraph.scan(tmp_path / "src/lib")
    assert not package["errors"] and not package["unresolved"]
    assert codegraph.graph_of(package)["a.py"] == {"__init__.py", "b.py"}


def test_package_root_and_namespace_members(tmp_path):
    pkg = tmp_path / "pkg"
    put(pkg / "__init__.py", "")
    put(pkg / "pkg.py", "")
    put(pkg / "client.py", "import pkg")
    default = codegraph.scan(pkg)
    assert not default["errors"] and codegraph.graph_of(default)["client.py"] == {"__init__.py"}
    put(pkg / "src/ns/item.py", "")
    put(pkg / "client.py", "import pkg.src.ns.item\nfrom ns import item, missing\nfrom .src.ns import item, missing")
    explicit = codegraph.scan(pkg, roots=["src"])
    assert explicit["unresolved"] == ["client.py:1: pkg.src.ns.item", "client.py:2: ns.missing",
                                      "client.py:3: .src.ns.missing"]
    assert codegraph.graph_of(explicit)["client.py"] == {"src/ns/item.py"}


def test_core_imports_the_extensions_only_lazily():
    repo = Path(__file__).resolve().parents[1]
    roots = ["tools", *sorted(p.relative_to(repo).as_posix() for p in repo.glob("extensions/*/tools"))]
    if len(roots) == 1:
        return                                                       # a staged release holds the core only
    r = codegraph.scan(repo, roots, roots)
    into_ext = {(a, b, p) for a, b, p, _ in r["edges"] if a.startswith("tools/") and b.startswith("extensions/")}
    assert into_ext and all(p == "deferred" for _, _, p in into_ext), into_ext
