"""The dashboard's snapshots, kept fresh behind the requests, and the one record it writes: the owner's answers (docs/dashboard.md)."""
import argparse
import re
import threading
import time
from datetime import datetime
from pathlib import Path

import cost
import detection
import eventlog
import flags
import graphview
import lessons
import loop
import questions
import ready
import resume
import slots
import stackconfig
import taskgraph
from dashboard_views import (alerts, code_health, commits, core_ps_rows, folder_gb, learning_view, loop_form, project_view, settings_form, repo_of,
                             queued_jobs, sharing, t3_runs, t3_threads, threads_view, timeline)

FRESH_S, STALE_S = 30, 120
DISK_S = 3600      # measuring every project's folder reads the disk for some 15 s


def _guarded(errors, name, fn, default):
    """fn(), or `default` with the error recorded under `name`, so one bad source leaves the rest of the view."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        errors[name] = f"{type(exc).__name__}: {exc}"
        return default


class State:
    """Snapshots: task files are read on every call, slow machine discovery is cached and renewed behind it."""

    def __init__(self, tasks_path=None, scan_code=True):
        self.tasks_path = tasks_path or stackconfig.CFG["tasks"]
        self._lock, self._busy, self._slow = threading.Lock(), False, None
        self._events, self._replies = (None, []), {}
        self._scan, self._code, self._code_lock, self._code_cache, self._disk = scan_code, {}, threading.Lock(), {}, {}
        self._day, self._day_replies = {}, {}

    def events(self):
        """The event log's tail, read again only when the file has changed (each poll would read a megabyte)."""
        try:
            st = Path(eventlog.LOG).stat()
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            key = None
        if key is None or key != self._events[0]:
            self._events = (key, eventlog.tail(0))
        return self._events[1]

    @property
    def warm(self):
        return self._slow is not None

    def _discover(self):
        det = detection.detect(include_processes=False)
        health = loop.status(argparse.Namespace(tasks=self.tasks_path), scan=False,
                             only=("timer", "memory", "skills", "learning"))
        errors = dict(det["sources_errors"])
        self._slow = (time.monotonic(), {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "project_paths": [p["path"] for p in det["projects"] if p["has_tasks"] or p["has_handoff"]],
            "machine": det["machine"],
            "config": {k: det["config"][k] for k in ("autonomy", "loop", "modules", "configured", "path")},
            "sessions": [{k: s[k] for k in ("sid8", "cwd", "idle_min")} for s in det["threads"]["sessions"]],
            "loop_form": loop_form(),
            "settings_form": settings_form(),
            "errors": errors,
            "health": health,
            "learning": _guarded(errors, "learning", learning_view, None),
            "t3": t3_threads(),
            "t3_runs": t3_runs(),
            "costs": _guarded(errors, "costs", lambda: self._costs([p["path"] for p in det["projects"] if p["has_tasks"]]), {}),
            "sharing": _guarded(errors, "sharing", lambda: sharing(
                self.events(), slots.holders(slots.ROOT, prune=False), [p["path"] for p in det["projects"]]), None)
            or (self._slow and self._slow[1]["sharing"]),      # the last good reading
        })
        if self._scan and self._code_lock.acquire(blocking=False):
            threading.Thread(target=self._scan_code, args=(self._slow[1]["project_paths"],), daemon=True).start()

    def _costs(self, paths):
        """{project: {task: $ so far under its current claim}}."""
        out = {}
        for p in paths:
            graph = (Path(p) / "tasks.json").resolve()
            claims = {tid: t["claim"] for tid, t in taskgraph.load(graph).items() if t.get("claim")}
            out[p] = {tid: cost.spent(graph.as_posix(), tid, c, events=self.events(), cache=self._replies) or 0 for tid, c in claims.items()}
        return out

    def _scan_code(self, paths):
        """The day's cost of each thread and each project's code health, off the request path (both take seconds), one scan at a time."""
        try:
            self._day = _guarded(self._slow[1]["errors"], "day", lambda: cost.last_day(resume.transcripts(), self._day_replies), self._day)
            out = {}
            for p in paths:
                try:
                    out[p] = code_health(p, self._code_cache, self.events())
                except Exception as exc:  # noqa: BLE001
                    out[p] = {"error": f"{type(exc).__name__}: {exc}"}
            self._code = out
            for p in paths:
                if time.monotonic() - self._disk.get(p, (-DISK_S, 0))[0] >= DISK_S:
                    self._disk[p] = (time.monotonic(), folder_gb(p))
        finally:
            self._code_lock.release()

    def _renew(self):
        try:
            self._discover()
        finally:
            self._busy = False

    def slow(self, refresh=False):
        """Cached discovery; a copy past FRESH_S is served while a new one is built, one past STALE_S is not."""
        with self._lock:
            age = time.monotonic() - self._slow[0] if self._slow else None
            if refresh or age is None or age > STALE_S:
                self._discover()
            elif age > FRESH_S and not self._busy:
                self._busy = True
                threading.Thread(target=self._renew, daemon=True).start()
            return self._slow[1]

    def inbox(self, graphs):
        if stackconfig.CFG["orchestration"] and (ext_inbox := stackconfig.extension("inbox")):
            return ext_inbox(graphs=graphs)
        _, buckets, _ = loop.core_inbox_items(graphs)
        extra = loop.core_blockers(graphs)
        return {"decisions": buckets["decisions"], "blockers": buckets["blockers"] + extra["blockers"], "budgets": [],
                "flags": extra["flags"], "errors": buckets["errors"] + extra["errors"]}

    def ps(self, graphs=None):
        now = datetime.now()
        if stackconfig.CFG["orchestration"] and (work := stackconfig.extension("work")):
            return [dict(zip(("kind", "id", "project", "state", "detail"), r)) for r in work(now, graphs)]
        return core_ps_rows(now)

    def snapshot(self, refresh=False):
        slow = self.slow(refresh)
        errors, now = dict(slow["errors"]), datetime.now()
        idle = {s["sid8"]: s["idle_min"] for s in slow["sessions"]}
        jobs = _guarded(errors, "jobs", lambda: queued_jobs(self.events(), slots.holders(slots.ROOT, prune=False), slots.waiting(slots.ROOT)), [])
        projects = [{**project_view(p, jobs=jobs, idle=idle), "costs": slow["costs"].get(p, {}), "code": self._code.get(p), "disk_gb": self._disk.get(p, (0, None))[1]} for p in slow["project_paths"]]
        graphs = [g for p in projects if (g := Path(p["path"]) / "tasks.json").is_file()]
        ratios = {c: m for c, (_, m) in (slow["learning"] or {}).get("timing", {}).items()}
        claimed = {t["claim"]["agent"].split(":")[-1][:8] for p in projects for t in p["tasks"].values() if t["claim"]}
        t3 = slow["t3"] or {}
        snap = {**slow, "errors": errors, "projects": projects, "inbox": self.inbox(graphs), "kinds": {k: v[0] for k, v in questions.KINDS.items()}, "ps": self.ps(graphs),
                "timeline": _guarded(errors, "timeline", lambda: timeline(
                    self.events(), slots.holders(slots.ROOT, prune=False), now, ratios), []),
                "quiet": _guarded(errors, "flags", lambda: flags.get("quiet") is not None, False),
                "t3": {"env": t3.get("env"), "threads": {s: v for s, v in t3.get("threads", {}).items() if s in claimed}}}
        snap["threads"] = _guarded(errors, "threads", lambda: threads_view(t3, snap.pop("t3_runs"), slow["sessions"], projects, self._day, self.events(), now), [])
        snap["alerts"] = alerts(snap)
        return snap

    def listed(self, project):
        """`project` as the snapshot spells it, if it is a listed project; any other path is refused."""
        for p in self.slow()["project_paths"]:
            if isinstance(project, str) and project and Path(project).resolve() == Path(p).resolve():
                return Path(p)
        raise ValueError("unknown project")

    def notes(self, project):
        """The plain-text records of one listed project."""
        root = self.listed(project)

        def lines(name):
            f = root / name
            return f.read_text(encoding="utf-8", errors="replace").splitlines() if f.is_file() else []
        return {"handoff": lines("handoff.md"), "log": lines("context.md")[-60:], "decisions": lines("decisions.md")[-40:],
                "lessons": lessons.view(root)}

    def ready(self, project, kind):
        """What one listed project still lacks as a product or as research, when asked for."""
        if kind not in ready.BOTH:
            raise ValueError("kind is product or research")
        try:
            return {"gaps": ready.gaps(repo_of(self.listed(project)) or self.listed(project), kind)}
        except SystemExit as exc:
            raise ValueError(str(exc)) from None

    def graph(self, project, at=None, against=None):
        """What to draw of one listed project's import graph, when asked for."""
        return graphview.view(repo_of(self.listed(project)) or self.listed(project), at, against)

    def trail(self, project, tid):
        """Every record that names task `tid` of one listed project: its events, decisions, log lines and commits."""
        root = self.listed(project)
        task = taskgraph.load(root / "tasks.json").get(tid)
        if task is None:
            raise ValueError("unknown task")
        word = re.compile(rf"(?<![\w-]){re.escape(tid)}(?![\w-])", re.IGNORECASE)
        graph = (root / "tasks.json").resolve()
        low = tid.lower()
        events = [e for e in self.events() if (e.get("task") == tid and Path(e.get("tasks") or graph).resolve() == graph)
                  or str(e.get("job", "")).lower() == low or str(e.get("job", "")).lower().startswith(low + "-")]

        def lines(name):
            f = root / name
            text = f.read_text(encoding="utf-8", errors="replace") if f.is_file() else ""
            return [ln for ln in text.splitlines() if word.search(ln)]
        return {"acceptance": task.get("acceptance"), "events": events[-40:], "decisions": lines("decisions.md")[-20:],
                "log": (lines("context-archive.md") + lines("context.md"))[-30:], "commits": commits(root, tid)}

    def answer(self, project, question, text):
        """Record the owner's answer to a handoff `Owner:` question: a decisions.md row, then the question's line
        removed, both under the project's task lock; LookupError once the question is gone."""
        root = self.listed(project)
        text = " ".join(str(text or "").split())
        if not isinstance(question, str) or not question.strip() or not text or len(text) > 2000:
            raise ValueError("send the question and an answer of at most 2000 characters")
        hand, dec = root / "handoff.md", root / "decisions.md"
        with taskgraph.locked(root / "tasks.json", pull=False):
            lines = hand.read_text(encoding="utf-8").splitlines(keepends=True) if hand.is_file() else []
            keep = [ln for ln in lines if not (ln.startswith("Owner: ") and ln[7:].strip() == question.strip())]
            if len(keep) == len(lines):
                raise LookupError("that question is no longer open")
            old = dec.read_text(encoding="utf-8") if dec.is_file() else ""
            new, n = questions.row(old, re.sub(r"^\(\w+\)\s*", "", question), text, "the owner's answer to the handoff question", "handoff.md")
            taskgraph.write_atomic(dec, new)
            taskgraph.write_atomic(hand, "".join(keep))
        eventlog.emit("inbox", "answered", project=root.as_posix(), decision=n)
        return {"decision": n}

    def decide(self, project, tid, words):
        """Record the owner's answer to a task that waits on them; for a goal's plan the answer can only be yes."""
        graph, words = self.listed(project) / "tasks.json", " ".join(str(words or "").split())
        if not words or len(words) > 2000:
            raise ValueError("send an answer of at most 2000 characters")
        task = taskgraph.load(graph).get(str(tid))
        if not task or task.get("status", "todo") != "todo" or not taskgraph.for_owner(task):
            raise LookupError("that task no longer waits for an answer")
        if task.get("step") == "ok":
            if not re.match(r"yes\b", words, re.IGNORECASE):
                raise ValueError("a plan starts only on a yes; tell your agent what to change")
            return taskgraph.approve(graph, tid.removesuffix("-ok"), words)
        return taskgraph.decide(graph, tid, words)

    def aim(self, project, text):
        """Add what the owner wants from a listed project as its next ambition; returns its id."""
        if not isinstance(text, str) or not text.strip() or len(text) > 2000:
            raise ValueError("write what you want, in at most 2000 characters")
        try:
            return taskgraph.set_goal(self.listed(project) / "tasks.json", text)
        except SystemExit as exc:
            raise ValueError(str(exc)) from None
