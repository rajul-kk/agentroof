"""Compare allowed imports and eager cycles in two static scans without enforcing policy."""
import fnmatch
from datetime import date

from boundaries import components, graph_of


def violations(scan, allowed):
    for src, dst, phase, _ in scan["edges"]:
        for pattern, targets in allowed.items():
            if fnmatch.fnmatchcase(src, pattern) and not any(fnmatch.fnmatchcase(dst, t) for t in targets):
                yield src, dst, phase


def compare(base, candidate, policy, today=None):
    today = today or date.today()
    allowed = policy.get("allowed", {})
    exceptions = policy.get("exceptions", [])
    if not isinstance(allowed, dict) or not isinstance(exceptions, list) or set(policy) - {"allowed", "exceptions"}:
        raise ValueError("expected allowed mapping and exceptions list")
    for targets in allowed.values():
        if not isinstance(targets, list) or not all(isinstance(t, str) and t for t in targets):
            raise ValueError("expected a list of target patterns")
    waivers = {}
    for row in exceptions:
        if not isinstance(row, dict) or set(row) != {"source", "target", "phase", "until", "reason"} or not all(
                isinstance(x, str) and x.strip() for x in row.values()):
            raise ValueError("expected source, target, phase, until and reason")
        edge = row["source"], row["target"], row["phase"]
        if edge in waivers or row["phase"] not in {"eager", "deferred", "type"}:
            raise ValueError(f"duplicate or invalid exception: {edge}")
        waivers[edge] = date.fromisoformat(row["until"])
    before, after = (set(violations(s, allowed)) for s in (base, candidate))
    old, new = (set(components(graph_of(s, ("eager",)))) for s in (base, candidate))
    waived = {edge for edge in after if edge in waivers and today < waivers[edge]}
    return dict(new=sorted(after - before - waived), inherited=sorted((after & before) - waived),
                resolved=sorted(before - after), waived=sorted(waived), expired=sorted((after & waivers.keys()) - waived),
                new_cycles=sorted(new - old), inherited_cycles=sorted(new & old), resolved_cycles=sorted(old - new))
