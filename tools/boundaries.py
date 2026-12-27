"""An import scan as a graph, and the groups of files that import each other in a loop."""


def graph_of(report, phases=("eager", "deferred", "type")):
    graph = {f: set() for f in report["files"]}
    for src, dst, phase, _ in report["edges"]:
        if phase in phases:
            graph[src].add(dst)
            graph.setdefault(dst, set())
    return graph


def components(graph):
    """Nontrivial strongly connected components, using two depth-first passes."""
    reverse = {f: set() for f in graph}
    for src, deps in graph.items():
        for dst in deps:
            reverse[dst].add(src)

    def visit(node, edges, order):
        if node not in seen:
            seen.add(node)
            for other in edges[node]:
                visit(other, edges, order)
            order.append(node)

    seen, order = set(), []
    for node in graph:
        visit(node, graph, order)
    seen.clear()
    for node in reversed(order):
        group = []
        visit(node, reverse, group)
        if len(group) > 1:
            yield tuple(sorted(group))
