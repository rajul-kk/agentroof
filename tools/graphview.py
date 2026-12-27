"""Draws a Python repo's import graph as one SVG: all of it, one file with its neighbours, or what changed since a commit.

CLI: python graphview.py <repo> <out.html> [--file <path>] [--against <commit>]
"""
import argparse
from html import escape
from pathlib import Path

import codegraph
from boundaries import graph_of

MANY = 25                                   # boxes a reader can still follow; past it only a part is drawn
ROW = 7
STYLE = """.graph{font:12px var(--body,system-ui,sans-serif)}.graph text{fill:var(--ink,#16211d)}.graph .dir{fill:var(--dim,#52635b);font-size:11px}
.graph rect{fill:var(--panel,#fff);stroke:var(--dim,#52635b)}.graph .new rect{stroke:var(--go,#0d704d);stroke-width:2}
.graph .gone rect{stroke:var(--stop,#b93423);stroke-dasharray:4 3}.graph .here rect{stroke:var(--work,#935600);stroke-width:2.5}
.graph path{fill:none;stroke:var(--dim,#52635b);opacity:.6}.graph path.new{stroke:var(--go,#0d704d);opacity:1;stroke-width:2}
.graph path.gone{stroke:var(--stop,#b93423);opacity:1;stroke-dasharray:4 3}.graph path.cycle{stroke:var(--stop,#b93423);opacity:1;stroke-width:2.5}
.graph a{cursor:pointer}.graph marker path{fill:context-stroke;stroke:none;opacity:1}"""


def reach(graph, start):
    """Files `start` imports, directly or through others."""
    seen, stack = set(), list(graph.get(start, ()))
    while stack:
        f = stack.pop()
        if f not in seen:
            seen.add(f)
            stack += graph.get(f, ())
    return seen


def choose(now, old, file=None):
    """(files to draw, a sentence on what was left out). `old` is None when nothing is compared."""
    graph = {f: now.get(f, set()) | (old or {}).get(f, set()) for f in {*now, *(old or {})}}
    near = lambda some: {*some, *(d for f in some for d in graph[f]), *(f for f, ds in graph.items() if ds & some)}  # noqa: E731
    if file:
        if file not in graph:
            raise ValueError(f"no Python file {file}")
        return near({file}), f"{file}, what it imports (below) and what imports it (above)."
    if old is not None:
        moved = {f for f in graph if (f in now) != (f in old) or now.get(f) != old.get(f)}
        if not moved:
            return set(), "No file or import was added or removed."
        if len(graph) > MANY:
            return near(moved), f"{len(moved)} files with a new or removed import, and their neighbours."
        return set(graph), ""
    code = {f for f in graph if not codegraph.is_test(f)}
    if len(code) > MANY:
        return set(), f"{len(code)} files are too many to draw at once: pick a file or compare with a commit."
    return code, f"{len(graph) - len(code)} test files left out." if len(code) < len(graph) else ""


def layers(files, graph):
    """Rows of files, importers above what they import; files in a cycle count as one step."""
    far = {f: reach(graph, f) for f in files}
    depth = {}

    def level(f):
        if f not in depth:
            ups = [g for g in files if f in far[g] and g not in far[f] and g != f]
            depth[f] = 1 + max(map(level, ups), default=-1)
        return depth[f]
    rows = [sorted(f for f in files if level(f) == n) for n in range(max(map(level, files), default=-1) + 1)]
    place = {}
    for i, row in enumerate(rows):          # each file near the middle of what imports it, so fewer lines cross
        def middle(f):
            ups = [place[g] for g in files if f in graph.get(g, ()) and g in place]
            return sum(ups) / len(ups) if ups else 0.5
        rows[i] = sorted(row, key=lambda f: (middle(f), f))
        place |= {f: (n + 0.5) / len(row) for n, f in enumerate(rows[i])}
    return [row[i:i + ROW] for row in rows for i in range(0, len(row), ROW)]


def svg(files, now, old=None, file=None):
    """The chosen files as boxes and the imports between them as arrows."""
    both = {f: {d for d in now.get(f, set()) | (old or {}).get(f, set()) if d in files and (not file or file in (f, d))} for f in files}
    rows = layers(files, both)
    wide = {f: max(70, 14 + 7 * max(len(Path(f).name), len(Path(f).parent.name))) for f in files}
    full = max(sum(wide[f] + 26 for f in r) for r in rows)
    at = {}
    for y, row in enumerate(rows):
        x = (full - sum(wide[f] + 26 for f in row)) / 2 + 13
        for f in row:
            at[f] = (x, 14 + y * 92)
            x += wide[f] + 26
    out = []
    for a in sorted(both):
        for b in sorted(both[a]):
            kind = ("gone" if b not in now.get(a, ()) else "cycle" if a in reach(now, b)
                    else "new" if old is not None and b not in old.get(a, ()) else "same")
            (x, y), (u, v) = at[a], at[b]
            x, u = x + wide[a] / 2, u + wide[b] / 2
            lean = max(-0.3, min(0.3, (u - x) / 300))       # arrows to different files leave and arrive apart
            side = 0 if a not in both[b] else 8 if a < b else -8    # two files importing each other: two lines, not one
            x, u = x + lean * wide[a] + side, u - lean * wide[b] + side
            if v > y:
                past = [at[f][0] + wide[f] - line for f in files if y < at[f][1] < v
                        for line in [x + (u - x) * (at[f][1] - y) / (v - y)] if at[f][0] - 6 < line < at[f][0] + wide[f] + 6]
                bow = (max(past) + 14) / 0.75 if past else 0           # round the boxes in between; a curve reaches 3/4 of its bend
                full = max(full, x + bow, u + bow)
                d = f"M{x:.0f} {y + 40} C{x + bow:.0f} {y + 70} {u + bow:.0f} {v - 34} {u:.0f} {v - 3}"
            else:                           # sideways or up, inside a cycle: round the outside of both boxes
                d = f"M{x:.0f} {y} C{x:.0f} {y - 24} {u:.0f} {v + 66} {u:.0f} {v + 43}" if v < y else \
                    f"M{x:.0f} {y + 40} C{x:.0f} {y + 64} {u:.0f} {v + 64} {u:.0f} {v + 43}"
            out.append(f'<path class="{kind}" d="{d}" marker-end="url(#tip)"><title>{escape(a)} imports {escape(b)}</title></path>')
    for f in sorted(files):
        x, y = at[f]
        kind = "here" if f == file else "gone" if f not in now else "new" if old is not None and f not in old else "same"
        mid = x + wide[f] / 2
        out.append(f'<a class="{kind}" data-file="{escape(f)}" tabindex="0" role="button" aria-label="{escape(f)}"><title>{escape(f)}</title>'
                   f'<rect x="{x:.0f}" y="{y}" width="{wide[f]}" height="40" rx="6"/>'
                   f'<text x="{mid:.0f}" y="{y + 17}" text-anchor="middle">{escape(Path(f).name)}</text>'
                   f'<text class="dir" x="{mid:.0f}" y="{y + 32}" text-anchor="middle">{escape(Path(f).parent.name)}</text></a>')
    high = 92 * len(rows) - 24
    return (f'<svg class="graph" xmlns="http://www.w3.org/2000/svg" width="{full:.0f}" height="{high}" viewBox="0 0 {full:.0f} {high}" role="group" '
            f'aria-label="Import graph, {len(files)} files"><defs><marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" '
            f'markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8z"/></marker></defs>{"".join(out)}</svg>')


def draw(repo, file=None, against=None):
    """{svg, note, files}: the working tree's graph; with `against`, what changed since that commit."""
    with codegraph.checkout(repo) as tree:
        found = codegraph.scan(tree)
    now, file = graph_of(found), Path(file).as_posix() if file else None
    old = None
    if against:
        with codegraph.checkout(repo, codegraph.commit(repo, against)) as tree:
            old = graph_of(codegraph.scan(tree))
    files, note = choose(now, old, file)
    if broken := sorted({e.split(": ")[0] for e in found["errors"]} & now.keys()):
        note = f"{note} Could not be read, so their imports are missing: {', '.join(broken)}.".strip()
    return {"svg": svg(files, now, old, file) if files else "", "note": note, "files": sorted(now)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("repo")
    ap.add_argument("out")
    ap.add_argument("--file")
    ap.add_argument("--against")
    a = ap.parse_args(argv)
    got = draw(a.repo, a.file, a.against)
    Path(a.out).write_text(f'<!doctype html><meta charset="utf-8"><title>Import graph</title><style>{STYLE}</style><p>{escape(got["note"])}</p>{got["svg"]}',
                           encoding="utf-8")
    print(got["note"] or a.out)


if __name__ == "__main__":
    main()
