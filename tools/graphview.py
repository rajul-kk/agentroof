"""Chooses what to show of a Python repo's import graph: its modules, inside one of them, one file, or what changed since a commit.

graph.js draws the result with ELK (elk.bundled.js), here and in the dashboard.

CLI: python graphview.py <repo> <out.html> [--at <module, folder or file>] [--against <commit>]
     python graphview.py <repo> --check        (exit 1 when modules import each other in a loop, or a file can't be read)
"""
import argparse
import json
from collections import Counter
from fnmatch import fnmatchcase
from functools import lru_cache
from html import escape
from pathlib import Path

import codegraph
from boundaries import components, graph_of

MANY = 25                                   # boxes a reader can still follow
HERE = Path(__file__).resolve().parent
STYLE = """.graph{font:12px var(--body,system-ui,sans-serif)}.graph text{fill:var(--ink,#16211d)}.graph .sub{fill:var(--dim,#52635b);font-size:11px}
.graph rect{fill:var(--panel,#fff);stroke:var(--dim,#52635b)}.graph .new rect{stroke:var(--go,#0d704d);stroke-width:2}
.graph .gone rect{stroke:var(--stop,#b93423);stroke-dasharray:4 3}.graph .here rect{stroke:var(--work,#935600);stroke-width:2.5}
.graph path{fill:none;stroke:var(--dim,#52635b);stroke-width:1.2}.graph path.new{stroke:var(--go,#0d704d);stroke-width:2}
.graph path.gone{stroke:var(--stop,#b93423);stroke-dasharray:4 3}.graph path.loop{stroke:var(--stop,#b93423);stroke-width:1.6}
.graph marker path{fill:context-stroke;stroke:none}"""


@lru_cache(maxsize=8)
def _scan(top, ref, _stamp):
    with codegraph.checkout(top, ref) as tree:
        return codegraph.scan(tree)


def scan(repo, ref=None):
    """The imports at commit `ref` or of the working tree, read again only when a file changed: a large repo takes seconds."""
    top = codegraph.top_of(repo)
    return _scan(top, ref, None if ref else codegraph.stamp(top))


def unread(found):
    """Files that did not parse."""
    return sorted({e.split(": ")[0] for e in found["errors"]} & graph_of(found).keys())


def modules(repo):
    """{name: [path patterns]} from the project's graph.json; without one, folders are the modules."""
    try:
        named = json.loads((codegraph.top_of(repo) / "graph.json").read_text(encoding="utf-8-sig"))["modules"]
        if all(isinstance(k, str) and isinstance(v, list) and all(isinstance(p, str) for p in v) for k, v in named.items()):
            return named
    except FileNotFoundError:
        return {}
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    raise ValueError('graph.json must hold {"modules": {name: [path patterns]}}')


def folded(files, named, inside=""):
    """{file: the box that holds it}: a named module, else the folder or file one step down from `inside`."""
    def box(f):
        name = None if inside else next((n for n, ps in named.items() if any(fnmatchcase(f, p) for p in ps)), None)
        return name or inside + f[len(inside):].split("/")[0]
    boxes = {f: box(f) for f in files if f.startswith(inside)}
    only = set(boxes.values())
    if len(only) == 1 and not only & {*files, *named}:      # a single folder says nothing: open it
        return folded(files, named, only.pop() + "/")
    return boxes


def fold(graph, box):
    """The graph between boxes, and how many imports each link stands for."""
    n = Counter((box[a], box[b]) for a, ds in graph.items() for b in ds if a in box and b in box and box[a] != box[b])
    return {k: {b for a, b in n if a == k} for f, k in box.items() if f in graph}, n


def reach(graph, start):
    """What `start` imports, directly or through others."""
    seen, stack = set(), list(graph.get(start, ()))
    while stack:
        f = stack.pop()
        if f not in seen:
            seen.add(f)
            stack += graph.get(f, ())
    return seen


def choose(now, old, named, at):
    """({file: box}, whether to keep only links of `at`, a sentence on what is shown)."""
    graph = {f: now.get(f, set()) | (old or {}).get(f, set()) for f in {*now, *(old or {})}}
    code = {f for f in graph if not codegraph.is_test(f)}

    def rest(files, note=""):
        n = sum(codegraph.is_test(f) for f in files)
        return f"{note} {n} test file{'s' * (n > 1)} left out.".strip() if n else note

    def near(some):
        return {f: f for f in {*some, *(d for f in some for d in graph[f]), *(f for f, ds in graph.items() if ds & some)}}
    if at in graph:
        return near({at}), True, f"{at}: what imports it on the left, what it imports on the right."
    if at in named:
        mine = [f for f, m in folded(graph, named).items() if m == at]
        return {f: f for f in code.intersection(mine)}, False, rest(mine, f"The files of {at}.")
    if at:
        inside = at.rstrip("/") + "/"
        whole = {f for f in graph if f.startswith(inside)}
        if not whole:
            raise ValueError(f"no module, folder or Python file {at}")
        mine = {f for f, m in folded(graph, named).items() if m == at} or whole       # the box of that name holds no other module's files
        note = f"Inside {at}." if mine == whole else f"Inside {at}, without the files of other modules."
        return folded(code & mine, {}, inside), False, rest(mine, note)
    if old is not None:
        moved = {f for f in graph if (f in now) != (f in old) or now.get(f) != old.get(f)}
        if not moved:
            return {}, False, "No file or import was added or removed."
        if len(graph) > MANY:
            return near(moved), False, f"{len(moved)} files with a new or removed import, and their neighbours."
        return {f: f for f in graph}, False, ""
    if named or len(code) > MANY:
        empty = [m for m, ps in named.items() if not any(fnmatchcase(f, p) for f in graph for p in ps)]
        return folded(code, named), False, rest(graph, f"No files for {', '.join(empty)} in graph.json." if empty else "")
    return {f: f for f in code}, False, rest(graph)


def view(repo, at=None, against=None):
    """What graph.js draws: boxes, links and a note, plus every place `at` can name."""
    found = scan(repo)
    now, old, named, errors = graph_of(found), None, modules(repo), unread(found)
    if against:
        before = scan(repo, codegraph.commit(repo, against))
        old = graph_of(before)
        errors += [f"{f} at {against}" for f in unread(before)]
    at = at if not at or at in named else Path(at).as_posix()
    box, only, note = choose(now, old, named, at)
    if not box:
        note = note or "No Python files to show."
    elif len({*box.values()}) > MANY and not only and not (against and not at):
        box, note = {}, f"{len({*box.values()})} boxes are too many to follow: name a folder or file, or compare with a commit."
    elif against and any(f != b for f, b in box.items()):
        note += " A folder's box doesn't show changes inside it."
    (new, n), (was, m) = fold(now, box), fold(old or {}, box)
    whole = now if all(f == b for f, b in box.items()) else new
    held = Counter(b for f, b in box.items() if f in now)
    boxes, links, names = [], [], sorted({*box.values()})
    for b in names:
        file = b in now or b in (old or {})
        kind = "here" if b == at else "gone" if b not in new else "new" if old is not None and b not in was else "same"
        boxes.append({"id": b, "name": b if b in named else Path(b).name, "kind": kind,
                      "sub": Path(b).parent.name if file else f"{held[b]} file{'s' * (held[b] != 1)}"})
        after = reach(whole, b)
        for a in names:
            if (n[a, b] or m[a, b]) and (not only or at in (a, b)):
                kind = "gone" if not n[a, b] else "loop" if a in after else "new" if old is not None and not m[a, b] else "same"
                links.append({"from": a, "to": b, "kind": kind, "n": n[a, b] or m[a, b]})
    if errors:
        note = f"{note} Could not be read, so their imports are missing: {', '.join(errors)}.".strip()
    folders = {p.as_posix() for f in now if not codegraph.is_test(f) for p in Path(f).parents} - {"."}
    return {"boxes": boxes, "links": links, "note": note, "across": only, "places": [*named, *sorted(folders), *sorted(now)]}


def check(repo):
    """One line for each group of modules that import each other in a loop, and for files that hide their imports."""
    found = scan(repo)
    now = graph_of(found)
    code = {f for f in now if not codegraph.is_test(f)}
    between = fold(now, folded(code, modules(repo)))[0]
    return [f"could not be read: {f}" for f in unread(found) if f in code] + sorted(f"loop: {', '.join(x)}" for x in components(between))


def page(got):
    """One HTML file that draws `got` with no other file and no network."""
    code = "".join(f"<script>{(HERE / f).read_text(encoding='utf-8')}</script>" for f in ("elk.bundled.js", "graph.js"))
    data = json.dumps(got).replace("<", "\\u003c")
    return (f'<!doctype html><meta charset="utf-8"><title>Import graph</title><style>{STYLE}</style><p>{escape(got["note"])}</p><div id="graph"></div>'
            f'{code}<script>graphSvg({data}).then(s=>{{document.getElementById("graph").innerHTML=s;}});</script>')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--at")
    ap.add_argument("--against")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.check:
        raise SystemExit("\n".join(check(a.repo)) or 0)
    if not a.out:
        ap.error("name the HTML file to write, or use --check")
    try:
        got = view(a.repo, a.at, a.against)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    Path(a.out).write_text(page(got), encoding="utf-8")
    print(got["note"] or a.out)


if __name__ == "__main__":
    main()
