"""Task graph for the agent loop: order, claims, waves and ambitions (tasks.json format: README.md).

CLI: python taskgraph.py <tasks.json> next | blocked | check | claims | plan [aid]
                         | claim <id> <agent> [hours=4] | renew <id> <agent> [hours=4] [attempt]
                         | release <id> <agent> [attempt] | done <id> [agent] [attempt] | drop <id> [agent] [attempt]
                         | start <id>
                         | ambitions | ambition <aid> <high|medium|low> [what] | retire <aid> <why> | serve <id or gid> <aid>
                         | goal "Goal: ... Done when: ... Limits: ... Under: <aid>" | approve <gid> <the owner's words>
                         | met <gid> <agent> <attempt> <what shows it>
                         | goals <goals.md> | add <id> <what...>
                         | ask <id> <the decision the owner must make> | later <id> <the owner's words> [YYYY-MM-DD]
                         | share <url> [branch=main] | join <url> [branch=main] | send
                         | land <id> <agent> <attempt> [worktree=.]
"""
import json
import re
import sys
import time
import uuid
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

import eventlog
import hub
import stackconfig
from stackconfig import CFG
from stalelock import FileLock, write_atomic

LEASE_H = 4.0
FILLER = {"task", "todo", "misc", "stuff", "thing", "things", "temp", "item", "new"}


def load_doc(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load(path):
    return load_doc(path)["tasks"]


def save(path, tasks, ambitions=None, work=None):
    """Atomic rewrite (a reader never sees half a file) that keeps every other top-level key, ambitions included."""
    doc = load_doc(path) if Path(path).exists() else {}
    # tasks named before the rule keep their names, which notes and commits refer to
    doc.setdefault("old_names", [t for t, v in doc.get("tasks", tasks).items() if name_problem(t, v)])
    doc["tasks"] = tasks
    if ambitions is not None:
        doc["ambitions"] = ambitions
    text, shared = json.dumps(doc, indent=1), doc.get("hub")
    hub.push(path, shared, text, write_atomic, work) if shared else write_atomic(path, text)


def name_problem(tid, task):
    """Why a new task's id or description doesn't say what the task is; None when it does."""
    if task.get("step"):
        return None
    words = {w for w in re.split(r"[^a-z0-9]+", tid.lower()) if w.isalpha() and len(w) > 2 and set(w) & set("aeiouy")} - FILLER
    if len(words) < 2 or len(tid) > 40:
        return f"{tid}: name it with two or more real words, 40 characters at most, such as `measure-page-speed`"
    if not 4 <= (n := len(task.get("what", "").split())) <= 30:
        return f"{tid}: describe it in one line of 4 to 30 words, not {n}; details go in goals.md"
    return None


def project_tasks(cwd, default=True):
    """The tasks.json of the project `cwd` is in (nearest one walking up), else the config's default if `default`."""
    for d in [Path(cwd), *Path(cwd).parents] if cwd else []:
        if (d / "tasks.json").is_file():
            return d / "tasks.json"
    return Path(CFG["tasks"]) if default and CFG["tasks"] and Path(CFG["tasks"]).is_file() else None


def work_left(tasks, sid8):
    """(tasks this session holds, free agent tasks, progress mark), or None when this session never claimed a task."""
    def mine(agent):
        return bool(sid8) and str(agent or "").endswith(":" + sid8)
    claims = {t: s for t, v in tasks.items() if (s := claim_state(v)) and mine(s[1])}
    ended = [t for t, v in tasks.items() if mine(v.get("ended_by"))]
    if not claims and not ended:
        return None
    held = [t for t, s in claims.items() if s[0] == "live"]
    expired = [t for t, v in tasks.items() if v.get("status") == "running"
               and (s := claim_state(v)) and s[0] == "expired"]
    free = [t for t in ready(tasks) + expired
            if (not claim_state(tasks[t]) or t in expired) and tasks[t].get("owner", "agent") == "agent"]
    return held, free, f"{sorted(claims)}|{sorted(ended)}"


def snapshot_path(tasks_path, sid8):
    return tasks_path.parent / f"handoff-auto-{sid8}.md"


# ---- ambitions: long-term aims, hashed out over time into the goals (tasks) that serve them ----
CONFIDENCE = ("high", "medium", "low")


def ambition_view(doc):
    """{ambition id: {what, confidence, state, goals, done, total}}, a goal's tasks also under its ambition; states: README.md."""
    tasks, ambs, out = doc["tasks"], doc.get("ambitions", {}), {}

    def met(gid):
        return "done_when" in ambs[gid] and tasks.get(f"{gid}-check", {}).get("status") == "done"
    for aid, a in ambs.items():
        under = [g for g, v in ambs.items() if v.get("under") == aid and v.get("status") != "retired"]
        goals = [t for t, v in tasks.items() if {aid, *under} & set(v.get("serves", [])) and v.get("status") != "dropped"]
        done = sum(tasks[t].get("status") == "done" for t in goals)
        state = ("retired" if a.get("status") == "retired"
                 else "met" if met(aid)
                 else "needs-hash-out" if not goals and not under
                 else "needs-approval" if "done_when" in a and tasks.get(f"{aid}-ok", {}).get("status") == "todo"
                 else "goals-done" if done == len(goals) and all(map(met, under)) else "in-progress")
        out[aid] = {"what": a.get("what", ""), "confidence": a.get("confidence"), "state": state, "goals": goals,
                    "done": done, "total": len(goals)}
    return out


def ambition_problems(doc):
    ambs = doc.get("ambitions", {})
    bad = [f"{t}: serves unknown ambition {a}" for t, v in doc["tasks"].items() for a in v.get("serves", [])
           if a not in ambs]
    old = doc.get("old_names", doc["tasks"])
    bad += [why for t, v in doc["tasks"].items() if t not in old and v.get("status", "todo") in ("todo", "running")
            and (why := name_problem(t, v))]
    bad += [f"{g}: under unknown ambition {v['under']}" for g, v in ambs.items() if v.get("under", g) not in ambs]
    bad += [f"ambition {a}: confidence {v.get('confidence')!r} is not one of {CONFIDENCE}" for a, v in ambs.items()
            if v.get("status") != "retired" and v.get("confidence") not in CONFIDENCE]
    return bad


@hub.retried
def edit_doc(path, fn):
    """Load, change and save the whole document under the lock; fn(doc) changes it in place."""
    with locked(path):
        doc = load_doc(path)
        doc.setdefault("ambitions", {})
        fn(doc)
        save(path, doc["tasks"], doc["ambitions"])


def set_ambition(path, aid, confidence, what=None):
    if confidence not in CONFIDENCE:
        raise SystemExit(f"confidence must be one of {CONFIDENCE}")

    def change(doc):
        a = doc["ambitions"].setdefault(aid, {})
        a["confidence"] = confidence
        a["checked"] = datetime.now().astimezone().isoformat(timespec="seconds")
        if what:
            a["what"] = what
        a.pop("status", None)
    edit_doc(path, change)


def retire_ambition(path, aid, why):
    def change(doc):
        if aid not in doc["ambitions"]:
            raise SystemExit(f"no ambition {aid}")
        doc["ambitions"][aid].update(status="retired", why_retired=why)
        if "done_when" in doc["ambitions"][aid]:
            for t in doc["tasks"].values():
                if t.get("serves") == [aid] and t.get("status", "todo") == "todo":
                    t["status"] = "dropped"
    edit_doc(path, change)


def serve(path, tid, aid):
    """Link a task to the ambition or goal it serves, or a goal to the ambition it sits under."""
    def change(doc):
        if tid not in doc["tasks"] and "done_when" in doc["ambitions"].get(tid, {}):
            return put_under(doc, tid, aid)
        if tid not in doc["tasks"]:
            raise SystemExit(f"no task {tid}")
        if aid not in doc["ambitions"]:
            raise SystemExit(f"no ambition {aid}: add it with `ambition {aid} <confidence> <what>`")
        s = doc["tasks"][tid].setdefault("serves", [])
        if aid not in s:
            s.append(aid)
            if "done_when" in doc["ambitions"][aid]:
                put_in_plan(doc, tid, aid)
    edit_doc(path, change)


# ---- goals the owner sets: an ambition with a finish line, one approval before its tasks and one check after them ----
def set_goal(path, text):
    """Record "Goal: ... Done when: ... Limits: ... Under: ..." as the next free goal<n>; returns that id."""
    first, *rest = re.split(r"\b(goal|done when|limits|under):", " ".join(text.split()), flags=re.IGNORECASE)
    said = {k.lower(): v.strip(" .") for k, v in zip(rest[::2], rest[1::2])}
    what, done_when = said.get("goal") or first.strip(" ."), said.get("done when")
    if not (what and done_when):
        raise SystemExit('write it as "Goal: <what>. Done when: <how we will know>. Limits: <what it may not do or use>. Under: <ambition id>" (the last two are optional)')
    new = {}

    def change(doc):
        n = 1
        while f"goal{n}" in doc["ambitions"]:
            n += 1
        new["id"] = f"goal{n}"
        doc["ambitions"][new["id"]] = {"what": what, "done_when": done_when, "limits": said.get("limits") or "none given",
                                       "confidence": "medium", "checked": now().isoformat(timespec="seconds")}
        if said.get("under"):
            put_under(doc, new["id"], said["under"])
    start_list(path)
    edit_doc(path, change)
    return new["id"]


def put_under(doc, gid, aid):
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


def approve(path, gid, words):
    """Record the owner's yes to a goal's plan, which frees its tasks."""
    ok = f"{gid}-ok"

    def change(doc):
        t = doc["tasks"].get(ok)
        if not t:
            raise SystemExit(f"{gid} has no plan yet: add its tasks and `serve <id> {gid}`")
        if t["status"] != "todo" or not words:
            raise SystemExit(f"{ok} is {t['status']}" if words else "give the owner's words")
        t.update(status="done", note=words)
    edit_doc(path, change)
    eventlog.emit("taskgraph", "done", task=ok, agent=None, tasks=Path(path).resolve().as_posix())


def waits(tasks, tid, all_deps):
    """What stops a claim: the owner's "later", and unfinished deps (any when `all_deps` or for a final check, else only
    the owner's approval)."""
    put_off = [f"the owner, who put it off: {tasks[tid]['later']['why']}"] if deferred(tasks[tid]) else []
    return put_off + [d for d in tasks[tid].get("deps", []) if tasks.get(d, {}).get("status") != "done"
            and (all_deps or tasks[tid].get("step") == "check" or tasks.get(d, {}).get("step") == "ok")]


class locked(FileLock):
    """The graph's lock; for a shared graph it also reads the shared copy first."""

    def __init__(self, path, wait_s=None, pull=True):
        self.path, self.shared, self.pull = path, hub.of(path), pull
        super().__init__(path, (60.0 if self.shared else 10.0) if wait_s is None else wait_s)

    def __enter__(self):
        super().__enter__()
        if self.shared and self.pull:
            try:
                hub.pull(self.path, self.shared, write_atomic)
            except BaseException:
                self.fh.close()
                raise
        return self

    def now(self):
        return hub.clock(self.shared) if self.shared else now()


def now():
    return datetime.now().astimezone()


def claim_state(task, at=None):
    """None (unclaimed), ("live", agent, until) or ("expired", agent, until)."""
    c = task.get("claim")
    if not c:
        return None
    until = datetime.fromisoformat(c["until"])
    return ("live" if until > (at or now()) else "expired", c["agent"], c["until"])


@hub.retried
def claim(path, tid, agent, hours=LEASE_H, renew=False, at=None, attempt=None):
    """Claim (or renew) a task for `agent`; returns the claim. Refused while another agent's claim is live."""
    with locked(path) as held:
        at = at or held.now()
        doc = load_doc(path)
        tasks = doc["tasks"]
        if tid not in tasks:
            raise SystemExit(f"no task {tid}")
        t, st = tasks[tid], claim_state(tasks[tid], at)
        if not st and tid not in doc.get("old_names", tasks) and (why := name_problem(tid, t)):
            raise SystemExit(why)
        strict = held.shared or "acceptance" in t
        if not renew and (left := waits(tasks, tid, held.shared)):
            raise SystemExit(f"{tid} waits on {', '.join(left)}")
        if st and st[0] == "live" and st[1] != agent:
            raise SystemExit(f"{tid} is claimed by {st[1]} until {st[2]}; review it read-only or wait")
        if renew and not (st and st[1] == agent):
            raise SystemExit(f"{tid} is not claimed by {agent}")
        if strict and st and st[0] == "live" and not renew:
            raise SystemExit(f"{tid} is already claimed; renew the current attempt")
        if strict and renew:
            if st[0] != "live":
                raise SystemExit(f"{tid}: lease expired; claim again for a new attempt")
            check_attempt(t, attempt)
        # a new attempt token only when the work changes hands or restarts after expiry
        token = t["claim"].get("attempt") if st and (renew or st[0] == "live") else None
        if t.get("status") in ("done", "dropped"):
            raise SystemExit(f"{tid} is {t['status']}")
        t["status"] = "running"
        since = (t["claim"].get("at") if token else None) or at.isoformat(timespec="seconds")
        t["claim"] = {"agent": agent, "attempt": token or uuid.uuid4().hex, "at": since,
                      "until": (at + timedelta(hours=float(hours))).isoformat(timespec="seconds")}
        if st and st[0] == "expired" and st[1] != agent:
            t["claim"]["took_over_from"] = st[1]
        save(path, tasks)
    # resume.py finds every project's graph from these, whatever directory the session runs in
    eventlog.emit("taskgraph", "renewed" if renew else "claimed", task=tid, agent=agent, tasks=Path(path).resolve().as_posix())
    return t["claim"]


def check_attempt(task, attempt):
    if (task.get("claim") or {}).get("attempt") != attempt or not attempt:
        raise SystemExit("missing or stale attempt; claim again after expiry")


def evidence_state(path, tid, task):
    """The evidence-ext verdict on a task with `acceptance`; nothing is valid without that extension."""
    if not stackconfig.ext_tools(stackconfig.EVIDENCE):
        return "unchecked: evidence-ext is not installed (install.py --modules)"
    from evidence import validate
    return validate(path, tid, task)


def verified(path, tid, agent, at, attempt):
    """Check a protected task's evidence outside the lock; return the task as checked, to compare under the lock."""
    task = load(path).get(tid, {})
    if "acceptance" not in task:
        return None
    if hub.of(path):
        with locked(path) as held:
            task, at = load(path).get(tid, {}), at or held.now()
    check_attempt(task, attempt)
    if claim_state(task, at)[:2] != ("live", agent):
        raise SystemExit("wrong owner or expired lease")
    state = evidence_state(path, tid, task)
    if state != "valid":
        raise SystemExit(f"completion refused: evidence {state}")
    return task


@hub.retried
def finish(path, tid, status, agent=None, at=None, attempt=None, work=None, note=None):
    """Set done / dropped / todo (release) and end the claim; an agent may not finish another's live claim.

    A shared task, or one with `acceptance`, also needs the current attempt; `done` on the latter needs its evidence to
    verify (README.md). `work` is the commit the shared branch moves to in the same step; `note` what shows a goal is met."""
    checked = verified(path, tid, agent, at, attempt) if status == "done" else None
    with locked(path) as held:
        tasks = load(path)
        if tid not in tasks:
            raise SystemExit(f"no task {tid}")
        task = tasks[tid]
        # a shared list refuses a write that comes after a take-over, so a late one needs no undoing there
        before = json.dumps(tasks) if "acceptance" in task and not held.shared else None
        st = claim_state(task, at or held.now())
        if st and st[0] == "live" and agent != st[1]:
            raise SystemExit(f"{tid} is claimed by {st[1]} until {st[2]}; only they (or the owner, by editing) end it")
        if status == "done" and (checked is not None or "acceptance" in task) and task != checked:
            raise SystemExit(f"{tid} changed during verification; retry")
        if status == "done" and task.get("step") and not note:
            raise SystemExit(f"{tid}: use `approve` with the owner's words, or `met` with what shows it")
        if status == "done" and (left := waits(tasks, tid, False)):
            raise SystemExit(f"{tid} waits on {', '.join(left)}")
        if held.shared or "acceptance" in task or note:
            check_attempt(task, attempt)
            if st[0] == "expired" and status != "todo":
                raise SystemExit(f"{tid}: lease expired; claim again before completion")
            if status == "done" and "acceptance" in task:
                task["accepted"] = {"attempt": attempt, "digest": task["acceptance"]["pin"]}
        task["status"] = status
        task.pop("claim", None)
        if note:
            task["note"] = note
        if status == "dropped":
            for t in tasks.values():
                if t.get("step") == "check" and tid in t["deps"]:
                    t["deps"].remove(tid)
        if agent:
            tasks[tid]["ended_by"] = agent      # the stop hook knows which session worked this graph
        late = before and at is None and status != "todo"
        if late and now() >= datetime.fromisoformat(st[2]):
            raise SystemExit(f"{tid}: lease expired; claim again before completion")
        save(path, tasks, work=work)
        # read the clock again after the write: a process suspended before it may land past the lease
        if late and now() >= datetime.fromisoformat(st[2]):
            save(path, json.loads(before))
            raise SystemExit(f"{tid}: lease expired before the completion was written; claim again")
    # `eventlog.py wait task:<id>` and resume.py's wake-up follow these
    eventlog.emit("taskgraph", {"todo": "released"}.get(status, status), task=tid, agent=agent,
                  tasks=Path(path).resolve().as_posix())


def check(tasks):
    """Problems as strings: unknown deps, bad statuses, cycles. Empty means the graph is sound."""
    bad = [f"{t}: unknown dep {d}" for t, v in tasks.items() for d in v.get("deps", []) if d not in tasks]
    bad += [f"{t}: bad status {v.get('status')}" for t, v in tasks.items()
            if v.get("status", "todo") not in ("todo", "running", "done", "dropped")]
    bad += [f"{t}: claim by {s[1]} expired {s[2]} (take it over or release it)" for t, v in tasks.items()
            if (s := claim_state(v)) and s[0] == "expired"]
    state = {}

    def visit(t, path):
        if state.get(t) == 1:
            bad.append("cycle: " + " -> ".join(path + [t]))
            return
        if state.get(t) == 2 or t not in tasks:
            return
        state[t] = 1
        for d in tasks[t].get("deps", []):
            visit(d, path + [t])
        state[t] = 2

    for t in tasks:
        visit(t, [])
    return bad


def for_owner(task):
    """True for a task the owner does: any owner but "agent" ("owner", "student"); no owner means an agent's."""
    return task.get("owner", "agent") != "agent"


def deferred(task, today=None):
    """True while the owner's "later" holds: until its date, or until `ask` when it has none."""
    if task.get("status", "todo") != "todo" or not (put_off := task.get("later")):
        return False
    return not put_off["until"] or put_off["until"] > (today or now().date().isoformat())


def ready(tasks):
    """Todo tasks whose deps are all done and that the owner has not put off, in file order (as the goals file)."""
    return [t for t, v in tasks.items() if v.get("status", "todo") == "todo" and not deferred(v)
            and all(tasks.get(d, {}).get("status") == "done" for d in v.get("deps", []))]


def waves(tasks):
    """Live (todo or running) tasks in waves: each wave can start once the waves before it are done; tasks that wait
    on a dropped or unknown dep, or on a cycle, are returned as stuck."""
    left = [t for t, v in tasks.items() if v.get("status", "todo") in ("todo", "running")]
    done = {t for t, v in tasks.items() if v.get("status") == "done"}
    out = []
    while wave := [t for t in left if all(d in done for d in tasks[t].get("deps", []))]:
        out.append(wave)
        done |= set(wave)
        left = [t for t in left if t not in wave]
    return out, left


def clashes(tasks, wave):
    """{resource: [tasks]} for resources (a task's "uses" list) that two or more tasks of one wave share."""
    users = {}
    for t in wave:
        for r in tasks[t].get("uses", []):
            users.setdefault(r, []).append(t)
    return {r: ts for r, ts in users.items() if len(ts) > 1}


def blocked(tasks):
    """{task: [unfinished deps]} for todo tasks that cannot start, plus how many tasks each unfinished task holds up
    (directly or through others), so the bottleneck is visible."""
    waits = {t: [d for d in v.get("deps", []) if tasks.get(d, {}).get("status") != "done"]
             for t, v in tasks.items() if v.get("status", "todo") == "todo"}
    waits = {t: w for t, w in waits.items() if w}
    holds = {}
    for t in waits:
        seen, stack = set(), list(waits[t])
        while stack:
            d = stack.pop()
            if d not in seen:
                seen.add(d)
                stack += [x for x in tasks.get(d, {}).get("deps", []) if tasks.get(x, {}).get("status") != "done"]
        for d in seen:
            holds[d] = holds.get(d, 0) + 1
    return waits, dict(sorted(holds.items(), key=lambda kv: -kv[1]))


@hub.retried
def set_status(path, tid, status):
    with locked(path) as held:
        tasks = load(path)
        if tid not in tasks:
            raise SystemExit(f"no task {tid}")
        if held.shared or "acceptance" in tasks[tid]:
            raise SystemExit(f"{tid} is shared or has acceptance evidence: claim it and complete with done")
        if left := waits(tasks, tid, False):
            raise SystemExit(f"{tid} waits on {', '.join(left)}")
        tasks[tid]["status"] = status
        save(path, tasks)


def start_list(path):
    if not Path(path).exists():
        write_atomic(path, '{"tasks": {}}')


def add(path, tid, what):
    """Add a todo task; starts the task list when there is none."""
    start_list(path)

    def change(doc):
        if tid in doc["tasks"]:
            raise SystemExit(f"{tid} exists")
        if why := name_problem(tid, {"what": what}):
            raise SystemExit(why)
        doc["tasks"][tid] = {"what": what, "deps": [], "status": "todo"}
    edit_doc(path, change)


def for_decision(path, tid, fn):
    """Change a todo task that waits on the owner."""
    def change(doc):
        t = doc["tasks"].get(tid)
        if not t or t.get("status", "todo") != "todo":
            raise SystemExit(f"{tid} is {t['status']}" if t else f"no task {tid}")
        fn(t)
    edit_doc(path, change)


def ask(path, tid, decision):
    """Put a task in front of the owner with the one decision it needs."""
    if not 4 <= len(decision.split()) <= 30:
        raise SystemExit("say the decision in one plain sentence of 4 to 30 words")

    def change(t):
        t.pop("later", None)
        t["decision"] = decision
        if not for_owner(t):
            t["owner"] = "owner"
    for_decision(path, tid, change)


def later(path, tid, words):
    """Record that the owner put a task off, in their words; a date at the end brings it back on that day."""
    m = re.fullmatch(r"(.*?)\s*(\d{4}-\d\d-\d\d)?", words.strip(), re.S)
    if not m[1]:
        raise SystemExit("give the owner's words, then the date if they named one")
    until = m[2] and datetime.strptime(m[2], "%Y-%m-%d").date().isoformat()
    for_decision(path, tid, lambda t: t.update(later={"why": m[1], "until": until}))


def share(path, url, branch="main"):
    """Put this task list in the repo at `url`, beside its `branch`; from then on every write goes there first."""
    path = Path(path)
    doc = load_doc(path)
    if doc.get("hub"):
        raise SystemExit(f"already shared at {doc['hub']['url']}")
    if hub.git(path.parent, "ls-files", "--", path.name):
        raise SystemExit(f"{path} is committed in its repo: untrack and ignore it first, or every branch carries a copy")
    doc["hub"] = hub.checked(url, branch)
    if not hub.remote(path.parent, doc["hub"], f"refs/heads/{branch}"):
        raise SystemExit(f"{url} has no branch {branch}: push it first")
    with locked(path):
        hub.push(path, doc["hub"], json.dumps(doc, indent=1), write_atomic, first=True)


def join(path, url, branch="main"):
    """Start working from the task list shared at `url`."""
    if Path(path).exists():
        raise SystemExit(f"{path} exists: move it away first")
    new = hub.fetch(path, hub.checked(url, branch))
    hub.keep(path, json.dumps(new, indent=1), write_atomic)


@hub.retried
def send(path):
    """Share the edits made by hand in this computer's copy."""
    with locked(path, pull=False) as held:
        if not held.shared:
            raise SystemExit(f"{path} is not shared")
        mine, old = load_doc(path), hub.shown(Path(path).parent, hub.SYNCED)
        doc = hub.merged(old, mine, hub.fetch(path, held.shared))
        hub.push(path, held.shared, json.dumps(doc, indent=1), write_atomic)


def land(path, tid, agent, attempt, where=".", wait_s=1200):
    """Bring a worktree's committed work into the shared branch and mark the task done, in one step.

    Takes the newest branch in first, then waits until the repo accepts that exact commit (its required check)."""
    shared, end = hub.of(path), time.monotonic() + wait_s
    if not shared:
        raise SystemExit(f"{path} is not shared")
    if hub.git(where, "status", "--porcelain", "--untracked-files=no"):
        raise SystemExit("commit the work first")
    side = f"refs/heads/work/{tid}-{attempt[:8]}"
    while time.monotonic() <= end:
        claim(path, tid, agent, renew=True, attempt=attempt)
        tip = hub.tip(where, shared)
        try:
            hub.git(where, "merge", "-q", "--no-edit", tip)
        except hub.Refused as exc:
            clash = hub.git(where, "diff", "--name-only", "--diff-filter=U").split()
            if clash:
                hub.git(where, "merge", "--abort")
            raise SystemExit(f"{shared['branch']} has moved and does not merge ({', '.join(clash) or exc}): merge {tip[:10]} by hand, "
                             "test, then land again") from None
        work = hub.git(where, "rev-parse", "HEAD")
        if work == tip:
            raise SystemExit("nothing to land: the work is not committed here, or it is in already")
        hub.git(where, "push", "-q", shared["url"], f"+{work}:{side}")
        while hub.remote(where, shared, f"refs/heads/{shared['branch']}") == tip:
            try:
                finish(path, tid, "done", agent, attempt=attempt, work=work)
            except hub.Refused as exc:
                why = str(exc)
                if hub.remote(where, shared, f"refs/heads/{shared['branch']}") != tip:
                    break
                if "is failing" in why:
                    raise SystemExit(f"the required check failed on {work[:10]}; {shared['branch']} is unchanged and {tid} still yours") from None
                if not re.search(r"status checks? .*(expected|pending|progress|queued)", why):
                    raise
                if time.monotonic() > end:
                    break
                time.sleep(5)
                continue
            with suppress(hub.Refused):         # it is in; a leftover side branch harms nothing
                hub.git(where, "push", "-q", shared["url"], f":{side}")
            return work
    raise SystemExit(f"not in after {wait_s // 60} min (no check result, or {shared['branch']} kept moving); {tid} is still yours")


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


def main(argv):
    if len(argv) < 2 or {"-h", "--help"} & set(argv):
        raise SystemExit(__doc__)
    path, cmd = argv[0], argv[1]
    if cmd == "add":
        return add(path, argv[2], " ".join(argv[3:]))
    if cmd == "goal":
        gid = set_goal(path, " ".join(argv[2:]))
        print(f"{gid} is set. Next: 1-3 tasks, each with `add <id> <what>` (a name like `measure-page-speed`, then one line) and `serve <id> {gid}`; show the owner the plan; "
              f"on their yes, `approve {gid} \"<their words>\"`")
        return
    if cmd in ("share", "join"):
        {"share": share, "join": join}[cmd](path, *argv[2:4])
        if not hub.gated(hub.of(path)):
            print("found no required check on that branch, so `land` would let untested work in: README, taskgraph.py, Shared list")
        return
    if cmd in ("next", "plan", "blocked", "check", "claims", "ambitions", "goals") and hub.of(path):
        try:
            with locked(path):
                pass
        except SystemExit as exc:
            print(f"this computer's copy may be old: {exc}", file=sys.stderr)
    tasks = load(path)
    if cmd == "check":
        print("\n".join(check(tasks) + ambition_problems(load_doc(path))) or "ok")
    elif cmd == "ambitions":
        for aid, a in ambition_view(load_doc(path)).items():
            print(f"{aid} [{a['state']}, confidence {a['confidence']}] {a['done']}/{a['total']} goals: {a['what']}")
            if done_when := (g := load_doc(path)["ambitions"][aid]).get("done_when"):
                print(f"    done when: {done_when} | limits: {g['limits']}" + (f" | under: {g['under']}" if "under" in g else ""))
            for t in a["goals"]:
                print(f"    {t} {tasks[t].get('status', 'todo')}: {tasks[t].get('what', '')}")
    elif cmd == "ambition":
        set_ambition(path, argv[2], argv[3], " ".join(argv[4:]) or None)
    elif cmd == "retire":
        retire_ambition(path, argv[2], " ".join(argv[3:]) or "no reason given")
    elif cmd == "approve":
        approve(path, argv[2], " ".join(argv[3:]))
    elif cmd == "met":
        finish(path, f"{argv[2]}-check", "done", argv[3], attempt=argv[4], note=" ".join(argv[5:]))
    elif cmd == "serve":
        serve(path, argv[2], argv[3])
    elif cmd in ("ask", "later"):
        {"ask": ask, "later": later}[cmd](path, argv[2], " ".join(argv[3:]))
    elif cmd == "goals":
        print("\n".join(goals_check(load(path), Path(argv[2]).read_text(encoding="utf-8"))) or "goals ok")
    elif cmd == "next":
        for t in ready(tasks):
            print(f"{t} [{tasks[t].get('owner', 'agent')}]: {tasks[t].get('what', '')}")
    elif cmd == "plan":
        only = set(ambition_view(load_doc(path)).get(argv[2], {}).get("goals", [])) if len(argv) > 2 else set(tasks)
        ws, stuck = waves(tasks)
        for i, w in enumerate(ws, 1):
            w = [t for t in w if t in only]
            if w:
                free = [t for t in w if tasks[t].get("status", "todo") == "todo" and not claim_state(tasks[t])]
                print(f"wave {i}: {', '.join(w)}" + (f" | free now: {', '.join(free)}" if i == 1 and free else ""))
                for r, ts in clashes(tasks, w).items():
                    print(f"    not in parallel ({r}): {', '.join(ts)}")
        if stuck := [t for t in stuck if t in only]:
            print("stuck (dropped/unknown dep or cycle, re-plan):", ", ".join(stuck))
    elif cmd == "blocked":
        waits, holds = blocked(tasks)
        for t, w in waits.items():
            print(f"{t} waits on {', '.join(w)}")
        print("bottlenecks:", ", ".join(f"{d} ({n})" for d, n in holds.items()))
    elif cmd == "claims":
        for t, v in tasks.items():
            if s := claim_state(v):
                print(f"{t}: {s[1]} until {s[2]}{' (EXPIRED)' if s[0] == 'expired' else ''}")
    elif cmd in ("claim", "renew"):
        c = claim(path, argv[2], argv[3], *(argv[4:5] or [LEASE_H]), renew=cmd == "renew", attempt=(argv[5:6] or [None])[0])
        print(f"{argv[2]} claimed by {c['agent']} until {c['until']} attempt={c['attempt']}")
    elif cmd == "release":
        finish(path, argv[2], "todo", argv[3], attempt=(argv[4:5] or [None])[0])
    elif cmd in ("done", "drop"):
        finish(path, argv[2], {"done": "done", "drop": "dropped"}[cmd], (argv[3:4] or [None])[0],
               attempt=(argv[4:5] or [None])[0])
    elif cmd == "send":
        send(path)
    elif cmd == "land":
        print(f"{argv[2]} is in, as {land(path, *argv[2:6])[:10]}")
    elif cmd == "start":
        set_status(path, argv[2], "running")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
