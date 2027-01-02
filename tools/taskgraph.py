"""Task graph for the agent loop: order, claims, waves and ambitions (tasks.json format: README.md).

CLI: python taskgraph.py <tasks.json> next | blocked | check | claims | plan [aid]
                         | claim <id> <agent> [hours=4] | renew <id> <agent> [hours=4] [attempt]
                         | release <id> <agent> [attempt] | done <id> [agent] [attempt] | drop <id> [agent] [attempt]
                         | start <id>
                         | ambitions | ambition <aid | new> <high|medium|low> [what] [--asked "<the owner's words>"] | number
                         | retire <aid> <why> | met <aid> <what shows it> | serve <id or gid> <aid>
                         | goal "<what the owner wants>", or "Goal: ... Done when: ... Limits: ... Under: <aid>" | approve <gid> <the owner's words>
                         | met <gid> <agent> <attempt> <what shows it>    (one with a "done when")
                         | note <id or aid> "<the prose>" | page    (plan.md, a readable page kept in step with this file)
                         | goals <goals.md> | add <id> <what...> [--for <aid>] [--after <id,id>] [--check <command>]
                         | after <id> <id,id> | verify <id> <command that must pass before done>
                         | answer <id> <lint> <file:line | n/a: why> | checked <id> <agent> <lint>=ok <lint>="wrong: why" ...
                         | theirs <id> <other task> <files...>    (another task in this folder changed them and answers for them)
                         | ask <id> <choose|approve|check|do> <question> [--options "A | B"] [--pick "A: why"]
                         | decide <id> <the owner's words> | later <id> <the owner's words> [YYYY-MM-DD]
                         | share <url> [branch=main] | join <url> [branch=main] | send
                         | land <id> <agent> <attempt> [worktree=.]
"""
import importlib.util
import json
import os
import re
import sys
import time
import uuid
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

import ambitions
import eventlog
import hub
import planpage
import questions
import stackconfig
import taskcheck
from questions import for_owner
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
    with suppress(OSError):    # the plan is saved; a page held open elsewhere is rewritten next time
        planpage.refresh(path, doc)


def name_problem(tid, task):
    """Why a new task's id or description doesn't say what the task is; None when it does."""
    if task.get("step"):
        return None
    words = {w for w in re.split(r"[^a-z0-9]+", tid.lower()) if w.isalpha() and len(w) > 2 and set(w) & set("aeiouy")} - FILLER
    if len(words) < 2 or len(tid) > 40:
        return f"{tid}: name it with two or more real words, 40 characters at most, such as `measure-page-speed`"
    if not 4 <= (n := len(task.get("what", "").split())) <= 30:
        return f"{tid}: describe it in one line of 4 to 30 words, not {n}; details go in its `note`"
    return None


def names_checked(path):
    """Whether the owner wants names that say something in the project of this list."""
    return stackconfig.setting("task_names", Path(path).resolve().parent)


def work_folder(task):
    """Where a task's files are changed: the folder it was claimed in, unless we are inside it."""
    here, where = Path.cwd(), (task.get("claim") or {}).get("where")
    return here if not where or not Path(where).is_dir() or Path(where).resolve() in (here.resolve(), *here.resolve().parents) else Path(where)


def own_folder(path, tid, agent):
    """Note the folder a claimed task is worked in; a second agent in the same one gets a worktree. Returns what to tell the agent."""
    import gitguard
    import lessons
    import worktrees
    top = lessons.git(Path.cwd(), "rev-parse", "--show-toplevel").strip()
    if not top or hub.of(path):    # a shared list would send this computer's paths to the others
        return ""

    def note(doc, where=None):
        """Under the lock, so of two agents claiming at once the second sees the first."""
        mine = doc["tasks"][tid]["claim"]
        mine["where"] = where or (mine["where"] if "where" in mine and Path(mine["where"]).is_dir() else top)
        return next((t for t, v in doc["tasks"].items() if t != tid and (s := claim_state(v)) and s[0] == "live" and s[1] != agent
                     and "where" in v["claim"] and stackconfig.same(v["claim"]["where"], mine["where"])), None)
    other = edit_doc(path, note)
    if not other or not stackconfig.setting("own_folder", top) or gitguard.plan_for(top, CFG["commit_schedule"]):
        return ""
    try:
        where = worktrees.start(top, tid).as_posix()
    except SystemExit as exc:
        return f"{other} is being worked on in this folder too, and a separate one could not be made: {exc}"
    edit_doc(path, note, where)
    return (f"{other} is being worked on in {top}, so this task has a folder of its own: {where} (branch task/{tid}, from the last commit). "
            "Work there; unsaved changes and untracked files such as .env stayed behind.")


def project_tasks(cwd, default=True):
    """The tasks.json of the project `cwd` is in (nearest one walking up), else the config's default if `default`."""
    for start in (Path(cwd), stackconfig.main_folder(cwd)) if cwd else ():    # a worktree has no list of its own
        for d in (start, *start.parents):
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


@hub.retried
def edit_doc(path, fn, *args):
    """Load, change and save the whole document under the lock; fn(doc, *args) changes it in place, and its result is returned."""
    with locked(path):
        doc = load_doc(path)
        doc.setdefault("ambitions", {})
        out = fn(doc, *args)
        save(path, doc["tasks"], doc["ambitions"])
    return out


def set_goal(path, text):
    """Record a goal the owner set, starting the task list when there is none; returns its id."""
    goal = ambitions.read_goal(text)
    start_list(path)
    gid = edit_doc(path, ambitions.set_goal, goal)
    eventlog.emit("taskgraph", "goal", task=gid, tasks=Path(path).resolve().as_posix())    # the dashboard finds the project by it
    return gid


def approve(path, gid, words):
    ok = edit_doc(path, ambitions.approve, gid, words)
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
        if not st and tid not in doc.get("old_names", tasks) and names_checked(path) and (why := name_problem(tid, t)):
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
        kept = {"where": t["claim"]["where"]} if st and st[1] == agent and "where" in t["claim"] else {}
        t["claim"] = {"agent": agent, "attempt": token or uuid.uuid4().hex, "at": since,
                      "until": (at + timedelta(hours=float(hours))).isoformat(timespec="seconds"), **kept}
        if st and st[0] == "expired" and st[1] != agent:
            t["claim"]["took_over_from"] = st[1]
        save(path, tasks)
    # resume.py finds every project's graph from these, whatever directory the session runs in
    eventlog.emit("taskgraph", "renewed" if renew else "claimed", task=tid, agent=agent, tasks=Path(path).resolve().as_posix(),
                  until=t["claim"]["until"])
    return t["claim"]


def minutes(task, at):
    """How long the task has been held, over all its finished claims and the one ending `at`."""
    c, spent = task.get("claim") or {}, task.get("minutes", 0)
    if "at" not in c:
        return spent
    held = min(at, datetime.fromisoformat(c["until"])) - datetime.fromisoformat(c["at"])
    return spent + max(0, round(held.total_seconds() / 60))


def cost(path, tid, at=None):
    """$ of tokens under the task's current claim, or nothing; a transcript that can't be read never stops a task from ending."""
    import cost as tokens
    try:
        claim = load(path).get(tid, {}).get("claim")
        return claim and tokens.spent(Path(path).resolve().as_posix(), tid, claim, at)
    except (OSError, ValueError, KeyError) as exc:
        print(f"{tid}: cost not counted: {type(exc).__name__}: {exc}", file=sys.stderr)


def link(doc, tid, url):
    """Add a pull request's address to a task, so the dashboard shows it beside the task."""
    if tid not in doc["tasks"] or not re.fullmatch(r"https://[^\s\"'<>]+", url):
        raise SystemExit(f"no task {tid}" if tid not in doc["tasks"] else f"{url!r} is not an https address")
    prs = doc["tasks"][tid].setdefault("prs", [])
    if url not in prs:
        prs.append(url)


def has_lessons():
    """False for the task board installed alone."""
    return importlib.util.find_spec("lessons") is not None


def check_attempt(task, attempt):
    if (task.get("claim") or {}).get("attempt") != attempt or not attempt:
        raise SystemExit("missing or stale attempt; claim again after expiry")


def evidence_state(path, tid, task):
    """The evidence-ext verdict on a task with `acceptance`; nothing is valid without that extension."""
    if not (check := stackconfig.extension("check_evidence")):
        return "unchecked: evidence-ext is not installed (install.py --modules)"
    return check(path, tid, task)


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


def passed_check(path, tid, agent=None):
    """Run the task's own check outside the lock, in the folder the task is worked in; a failure is recorded and refuses the `done`."""
    task = load(path).get(tid, {})
    if hub.of(path) or not task.get("verify") or (st := claim_state(task)) and st[0] == "live" and agent != st[1]:
        return None
    where = work_folder(task)
    why, tail = taskcheck.run(task["verify"], where)

    def note(doc):
        t = doc["tasks"][tid]
        t["tries"], t["failed_check"] = t.get("tries", 0) + 1, f"{why}: {tail[-600:]}" if why else None
    edit_doc(path, note)
    eventlog.emit("taskgraph", "checked", task=tid, agent=agent, passed=not why, tasks=Path(path).resolve().as_posix())
    if why:
        raise SystemExit(f"{tid} is not done: its check `{task['verify']}` gave {why} in {where}\n{tail}")
    return task["verify"]


@hub.retried
def finish(path, tid, status, agent=None, at=None, attempt=None, work=None, note=None):
    """Set done / dropped / todo (release) and end the claim; an agent may not finish another's live claim.

    A shared task, or one with `acceptance`, also needs the current attempt; `done` on the latter needs its evidence to
    verify (README.md). `work` is the commit the shared branch moves to in the same step; `note` what shows a goal is met."""
    passed = passed_check(path, tid, agent) if status == "done" else None
    checked = verified(path, tid, agent, at, attempt) if status == "done" else None
    usd = cost(path, tid, at)
    with locked(path) as held:
        tasks = load(path)
        if tid not in tasks:
            raise SystemExit(f"no task {tid}")
        task = tasks[tid]
        # a shared list refuses a write that comes after a take-over, so a late one needs no undoing there
        before = json.dumps(tasks) if "acceptance" in task and not held.shared else None
        ended = at or held.now()
        st = claim_state(task, ended)
        if st and st[0] == "live" and agent != st[1]:
            raise SystemExit(f"{tid} is claimed by {st[1]} until {st[2]}; only they (or the owner, by editing) end it")
        if status == "done" and (checked is not None or "acceptance" in task) and task != checked:
            raise SystemExit(f"{tid} changed during verification; retry")
        if status == "done" and not held.shared and task.get("verify") != passed:
            raise SystemExit(f"{tid}: its check changed while it ran; retry")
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
        if spent := minutes(task, ended):
            task["minutes"] = spent
        if usd and st:
            task["cost"] = round(task.get("cost", 0) + usd, 2)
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


def problems(doc, path):
    """Everything wrong with a task list: its order and claims, its ambitions, and new tasks whose name says nothing."""
    old = doc.get("old_names", doc["tasks"])
    return check(doc["tasks"]) + ambitions.problems(doc) + [
        why for t, v in doc["tasks"].items() if names_checked(path) and t not in old and v.get("status", "todo") in ("todo", "running")
        and (why := name_problem(t, v))]


def deferred(task, today=None):
    """True while the owner's "later" holds: until its date, or until `ask` when it has none."""
    if task.get("status", "todo") != "todo" or not (put_off := task.get("later")):
        return False
    return not put_off["until"] or put_off["until"] > (today or now().date().isoformat())


def ready(tasks):
    """Todo tasks that can start and are not put off: those that hold up the most others first, then in file order."""
    _, holds = blocked(tasks)
    free = [t for t, v in tasks.items() if v.get("status", "todo") == "todo" and not deferred(v)
            and all(tasks.get(d, {}).get("status") == "done" for d in v.get("deps", []))]
    return sorted(free, key=lambda t: -holds.get(t, 0))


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


def after(doc, tid, ids):
    """Make a task wait for others: a comma-separated list, all of them in this list."""
    if tid not in doc["tasks"]:
        raise SystemExit(f"no task {tid}")
    deps = doc["tasks"][tid].setdefault("deps", [])
    deps += [d for d in filter(None, map(str.strip, ids.split(","))) if d not in deps]
    if bad := [p for p in check(doc["tasks"]) if p.startswith((f"{tid}: unknown", "cycle"))]:
        raise SystemExit("; ".join(bad))


def add(path, tid, what, serves=None, deps=None, command=None):
    """Add a todo task, with the ambition it serves, the tasks it waits for and its check; starts the task list when there is none."""
    start_list(path)

    def change(doc):
        if tid in doc["tasks"]:
            raise SystemExit(f"{tid} exists")
        if why := name_problem(tid, {"what": what}):
            if names_checked(path):
                raise SystemExit(why)
            doc.setdefault("old_names", []).append(tid)    # turning the rule on later leaves it alone
        doc["tasks"][tid] = {"what": what, "deps": [], "status": "todo"}
        if deps:
            after(doc, tid, deps)
        if serves:
            ambitions.serve(doc, tid, serves)
        if command:
            taskcheck.set_command(doc, tid, command)
        return not serves and [a for a, v in ambitions.view(doc).items() if v["state"] not in ("met", "retired")]
    return edit_doc(path, change)


def new_ambition(path, aid, confidence, what, asked):
    """Add or change an ambition; an agent may add one on the owner's words, or where the owner has switched that on."""
    agent = any(k.upper().startswith(m.upper()) for k in os.environ for m in CFG["agent_env_markers"])
    if what and agent and not asked and ambitions.known(load_doc(path), aid) not in load_doc(path).get("ambitions", {}) \
            and not stackconfig.setting("agent_ambitions", Path(path).resolve().parent):
        raise SystemExit('ambitions are the owner\'s: add --asked "<their words>" if they asked for this one. Big work of your own is a task: `add <id> <what>`. '
                         "They can let agents add ambitions with `agentroof settings agent_ambitions=on`")
    return edit_doc(path, ambitions.set_ambition, aid, confidence, what, asked)


def options(words, *names):
    """(the words before the first `--name`, {name: its words}) for the names given."""
    said, now = {None: []}, None
    for w in words:
        if w in names:
            now = w
            said[now] = []
        else:
            said[now].append(w)
    return " ".join(said.pop(None)), {k[2:]: " ".join(v) for k, v in said.items()}


def decide(path, tid, words):
    """Record the owner's answer on the task, and as a row in the project's decisions.md when there is one; returns that row's id."""
    asked = edit_doc(path, questions.decide, tid, words)
    eventlog.emit("taskgraph", "decided", task=tid, tasks=Path(path).resolve().as_posix())
    book, n = Path(path).with_name("decisions.md"), None
    if book.is_file():
        with locked(path, pull=False):
            text, n = questions.row(book.read_text(encoding="utf-8"), asked, words, f"the answer task {tid} waited for", "tasks.json")
            write_atomic(book, text)
    return n


def share(path, url, branch="main"):
    """Put this task list in the repo at `url`, beside its `branch`; from then on every write goes there first."""
    path = Path(path)
    doc = load_doc(path)
    if doc.get("hub"):
        raise SystemExit(f"already shared at {doc['hub']['url']}")
    if hub.git(path.parent, "ls-files", "--", path.name):
        raise SystemExit(f"{path} is committed in its repo: untrack and ignore it first, or every branch carries a copy")
    doc["hub"] = hub.checked(url, branch)
    for t in doc["tasks"].values():
        t.pop("verify", None)       # another computer must not run it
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


def main(argv):
    if len(argv) < 2 or {"-h", "--help"} & set(argv):
        raise SystemExit(__doc__)
    path, cmd = argv[0], argv[1]
    if cmd == "add":
        what, said = options(argv[3:], "--for", "--after", "--check")
        if loose := add(path, argv[2], what, said.get("for"), said.get("after"), said.get("check")):
            print(f"{argv[2]} serves no ambition; if it should: `serve {argv[2]} <one of {', '.join(loose)}>`")
        return
    if cmd == "goal":
        gid = set_goal(path, " ".join(argv[2:]))
        if "done_when" not in load_doc(path)["ambitions"][gid]:
            print(f"{gid} is set. If you are the owner, open this folder in your agent and say: use devloop, work on {gid}.")
            print(f"For the agent: a rough aim needs no approval. Break it into tasks (`add <id> <what> --for {gid} --after <id>`), work them, add more as you learn, "
                  f"and close it with `met {gid} <what shows it>`; ask the owner only what is theirs to decide (`ask`)")
            return
        print(f"{gid} is set. If you are the owner, open this folder in your agent and say: use devloop, plan {gid}.")
        print(f"For the agent: 1-3 tasks, each with `add <id> <what>` (a name like `measure-page-speed`, then one line) and `serve <id> {gid}`; show the owner the plan; "
              f"on their yes, `approve {gid} \"<their words>\"`")
        return
    if cmd in ("share", "join"):
        {"share": share, "join": join}[cmd](path, *argv[2:4])
        if not hub.gated(hub.of(path)):
            print("found no required check on that branch, so `land` would let untested work in: tools/docs/tasks.md, Shared list")
        return
    if cmd in ("next", "plan", "blocked", "check", "claims", "ambitions", "goals") and hub.of(path):
        try:
            with locked(path):
                pass
        except SystemExit as exc:
            print(f"this computer's copy may be old: {exc}", file=sys.stderr)
    tasks = load(path)
    if cmd == "check":
        print("\n".join(problems(load_doc(path), path)) or "ok")
    elif cmd == "ambitions":
        for aid, a in ambitions.view(load_doc(path)).items():
            print(f"{aid} [{a['state']}, confidence {a['confidence']}] {a['done']}/{a['total']} goals: {a['what']}")
            if done_when := (g := load_doc(path)["ambitions"][aid]).get("done_when"):
                print(f"    done when: {done_when} | limits: {g['limits']}" + (f" | under: {g['under']}" if "under" in g else ""))
            for t in a["goals"]:
                print(f"    {t} {tasks[t].get('status', 'todo')}: {tasks[t].get('what', '')}")
    elif cmd == "ambition":
        what, said = options(argv[4:], "--asked")
        print(new_ambition(path, argv[2], argv[3], what or None, said.get("asked")))
    elif cmd == "number":
        print("\n".join(f"{a} is now {b}" for a, b in edit_doc(path, ambitions.number).items()) or "every ambition has a number")
    elif cmd == "after":
        edit_doc(path, after, argv[2], ",".join(argv[3:]))
    elif cmd == "retire":
        edit_doc(path, ambitions.retire, argv[2], " ".join(argv[3:]) or "no reason given")
    elif cmd == "approve":
        approve(path, argv[2], " ".join(argv[3:]))
    elif cmd == "met" and "done_when" not in load_doc(path).get("ambitions", {}).get(argv[2], {}):
        edit_doc(path, ambitions.reached, argv[2], " ".join(argv[3:]))
    elif cmd == "met":
        finish(path, f"{argv[2]}-check", "done", argv[3], attempt=argv[4], note=" ".join(argv[5:]))
    elif cmd == "verify":
        edit_doc(path, taskcheck.set_command, argv[2], " ".join(argv[3:]))
    elif cmd == "answer":
        import lessons
        edit_doc(path, lessons.answer, argv[2], argv[3], " ".join(argv[4:]), work_folder(tasks.get(argv[2], {})))
    elif cmd == "theirs":
        import lessons
        edit_doc(path, lessons.theirs, argv[2], argv[3], argv[4:], work_folder(tasks.get(argv[2], {})))
    elif cmd == "checked":
        import lessons
        edit_doc(path, lessons.look, argv[2], argv[3], argv[4:])
    elif cmd == "link":
        edit_doc(path, link, argv[2], argv[3])
    elif cmd == "serve":
        edit_doc(path, ambitions.serve, argv[2], argv[3])
    elif cmd == "ask":
        what, said = options(argv[4:], "--options", "--pick")
        edit_doc(path, questions.ask, argv[2], *(argv[3:4] or [""]), what, said.get("options", ""), said.get("pick", ""))
    elif cmd == "decide":
        decide(path, argv[2], " ".join(argv[3:]))
    elif cmd == "later":
        edit_doc(path, questions.later, argv[2], " ".join(argv[3:]))
    elif cmd == "note":
        edit_doc(path, planpage.note, argv[2], " ".join(argv[3:]))
    elif cmd == "page":
        page = planpage.refresh(path, load_doc(path), start=True)
        with suppress(ImportError):    # the task board installed alone has no tidy
            import tidy
            tidy.hide(page)
        print(page)
    elif cmd == "goals":
        print("\n".join(ambitions.goals_check(load(path), Path(argv[2]).read_text(encoding="utf-8"))) or "goals ok")
    elif cmd == "next":
        for t in ready(tasks):
            print(f"{t} [{tasks[t].get('owner', 'agent')}]: {tasks[t].get('what', '')}")
    elif cmd == "plan":
        only = set(ambitions.view(load_doc(path)).get(argv[2], {}).get("goals", [])) if len(argv) > 2 else set(tasks)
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
        for a in [a for t in (*tasks[argv[2]].get("deps", []), argv[2]) for a in tasks.get(t, {}).get("answers", [])] if cmd == "claim" else ():
            print(f"the owner was asked \"{a['asked']}\" and said on {a['on']}: {a['said']}")
        if cmd == "claim" and has_lessons():
            import lessons
            if said := own_folder(path, argv[2], argv[3]):
                print(said)
            doc = load_doc(path)
            found = edit_doc(path, lessons.ask, argv[2], Path(path).resolve().parent, work_folder(doc["tasks"][argv[2]]))
            if said := lessons.brief(doc, argv[2], found):
                print(said)
    elif cmd == "release":
        finish(path, argv[2], "todo", argv[3], attempt=(argv[4:5] or [None])[0])
    elif cmd in ("done", "drop"):
        if cmd == "done" and has_lessons() and argv[2] in tasks:
            import lessons
            if left := lessons.not_ready(Path(path).resolve().parent, argv[2], tasks[argv[2]], work_folder(tasks[argv[2]]), tasks):
                raise SystemExit("\n".join([f"{argv[2]} is not done:", *left]))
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
