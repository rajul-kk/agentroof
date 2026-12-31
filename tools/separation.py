"""What each Python file of a repo is for, and whether it is well separated: python separation.py <repo> [--all] (README.md)."""
import ast
import sys
import time
from collections import Counter
from pathlib import Path

import codegraph
from boundaries import components, graph_of

SHARED, LONG, BIG = 3, 500, 100          # users that make a module shared; lines of a long file, and of a big function or class


def files(repo, r=None):
    """One row per file: its role, one-line description, size, links and what is worth a look. `r`: a codegraph.analyse result."""
    top = codegraph.top_of(repo)
    r = r or codegraph.analyse_at(top)
    names = codegraph.py_files(top)
    edges = {"files": names, "edges": r["edges"]}
    graph, loops = graph_of(edges), {f: g for g in components(graph_of(edges, ("eager", "deferred"))) for f in g}
    users = Counter(d for f, ds in graph.items() if not codegraph.is_test(f) for d in ds)
    restless = Counter(v["imported"] for v in r["volatile"])
    partners = {}
    for h in r["hidden"]:
        if not (codegraph.is_test(h["a"]) or codegraph.is_test(h["b"])):
            partners.setdefault(h["a"], []).append(h["b"])
            partners.setdefault(h["b"], []).append(h["a"])
    out = []
    for f in names:
        try:
            text = (top / f).read_text(encoding="utf-8-sig")
            tree = ast.parse(text)
        except (OSError, SyntaxError, ValueError):
            continue                                                       # the scan already lists it under errors
        test, lines, notes = codegraph.is_test(f), len(text.splitlines()), []
        does = (ast.get_docstring(tree) or "").split("\n\n")[0].replace("\n", " ")
        role = "test" if test else "shared" if users[f] >= SHARED else "part" if users[f] else "entry"
        if not test:
            if f in loops:
                notes.append("in an import loop with " + ", ".join(x for x in loops[f] if x != f))
            if lines > LONG:
                notes.append(f"long: {lines} lines")
            size, name = max(((n.end_lineno - n.lineno + 1, n.name) for n in ast.walk(tree)
                              if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))), default=(0, ""))
            if size > BIG:
                notes.append(f"{name} is {size} lines")
            if role == "shared" and restless[f] >= SHARED:
                notes.append(f"shared, yet changes at least twice as often as {restless[f]} of its {users[f]} users")
            if f in partners:
                notes.append("keeps changing with " + ", ".join(partners[f]) + ", which it does not import")
            if not does and text.strip():
                notes.append("does not say what it is for")
        out.append({"file": f, "role": role, "does": does, "lines": lines, "uses": len(graph[f]), "users": users[f], "notes": notes})
    return out


def _imports(path, top, wrote=None):
    """The project files `path` imports as it loads; with `wrote`, only by import lines found in that text."""
    text = path.read_text(encoding="utf-8-sig")
    lines, found = text.splitlines(), set()
    kept = wrote and {ln.strip() for ln in wrote.splitlines()}
    for node, phase in codegraph.statements(ast.parse(text)):
        if phase != "eager" or (wrote is not None and lines[node.lineno - 1].strip() not in kept):
            continue
        level = getattr(node, "level", 0)
        if level:
            bases = [path.parents[level - 1]]
        else:
            bases = [p for p in path.parents if p == top or top in p.parents] + [top / "src"]
        for alias in node.names:
            wanted = [alias.name] if isinstance(node, ast.Import) else [f"{node.module or ''}.{alias.name}".strip("."), node.module or ""]
            if not level and wanted[0].split(".")[0] in sys.stdlib_module_names:
                continue
            hits = (p for name in wanted for base in bases for stem in [base / name.replace(".", "/")]
                    for p in ((stem / "__init__.py",) if not name else (stem.with_name(stem.name + ".py"), stem / "__init__.py")) if p.is_file())
            if hit := next(hits, None):                                    # a submodule before the package that holds it
                found.add(hit)
    return found - {path}


def load_loop(path, wrote, seconds=3):
    """The files of an import loop at load time that import lines in `wrote` close through `path`, or None."""
    path, end = Path(path).resolve(), time.monotonic() + seconds
    top = next((p for p in path.parents if (p / ".git").exists()), None)
    if top is None or "import" not in wrote:
        return None
    trail = {f: [path, f] for f in sorted(_imports(path, top, wrote))}
    todo = list(trail)
    while todo and time.monotonic() < end:                                 # shortcut: silent past the limit; separation.py scans it all
        at = todo.pop(0)
        try:
            after = _imports(at, top)
        except (OSError, SyntaxError, ValueError):
            continue
        if path in after:
            return [p.relative_to(top).as_posix() for p in [*trail[at], path]]
        for f in sorted(after - set(trail)):
            trail[f] = [*trail[at], f]
            todo.append(f)
    return None


def main(argv):
    rows = files(argv[0])
    print(f"{len(rows)} files: " + ", ".join(f"{n} {k}" for k, n in Counter(r["role"] for r in rows).most_common()))
    for r in rows:
        if r["notes"] or "--all" in argv:
            print(f"\n{r['file']}  [{r['role']}, {r['lines']} lines, uses {r['uses']}, used by {r['users']}]\n  {r['does'][:200]}")
            for n in r["notes"]:
                print("  - " + n)


if __name__ == "__main__":
    main(sys.argv[1:])
