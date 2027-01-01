"""Ambitions and the goals under them: plain functions on a loaded tasks.json, which taskgraph.py reads, locks and saves (docs/tasks.md)."""
import re
from datetime import datetime

CONFIDENCE = ("high", "medium", "low")


def next_id(doc):
    """The project's next free ambition number; one that only task names use (`a87-spread`) counts as taken."""
    used = [int(m[1]) for k in (*doc.get("ambitions", {}), *doc["tasks"]) if (m := re.match(r"a(\d+)(?:-|$)", k))]
    return f"a{max(used, default=0) + 1}"


def number(doc):
    """Give every ambition named otherwise the next number; returns {old id: new id}. The old id is kept as `was`."""
    ambs, new = doc.get("ambitions", {}), {}
    for old in [a for a in ambs if not re.fullmatch(r"a\d+|goal\d+", a)]:
        new[old] = next_id(doc)
        ambs[new[old]] = {**ambs.pop(old), "was": old}
    for t in doc["tasks"].values():
        if "serves" in t:
            t["serves"] = [new.get(a, a) for a in t["serves"]]
    for a in ambs.values():
        if "under" in a:
            a["under"] = new.get(a["under"], a["under"])
    return new


def known(doc, aid):
    """`aid`, or the number an ambition once called that has now."""
    return next((a for a, v in doc.get("ambitions", {}).items() if v.get("was") == aid), aid)


def view(doc):
    """{ambition id: {what, confidence, state, goals, done, total}}, a goal's tasks also under its ambition; states: docs/tasks.md."""
    tasks, ambs, out = doc["tasks"], doc.get("ambitions", {}), {}

    def met(gid):
        return "done_when" in ambs[gid] and tasks.get(f"{gid}-check", {}).get("status") == "done"
    for aid, a in ambs.items():
        under = [g for g, v in ambs.items() if v.get("under") == aid and v.get("status") != "retired"]
        goals = [t for t, v in tasks.items() if {aid, *under} & set(v.get("serves", [])) and v.get("status") != "dropped"]
        done = sum(tasks[t].get("status") == "done" for t in goals)
        state = ("retired" if a.get("status") == "retired"
                 else "met" if met(aid) or a.get("status") == "met" and done == len(goals)
                 else "needs-hash-out" if not goals and not under
                 else "needs-approval" if "done_when" in a and tasks.get(f"{aid}-ok", {}).get("status") == "todo"
                 else "goals-done" if done == len(goals) and all(map(met, under)) else "in-progress")
        out[aid] = {"what": a.get("what", ""), "confidence": a.get("confidence"), "state": state, "goals": goals,
                    "done": done, "total": len(goals)}
    return out


def problems(doc):
    ambs = doc.get("ambitions", {})
    bad = [f"{t}: serves unknown ambition {a}" for t, v in doc["tasks"].items() for a in v.get("serves", [])
           if a not in ambs]
    bad += [f"{g}: under unknown ambition {v['under']}" for g, v in ambs.items() if v.get("under", g) not in ambs]
    bad += [f"ambition {a}: confidence {v.get('confidence')!r} is not one of {CONFIDENCE}" for a, v in ambs.items()
            if v.get("status") != "retired" and v.get("confidence") not in CONFIDENCE]
    return bad


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def set_ambition(doc, aid, confidence, what=None, asked=None):
    """Change an ambition, or add one as "new" (the next number); `asked` holds the owner's words an agent adds it on."""
    if confidence not in CONFIDENCE:
        raise SystemExit(f"confidence must be one of {CONFIDENCE}")
    aid = next_id(doc) if aid == "new" else known(doc, aid)
    if aid not in doc["ambitions"] and not (what and re.fullmatch(r"a\d+", aid)):
        raise SystemExit(f"no ambition {aid}: add one with `ambition new <confidence> <what>`, which numbers it" if what else "say what the ambition is")
    a = doc["ambitions"].setdefault(aid, {})
    if asked:
        a["asked"] = asked
    a["confidence"] = confidence
    a["checked"] = _now()
    if what:
        a["what"] = what
    a.pop("status", None)
    return aid


def reached(doc, aid, shows):
    """Close an ambition that has no finish line of its own: its tasks are all done, and `shows` says what shows it is reached."""
    aid = known(doc, aid)
    if aid not in doc["ambitions"]:
        raise SystemExit(f"no ambition {aid}")
    seen = view(doc)[aid]
    if seen["state"] != "goals-done":
        raise SystemExit(f"{aid} can't be closed: " + {"needs-hash-out": "it has no tasks", "met": "it is closed already", "retired": "it is retired"}.get(
            seen["state"], f"{seen['done']} of its {seen['total']} tasks are done"))
    if len(shows.split()) < 4:
        raise SystemExit("say what shows it is reached: a result, a number or a file, in four words or more")
    doc["ambitions"][aid].update(status="met", evidence=shows)


def retire(doc, aid, why):
    aid = known(doc, aid)
    if aid not in doc["ambitions"]:
        raise SystemExit(f"no ambition {aid}")
    doc["ambitions"][aid].update(status="retired", why_retired=why)
    if "done_when" in doc["ambitions"][aid]:
        for t in doc["tasks"].values():
            if t.get("serves") == [aid] and t.get("status", "todo") == "todo":
                t["status"] = "dropped"


def serve(doc, tid, aid):
    """Link a task to the ambition or goal it serves, or a goal to the ambition it sits under."""
    aid = known(doc, aid)
    if tid not in doc["tasks"] and "done_when" in doc["ambitions"].get(tid, {}):
        return put_under(doc, tid, aid)
    if tid not in doc["tasks"]:
        raise SystemExit(f"no task {tid}")
    if aid not in doc["ambitions"]:
        raise SystemExit(f"no ambition {aid} in this project: `ambitions` lists them")
    s = doc["tasks"][tid].setdefault("serves", [])
    if aid not in s:
        s.append(aid)
        if "done_when" in doc["ambitions"][aid]:
            put_in_plan(doc, tid, aid)


# ---- goals the owner sets: an ambition with a finish line, one approval before its tasks and one check after them ----
def read_goal(text):
    """The parts of "Goal: ... Done when: ... Limits: ... Under: ..."."""
    first, *rest = re.split(r"\b(goal|done when|limits|under):", " ".join(text.split()), flags=re.IGNORECASE)
    said = {k.lower(): v.strip(" .") for k, v in zip(rest[::2], rest[1::2])}
    what, done_when = said.get("goal") or first.strip(" ."), said.get("done when")
    if not what or not done_when and ("limits" in said or "under" in said):
        raise SystemExit('write it as "Goal: <what>. Done when: <how we will know>. Limits: <what it may not do or use>. Under: <ambition id>"; '
                         "only the first part is needed, and the last two go with a \"done when\"")
    return {"what": what, "done_when": done_when, "limits": said.get("limits") or "none given", "under": said.get("under")}


def set_goal(doc, goal):
    """Add what `read_goal` read as the project's next ambition; returns its id. Without "done when" it is a rough aim with no approval step."""
    gid = next_id(doc)
    if not goal["done_when"]:
        return set_ambition(doc, gid, "medium", goal["what"])
    doc["ambitions"][gid] = {"what": goal["what"], "done_when": goal["done_when"], "limits": goal["limits"], "confidence": "medium",
                             "checked": _now()}
    if goal["under"]:
        put_under(doc, gid, goal["under"])
    return gid


def put_under(doc, gid, aid):
    aid = known(doc, aid)
    parent = doc["ambitions"].get(aid)
    if not parent or "done_when" in parent or parent.get("status") == "retired":
        raise SystemExit(f"{aid} is not a live ambition: `ambitions` lists them; a goal can't sit under another goal")
    doc["ambitions"][gid]["under"] = aid


def put_in_plan(doc, tid, gid):
    """Set a task between its goal's approval and final check, which come with the first one."""
    tasks, g, ok, end = doc["tasks"], doc["ambitions"][gid], f"{gid}-ok", f"{gid}-check"
    if tasks.get(end, {}).get("status", "todo") != "todo":
        raise SystemExit(f"{gid} is met, retired or being checked: release {end} first, or set a new goal")
    terms = f"{g['what']}. Done when: {g['done_when']}. Limits: {g['limits']}"
    tasks.setdefault(ok, {"what": f"approve the plan for {terms}", "owner": "owner", "deps": [], "status": "todo",
                          "serves": [gid], "step": "ok"})
    tasks.setdefault(end, {"what": f"check the result, not the reports, against {terms}", "deps": [ok], "status": "todo",
                           "serves": [gid], "step": "check"})
    tasks[tid]["deps"] = [ok, *tasks[tid].get("deps", [])]
    tasks[end]["deps"].append(tid)


def approve(doc, gid, words):
    """Record the owner's yes to a goal's plan, which frees its tasks; returns the approval task's id."""
    ok = f"{gid}-ok"
    t = doc["tasks"].get(ok)
    if not t:
        raise SystemExit(f"{gid} has no plan yet: add its tasks and `serve <id> {gid}`")
    if t["status"] != "todo" or not words:
        raise SystemExit(f"{ok} is {t['status']}" if words else "give the owner's words")
    t.update(status="done", note=words)
    return ok


def goals_check(tasks, text):
    """Mismatches between goals.md headings tagged `[task: id]` and tasks.json."""
    tagged = re.findall(r"^#+ .*\[task:\s*([\w.-]+)\]", text, re.MULTILINE)
    status = {t: v.get("status", "todo") for t, v in tasks.items()}
    out = [f"goals.md: heading for {t} ({status.get(t, 'not in tasks.json')}): pop it"
           for t in tagged if status.get(t) not in ("todo", "running")]
    out += [f"goals.md: no heading for live task {t}" for t, s in status.items()
            if s in ("todo", "running") and t not in tagged and not tasks[t].get("step")]
    untagged = len(re.findall(r"^## (?!.*\[task:)", text, re.MULTILINE))
    return out + ([f"goals.md: {untagged} headings carry no [task: id] tag"] if untagged else [])
