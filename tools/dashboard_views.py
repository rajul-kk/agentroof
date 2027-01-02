"""What the dashboard shows of each project, job and machine, as plain data read from the records (docs/dashboard.md)."""
import contextlib
import os
import re
import sqlite3
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import agents
import ambitions
import codegraph
import eventlog
import handoffs
import proc
import questions
import receipts
import separation
import services
import slots
import stackconfig
import taskgraph
import tidy

T3_DATA = Path.home() / ".t3" / "userdata"
BOOKKEEPING = ("services", "taskgraph", "resume", "inbox", "owner", "agents", "handoffs", "receipt", "stop-guard", "bench")  # event-log jobs that are not runs
STARTS = {"granted", "started"}
TURN_END = timedelta(minutes=10)    # a session file is still touched minutes after its last turn
T3_GOING = ("queued", "preparing", "starting", "running", "waiting")    # a run that has not ended


def core_ps_rows(now):
    rows = []
    sources = [
        ("agents", lambda: [("agent", n, "", f"down until {downs[n]['until']}" if n in downs else "in service",
                             f"{', '.join(e['roles'])} via {e['channel'] or '?'}")
                            for downs in [agents.downs(now)] for n, e in sorted(agents.registry().items())]),
        ("handoffs", lambda: [("handoff", h, "", handoffs.state(x, now),
                               f"{x['agent']} {x['kind']}" + (f" for {x['task']}" if x.get("task") else ""))
                              for h, x in sorted(handoffs.load().items()) if x["state"] in handoffs.OPEN]),
        ("jobs", lambda: [("job", h["job"], "", h.get("stale", "overdue, reserved" if h.get("overdue") else "running"),
                           f"{h['cls']} slot {h['id']}, {h['ram_gb']:g} GB")
                          for h in slots.holders(slots.ROOT, prune=False)]),
        ("queue", lambda: [("queued", t["job"], "", "waiting", f"{t['cls']} {t['ram_gb']:g} GB")
                           for t in slots.waiting(slots.ROOT)]),
        ("services", lambda: [("service", n, "", s, "") for n, s in sorted(services.view(now).items())]),
    ]
    for name, fn in sources:
        try:
            rows.extend(fn())
        except Exception as exc:  # noqa: BLE001
            rows.append(("error", name, "", "error", f"{type(exc).__name__}: {exc}"))
    return [{"kind": r[0], "id": r[1], "project": r[2], "state": r[3], "detail": r[4]} for r in rows]


def upkeep(path, doc, now=None):
    """Loose ends a session should tidy in one project: goals out of step, idle ambitions, lapsed claims, old records."""
    out, tasks = [], doc["tasks"]
    goals = path / "goals.md"
    if goals.is_file():
        out += ambitions.goals_check(tasks, goals.read_text(encoding="utf-8", errors="replace"))
    for aid, a in ambitions.view(doc).items():
        if a["state"] == "needs-hash-out":
            out.append(f"Ambition {aid} has no open tasks: break it into the next ones, or close it with `met`")
        elif a["state"] == "goals-done":
            out.append(f"Every task for ambition {aid} is done: add the next ones, or close it with `met`")
    if named := [a for a in doc.get("ambitions", {}) if not re.fullmatch(r"(a|goal)\d+", a)]:
        out.append(f"Ambitions without a number: {', '.join(named)}. `devloop.py number` gives them one")
    for tid, t in tasks.items():
        claim, status = taskgraph.claim_state(t, now), t.get("status", "todo")
        if status == "todo" and taskgraph.for_owner(t) and not questions.kind(t):
            out.append(f"{tid} waits on the owner without saying what for: `ask {tid} <kind> <question>`")
        if claim and claim[0] == "expired" and status in ("todo", "running"):
            out.append(f"{tid}: the claim by {claim[1]} ran out at {claim[2][:16]}: renew it or release it")
        elif status == "running" and not claim:
            out.append(f"{tid} is marked running but nobody holds it: claim it or set it back to todo")
    log, hand = path / "context.md", path / "handoff.md"
    if log.is_file():
        if hand.is_file() and log.stat().st_mtime - hand.stat().st_mtime > 2 * 86400:
            when = datetime.fromtimestamp(hand.stat().st_mtime).strftime("%d %b")
            out.append(f"handoff.md was last written {when} and the log has moved on since: bring it up to date")
    return out + tidy.too_long(path)


IDLE_MIN = 10    # one long command can keep a session's transcript still for this long


def queued_jobs(events, holders, waiting):
    """Each job that runs or waits now: {job, running, task, agent, dir}, as its `queued` event names them."""
    running, live = {h["id"] for h in holders}, {t["id"] for t in [*holders, *waiting]}
    return [{"running": e["run"] in running, **{k: e.get(k) for k in ("job", "task", "agent", "dir")}}
            for e in events if e.get("event") == "queued" and e.get("run") in live]


def doing(tid, tasks, folder, jobs, idle):
    """(what moves a held task: job, queued, agent or quiet; its job's name). A job is the task's when it names it, or when its
    agent holds no other task here."""
    me = tasks[tid]["claim"]["agent"].split(":")[-1][:8]
    alone = sum(bool(t["claim"]) and t["claim"]["live"] and t["claim"]["agent"].split(":")[-1][:8] == me for t in tasks.values()) == 1
    mine = [j for j in jobs if j["dir"] and Path(j["dir"]).is_relative_to(folder)
            and (j["task"] == tid if j["task"] else alone and (j["agent"] or "")[:8] == me)]
    if mine:
        job = max(mine, key=lambda j: j["running"])
        return "job" if job["running"] else "queued", job["job"]
    known = re.fullmatch(r"[0-9a-f]{8}", me)    # an agent of another tool leaves no transcript to go by
    return "quiet" if known and idle.get(me, IDLE_MIN) >= IDLE_MIN else "agent", ""


def project_view(path, now=None, jobs=(), idle=None):
    """One project's tasks, each with the state the page shows (done, dropped, running, later, you, ready or waiting),
    what is stuck and the loose ends to tidy."""
    path = Path(path)
    out = {"name": stackconfig.CFG["names"].get(path.as_posix(), path.name), "path": path.as_posix(), "tasks": {}, "ambitions": {}, "problems": [],
           "stuck": [], "upkeep": []}
    if not (path / "tasks.json").is_file():
        return out
    try:
        doc = taskgraph.load_doc(path / "tasks.json")
        tasks = doc["tasks"]
        ready, graph = set(taskgraph.ready(tasks)), (path / "tasks.json").resolve().as_posix()
        out_for_review = {h.get("task") for h in handoffs.load().values()
                          if h["state"] in handoffs.OPEN and h["kind"] == "review" and h.get("graph") in (None, graph)}
        for tid, t in tasks.items():
            claim, status = taskgraph.claim_state(t, now), t.get("status", "todo")
            live = bool(claim) and claim[0] == "live"
            if status != "todo":
                state = status
            elif live:
                state = "running"
            elif taskgraph.deferred(t):
                state = "later"
            elif tid not in ready:
                state = "waiting"
            else:
                state = "you" if taskgraph.for_owner(t) else "ready"
            out["tasks"][tid] = {
                "state": state, "what": t.get("what", ""), "deps": t.get("deps", []), "uses": t.get("uses", []),
                "serves": t.get("serves", []), "ended_by": t.get("ended_by", ""),
                "decision": t.get("decision", ""), "ask": {**t.get("ask", {}), "kind": questions.kind(t)} if taskgraph.for_owner(t) else None,
                "answers": t.get("answers", []), "step": t.get("step"), "later": t.get("later"), "prs": t.get("prs", []), "minutes": t.get("minutes", 0), "cost": t.get("cost", 0),
                "verify": t.get("verify"), "failed_check": t.get("failed_check"), "asked": t.get("asked", {}),
                "review": state == "running" and (t.get("step") == "check" or bool(t.get("prs")) or tid in out_for_review),
                "claim": {"agent": claim[1], "until": claim[2], "live": live, "since": t["claim"].get("at")} if claim else None}
        for tid, t in out["tasks"].items():
            if t["state"] == "running" and not t["review"]:
                t["doing"], t["job"] = doing(tid, out["tasks"], path, jobs, idle or {}) if t["claim"] and t["claim"]["live"] else ("nobody", "")
        out["ambitions"] = {aid: {**{k: a[k] for k in ("what", "confidence", "state", "goals")},
                                  **{k: doc["ambitions"][aid].get(k) for k in ("done_when", "limits", "under")},
                                  "yes": tasks.get(f"{aid}-ok", {}).get("note"), "evidence": doc["ambitions"][aid].get("evidence") or tasks.get(f"{aid}-check", {}).get("note")}
                            for aid, a in ambitions.view(doc).items()}
        out["problems"] = taskgraph.problems(doc, path / "tasks.json")
        out["stuck"] = taskgraph.waves(tasks)[1]
        out["upkeep"] = upkeep(path, doc, now)
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


def timeline(events, holders, now, ratios=None, hours=24):
    """Runs started or ended in the last `hours`, oldest first: {job, start, end, state, note, due}. A run still going
    past its slot's expected minutes (stretched by the class's measured actual/expected ratio, never shrunk, so a
    fast class raises no early alarm) is overdue."""
    cut = (now - timedelta(hours=hours)).isoformat(timespec="seconds")
    runs, going = [], {}
    for e in events:
        job, ev = str(e.get("job", "")), e.get("event")
        if job in BOOKKEEPING or job.startswith("timer") or e.get("t", "") < cut:
            continue
        if ev in STARTS:
            going.setdefault(job, {"job": job, "start": e["t"], "end": None, "state": "running", "note": "", "due": None})
        elif ev in eventlog.FINISHED:
            failed = ev == "failed" or e.get("verdict") == "FAIL" or (
                ev in ("end", "run-end") and str(e.get("rc", "0")) not in ("0", "changed"))
            note = e.get("verdict") or (f"rc {e['rc']}" if "rc" in e else ev)
            runs.append({**going.pop(job, {"job": job, "start": None}), "end": e["t"],
                         "state": "failed" if failed else "ok", "note": str(note), "verdict": e.get("verdict"),
                         "due": None})
    ended = {r["job"]: r["end"] for r in runs}
    for h in holders:
        if h.get("stale") == "process gone" or ended.get(h["job"], "") >= h["start"]:
            going.pop(h["job"], None)
            continue
        r = going.pop(h["job"], None) or {"job": h["job"], "start": h["start"], "end": None, "state": "running",
                                          "note": "", "due": None}
        due = datetime.fromisoformat(h["start"]) + timedelta(
            minutes=float(h["expected_min"]) * max(1.0, (ratios or {}).get(h["cls"], 1.0)))
        r.update(due=due.isoformat(timespec="seconds"), note=f"{h['cls']} slot",
                 state="overdue" if now > due else "running")
        runs.append(r)
    runs += going.values()
    return sorted(runs, key=lambda r: r["start"] or r["end"])


def folder_gb(path):
    """Disk space of a folder in GB, links and junctions not followed."""
    total, todo = 0, [str(path)]
    while todo:
        with contextlib.suppress(OSError), os.scandir(todo.pop()) as entries:
            for e in entries:
                st = e.stat(follow_symlinks=False)
                if e.is_symlink() or getattr(st, "st_file_attributes", 0) & 0x400:     # a junction or other reparse point
                    continue
                if e.is_dir(follow_symlinks=False):
                    todo.append(e.path)
                else:
                    total += st.st_size
    return round(total / 2 ** 30, 1)


def sharing(events, holders, paths, rows=None):
    """Who has the memory now: each queued job with its project, what it reserved and what it uses, then the biggest other programs.

    None when the system lists no processes."""
    rows = proc.processes() if rows is None else rows
    if not rows:
        return None
    where = {e["job"]: e["dir"] for e in events if e.get("event") == "queued" and e.get("dir")}
    used, jobs, taken = {r[0]: r[3] for r in rows}, [], set()
    for h in holders:
        pids = proc.tree(h["pid"], rows)
        taken |= pids
        at = Path(where[h["job"]]) if h["job"] in where else None
        home = [p for p in paths if at and (at == Path(p) or Path(p) in at.parents)]
        jobs.append({"job": h["job"], "project": max(home, key=len, default=""), "cls": h["cls"], "reserved_gb": h["ram_gb"],
                     "used_gb": round(sum(used.get(p, 0) for p in pids), 1)})
    return {"jobs": jobs, "programs": [{"name": n.removesuffix(".exe"), "count": c, "gb": gb}
                                       for n, c, gb in proc.by_program([r for r in rows if r[0] not in taken], 6)]}


def learning_view(now=None):
    """The learning log in numbers: open lessons, repeats, automatic checks, job estimates, and eight weekly counts."""
    import learn
    rep, recs, now = learn.report(), learn.records(), now or learn.now()
    weeks, again = [], learn.repeats(recs)
    for i in range(8, 0, -1):
        lo, hi = (now - timedelta(weeks=i)).isoformat(), (now - timedelta(weeks=i - 1)).isoformat()
        got = [r for r in recs if lo <= r.get("t", "") < hi]
        weeks.append({"start": lo[:10], "found": sum(r.get("kind") == "incident" for r in got),
                      "repeats": sum(lo <= r["t"] < hi for r in again),
                      "lessons": sum(r.get("kind") == "decision" and r.get("outcome") in ("lint", "widened")
                                     for r in got)})
    return {"open": len(rep["open"]), "oldest_days": rep["oldest_days"], "repeats": sum(rep["repeats"].values()),
            "hits": sum(rep["hits"].values()), "enforced": rep["enforced"], "make_check": rep["make_check"],
            "timing": rep["timing"], "weeks": weeks}


def t3_query(root, sql):
    """Rows from T3 Code's own database, read-only; a private schema, so any change or absence gives []."""
    try:
        con = sqlite3.connect(f"file:{(root / 'statev2.sqlite').as_posix()}?mode=ro", uri=True, timeout=1)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()
    except (OSError, sqlite3.Error):
        return []


def t3_threads(root=T3_DATA):
    """{"env", "threads": {session prefix: {"id", "title"}}}, or {} without T3 Code."""
    try:
        env = (root / "environment-id").read_text(encoding="utf-8").strip()
    except OSError:
        return {}
    rows = t3_query(root, "SELECT json_extract(p.payload_json, '$.nativeThreadRef.nativeId'), t.thread_id, t.title "
                          "FROM orchestration_v2_projection_provider_threads p "
                          "JOIN orchestration_v2_projection_threads t ON t.thread_id = p.thread_id "
                          "WHERE t.deleted_at IS NULL")
    return {"env": env, "threads": {str(n)[:8]: {"id": tid, "title": title} for n, tid, title in rows if n}}


def t3_runs(root=T3_DATA):
    """{thread id: its title, model, folder, the thread it is a helper of, its last run and whether it has an open question}."""
    keys = ("title", "model", "cwd", "parent", "status", "started", "ended", "asking")
    return {r[0]: dict(zip(keys, r[1:])) for r in t3_query(root, """
        SELECT t.thread_id, t.title, json_extract(t.payload_json, '$.modelSelection.model'),
               coalesce(json_extract(t.payload_json, '$.worktreePath'), p.workspace_root),
               CASE json_extract(t.payload_json, '$.lineage.relationshipToParent')
                    WHEN 'subagent' THEN json_extract(t.payload_json, '$.lineage.parentThreadId') END,
               r.status, r.requested_at, r.completed_at,
               EXISTS (SELECT 1 FROM orchestration_v2_projection_runtime_requests q WHERE q.thread_id = t.thread_id AND q.status = 'pending')
        FROM orchestration_v2_projection_threads t
        LEFT JOIN projection_projects p ON p.project_id = t.project_id
        LEFT JOIN orchestration_v2_projection_runs r ON r.thread_id = t.thread_id AND r.ordinal =
             (SELECT max(ordinal) FROM orchestration_v2_projection_runs WHERE thread_id = t.thread_id)
        WHERE t.deleted_at IS NULL AND t.archived_at IS NULL""")}


def threads_view(t3, runs, sessions, projects, costs, events, now=None):
    """One row per agent thread active in the last 24 hours or holding a task, those that need someone first. A helper's
    cost goes to the thread that started it, and a session outside T3 Code is a row of its own."""
    now = (now or datetime.now()).astimezone()
    rows, home = {}, {}

    def top(tid):
        while runs.get(tid, {}).get("parent") in runs:
            tid = runs[tid]["parent"]
        return tid

    for tid, r in runs.items():
        if not r["parent"]:
            going = r["status"] in T3_GOING
            rows[tid] = {"id": tid, "title": r["title"], "model": r["model"], "cwd": r["cwd"], "since": r["started"] if going else r["ended"] or r["started"],
                         "state": "asking" if r["asking"] else "working" if going else "failed" if r["status"] == "failed" else "idle"}
    for sid, th in t3.get("threads", {}).items():
        if top(th["id"]) in rows:
            home[sid] = top(th["id"])
    for s in sessions:
        last, row = now - timedelta(minutes=s["idle_min"]), rows.setdefault(home.get(s["sid8"], s["sid8"]), {
            "id": None, "title": s["sid8"], "model": None, "cwd": s["cwd"], "state": "idle", "since": None})
        if row["state"] in ("idle", "failed") and (not row["since"] or last - _when(row["since"]) > TURN_END):    # resumed outside T3 Code
            row.update(state="working" if s["idle_min"] < 2 else "idle", since=last.isoformat(timespec="minutes"), cwd=s["cwd"] or row["cwd"])
    for sid, usd in costs.items():
        if row := rows.get(home.get(sid, sid)):
            row["cost"] = round(row.get("cost", 0) + usd, 2)
    for p in projects:
        for tid, t in p["tasks"].items():
            sid = t["claim"]["agent"].split(":")[-1][:8] if t["claim"] and t["claim"]["live"] else None
            if row := rows.get(home.get(sid, sid)):
                row.setdefault("tasks", []).append({"project": p["path"], "id": tid})
                if row["state"] == "idle" and t.get("doing") in ("job", "queued"):
                    row["state"] = "job"
    for e in events:
        row = rows.get(home.get(e.get("session"), e.get("session")))
        if row and row["since"] and e.get("job") == "stop-guard" and e["event"] == "stopped" and row["state"] in ("idle", "job"):
            if abs(datetime.fromisoformat(e["t"]).astimezone() - _when(row["since"])) < TURN_END:    # its last turn ended with it
                row["said"] = e["reason"]
    keep = [r for r in rows.values() if r.get("tasks") or r["state"] in ("asking", "working") or r["since"] and now - _when(r["since"]) < timedelta(days=1)]
    order = ("asking", "failed", "working", "job", "idle")
    return sorted(keep, key=lambda r: (order.index(r["state"]), -_when(r["since"]).timestamp() if r["since"] else 0))


def _when(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone()


def alerts(snap):
    """What a desktop alert may announce, each under an id that stays the same while it is open."""
    out = [{"id": x["id"], "text": f"Question from {Path(x['source']).name}: {x['text'][len(x['source']) + 2:]}"}
           for x in snap["inbox"]["decisions"]]
    out += [{"id": f"you:{p['path']}:{tid}", "text": f"{p['name']}: {tid} is waiting for you"}
            for p in snap["projects"] for tid, t in p["tasks"].items() if t["state"] == "you"]
    out += [{"id": x["id"], "text": x["text"]} for x in snap["inbox"]["blockers"]
            if x["kind"] in ("agent_down", "expired_handoff")]
    out += [{"id": f"run:{r['job']}:{r['end'] or r['start']}:{r['state']}",
             "text": f"{r['job']}: " + {"failed": "failed", "overdue": "is past its expected end"}.get(
                 r["state"], "result") + (f" ({r['note']})" if r["note"] else "")}
            for r in snap["timeline"] if r["state"] in ("failed", "overdue") or r.get("verdict")]
    return out


def repo_of(path):
    """The git repo of a project: its folder, or the only repo directly inside it, else None."""
    path = Path(path).resolve()
    if (path / ".git").exists():
        return path
    inside = [g.parent for g in path.glob("*/.git")]
    return inside[0] if len(inside) == 1 else None


def code_health(path, cache, events):
    """A git project's code-graph counts (rescanned when its commit or Python files change), last untangle passes and speed checks,
    or {"none": why there are none}."""
    path = repo_of(path)
    if path is None:
        return {"none": "This folder is not a git repository and does not hold exactly one, so there is no code history to check."}
    try:
        head = codegraph.git(path, "rev-parse", "--verify", "HEAD").strip()
    except subprocess.CalledProcessError:
        return {"none": "This repository has no commit yet."}
    if not codegraph.py_files(path):
        return {"none": "This repository has no Python files, and the scan reads only Python."}
    key = (head, codegraph.stamp(path))
    if cache.get(path, (None,))[0] != key:
        r = codegraph.analyse_at(path)
        cache[path] = (key, codegraph.tally(r), [{k: f[k] for k in ("file", "role", "notes")}
                                                 for f in sorted(separation.files(path, r), key=lambda f: -len(f["notes"])) if f["notes"]])
    passes = [{"t": r["t"], **r["graph"]} for r in eventlog.tail(0, receipts.LOG, tail_bytes=1 << 22)
              if r.get("job") == "receipt" and r.get("event") == "untangle" and r.get("repo") == str(path)
              and "before" in r.get("graph", {})]
    speed = [{"t": r["t"], "verdict": r["event"], **{k: r[k] for k in ("name", "seconds", "peak_gb")}}
             for r in events if r.get("job") == "bench" and r.get("repo") == str(path)]
    return {"now": cache[path][1], "look": cache[path][2], "passes": passes[-5:], "speed": speed[-5:]}


def commits(root, tid, limit=20):
    """Commits whose message names `tid` as a whole word, in the project's repo or else the repos one level below it."""
    word = re.compile(rf"(?<![\w-]){re.escape(tid)}(?![\w-])", re.IGNORECASE)

    def log(repo):
        # git's fixed-string grep finds candidates on every build (-P needs PCRE); the word match is done here
        r = subprocess.run(["git", "-C", str(repo), "log", "--all", "-F", "-i", f"--grep={tid}", "-n", str(10 * limit),
                            "--date=short", "--format=%h%x09%ad%x09%s%x1f%B%x00"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=10)
        recs = [rec.strip("\n").split("\x1f", 1) for rec in r.stdout.split("\x00") if "\x1f" in rec]
        return r.returncode, [dict(zip(("sha", "date", "subject", "repo"), [*head.split("\t", 2), repo.name]))
                              for head, msg in recs if head.count("\t") >= 2 and word.search(msg)]
    try:
        rc, found = log(root)
        if rc != 0:
            found = [c for d in sorted(root.iterdir()) if (d / ".git").exists() for c in log(d)[1]]
    except (OSError, subprocess.SubprocessError):
        return []
    return found[:limit]


def settings_form():
    """What the settings box offers: each setting's words and values, the machine's choices and each project's own."""
    cfg = stackconfig.load()
    values = {k: v for k, (v, _) in stackconfig.SETTINGS.items()}
    own = {k: {n: v for n, v in p.items() if n in values} for k, p in cfg["projects"].items()}
    return {"words": {k: what for k, (_, what) in stackconfig.SETTINGS.items()}, "values": values, "machine_only": stackconfig.MACHINE_ONLY,
            "defaults": {k: v[0] for k, v in values.items()}, "machine": {k: v for k, v in cfg["settings"].items() if k in values}, "projects": own}


def loop_form():
    """What the loop picker offers: the current preset and steps, each preset's steps and the review modes."""
    cfg = stackconfig.load()
    try:
        stackconfig.loop_steps(cfg, strict=True)
        preset = cfg["loop"].get("preset", "full")
    except ValueError:
        preset = "full"
    return {"preset": preset, "steps": stackconfig.loop_steps(cfg),
            "presets": {k: {**stackconfig.LOOP_STEPS, **v} for k, v in stackconfig.LOOP_PRESETS.items()},
            "review": stackconfig.REVIEW_MODES}
