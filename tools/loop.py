"""Everything the agent loop checks at the start of a step, in one call.

CLI: python loop.py status [--tasks <tasks.json>] [--json]
"""
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import agents  # noqa: E402
import ambitions  # noqa: E402
import dispatch  # noqa: E402
import eventlog  # noqa: E402
import flags  # noqa: E402
import handoffs  # noqa: E402
import stackconfig  # noqa: E402
from stackconfig import CFG  # noqa: E402
import memlint  # noqa: E402
import services  # noqa: E402
import skillcheck
import slots  # noqa: E402
from stalelock import lock_held  # noqa: E402
import proc  # noqa: E402
import questions  # noqa: E402
import taskgraph  # noqa: E402
import tidy  # noqa: E402

TASKS = CFG["tasks"]
SCHED = Path(os.environ.get("COMMIT_SCHEDULE", CFG["commit_schedule"]))


def tasks_section(path):
    if not path:
        return {"error": 'none here yet: tell your agent "use devloop" and a goal in a project, or run this in one'}
    doc = taskgraph.load_doc(path)
    t = doc["tasks"]
    problems = taskgraph.problems(doc, path)
    ready = taskgraph.ready(t)
    _, holds = taskgraph.blocked(t)
    return dict(problems=problems,
                agent=[f"{k}: {t[k].get('what', '')}" for k in ready if not taskgraph.for_owner(t[k])],
                student=[f"{k}: ({questions.kind(t[k]) or 'not sorted'}) {t[k].get('decision') or t[k].get('what', '')}"
                         for k in ready if taskgraph.for_owner(t[k])],
                later=[f"{k} ({v['later']['until'] or 'no date'})" for k, v in t.items() if taskgraph.deferred(v)],
                running=[k + (f" ({s[1]}{', EXPIRED' if s[0] == 'expired' else ''})"
                              if (s := taskgraph.claim_state(v)) else "")
                         for k, v in t.items() if v.get("status") == "running"],
                bottlenecks=list(holds.items())[:3],
                hashout=[f"{a}: {v['what']}" for a, v in ambitions.view(doc).items()
                         if v["state"] in ("needs-hash-out", "goals-done")])


def jobs_section(log=None):
    return {j: {k: v for k, v in r.items() if k != "job"} for j, r in eventlog.state(log).items()
            if not j.startswith("timer")}


SLEEP_QUERY = ["wevtutil", "qe", "System", "/c:20", "/rd:true", "/f:xml",
               "/q:*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and (EventID=1)]]"]


def sleeps(run=subprocess.run, nt=os.name == "nt"):
    """[(slept, woke)] local times of the machine's recent sleeps, newest first, from the Windows power log."""
    if not nt:   # shortcut: Windows only, add journalctl or pmset when a job runs elsewhere
        return []
    try:
        out = run(SLEEP_QUERY, capture_output=True, text=True, timeout=10, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    local = lambda s: datetime.fromisoformat(s[:19]).replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    return [(local(s), local(w)) for s, w in
            re.findall(r"'SleepTime'>([^<]+)</Data><Data Name='WakeTime'>([^<]+)<", out)]


def asleep_label(h, slept):
    """` (asleep 18:13-20:00)` when the machine slept after this holder started: why it looks silent or overdue."""
    spans = [(s, w) for s, w in slept if w > datetime.fromisoformat(h["start"])]
    if not spans:
        return ""
    s, w = spans[0]
    more = f", {len(spans) - 1} more" if len(spans) > 1 else ""
    return f" (asleep {s:%m-%d %H:%M}-{w:%H:%M}{more})"


def machine_section(root=slots.ROOT, mem=slots.memory_gb, disk=slots.disks, sleep=sleeps, commit=slots.commit_gb,
                    top=proc.top_memory):
    total, free = mem()
    owner = root / "heavy" / "owner.txt"
    heavy = None
    if (root / "heavy").exists():
        lines = owner.read_text(encoding="utf-8").splitlines() if owner.exists() else []
        heavy = next((ln[5:] for ln in lines if ln.startswith("job: ")), "held (no owner.txt)")[:100]
    hs = slots.holders(root, prune=False)
    slept = sleep() if hs else []
    return dict(free_gb=round(free, 1), total_gb=round(total, 1), heavy=heavy, disk_free_gb=disk(),
                commit_gb=commit(), top=top(),
                slots=[f"{h['id']} {h['cls']} {h['ram_gb']} GB {h['job']}{slots.holder_label(h)}{asleep_label(h, slept)}"
                       for h in hs],
                queue=[f"{t['job']} {t['cls']} {t['ram_gb']} GB {(time.time_ns() - t['t']) // 60_000_000_000} min"
                       for t in dispatch.waiting(root)])


def timer_section(sched=SCHED):
    folders = {}
    for d in [sched] + sorted(p for p in sched.iterdir() if p.is_dir()):
        try:
            plan = json.loads((d / "plan.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if "gap_min" not in plan:
            continue
        try:
            st = json.loads((d / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            st = {"next": 0}
        folders[Path(plan["repo"]).name] = dict(done=f"{st.get('next', 0)}/{len(plan['commits'])}", due=st.get("due"),
                                                unpushed=st.get("unpushed", 0))
    return dict(alive=lock_held(sched / "timer.lock") and (sched / "TIMER_RUNNING").exists(), folders=folders)


def watches_section(sched=SCHED):
    try:
        ws = json.loads((sched / "watches.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    return [dict(id=w["id"], state=f"fired {w['started']} pid {w.get('pid')}" if "started" in w else "armed") for w in ws]


def owner_tasks(path):
    """Ready owner-assigned tasks in `path`, keyed by task alert id."""
    tasks = taskgraph.load(path)
    return {
        f"task:{path}:{tid}": f"{path.parent}: {tid}: {tasks[tid].get('decision') or tasks[tid].get('what', '')}"
        for tid in taskgraph.ready(tasks)
        if taskgraph.for_owner(tasks[tid])
    }


def handoff_questions(path):
    """Distinct `Owner: ` lines in `path`, keyed by question alert id."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return {}
    return {
        f"question:{path}:{q}": f"{path.parent}: {q}"
        for line in lines
        if line.startswith("Owner: ") and (q := line[7:].strip())
    }


def core_inbox_items(paths, now=None, pending_fn=None):
    """Collect core inbox alerts, categorized buckets and unreadable prefixes."""
    out, unknown = {}, []
    buckets = {"approvals": [], "decisions": [], "blockers": [], "errors": []}
    for graph in sorted({Path(p).resolve() for p in paths}):
        for path, kind, bucket, read in (
            (graph, "task", "approvals", owner_tasks),
            (graph.with_name("handoff.md"), "question", "decisions", handoff_questions),
        ):
            try:
                found = read(path)
                out.update(found)
                for key, text in found.items():
                    buckets[bucket].append({"id": key, "kind": kind, "text": text, "source": graph.parent.as_posix()})
            except Exception as exc:  # noqa: BLE001  one unreadable source must not hide the others
                unknown.append(f"{kind}:{path}:")
                msg = f"{path}: {type(exc).__name__}"
                out[f"error:{path}"] = msg
                buckets["errors"].append({"id": f"error:{path}", "kind": "error", "text": msg, "source": str(path)})
    try:
        for hid, state in (pending_fn or handoffs.pending)(now).items():
            if state == "expired":
                msg = f"Expired handoff: {hid}"
                out[f"expired:{hid}"] = msg
                buckets["blockers"].append({"id": f"expired:{hid}", "kind": "expired_handoff", "text": msg, "source": "handoffs"})
    except Exception as exc:  # noqa: BLE001  one unreadable source must not hide the others
        unknown.append("expired:")
        msg = f"Handoffs: {type(exc).__name__}"
        out["error:handoffs"] = msg
        buckets["errors"].append({"id": "error:handoffs", "kind": "error", "text": msg, "source": "handoffs"})
    return out, buckets, tuple(unknown)


def core_blockers(paths, now=None):
    """Read-only blockers, active flags and per-source errors across `paths`."""
    import learn
    blockers, active_flags, errors = [], [], []
    for graph in sorted({Path(p).resolve() for p in paths}):
        try:
            doc = taskgraph.load_doc(graph)
            for prob in taskgraph.problems(doc, graph):
                blockers.append({"id": f"graph:{graph}:{prob}", "kind": "graph_problem", "text": prob, "source": graph.parent.as_posix()})
        except Exception as exc:  # noqa: BLE001
            errors.append({"id": f"error:{graph}", "kind": "error", "text": f"{graph}: {type(exc).__name__}", "source": str(graph)})
    try:
        for name, info in sorted(agents.downs(now).items()):
            blockers.append({"id": f"agent_down:{name}", "kind": "agent_down",
                             "text": f"{name} down until {info['until']} ({info['reason'][:80]})", "source": "agents"})
    except Exception as exc:  # noqa: BLE001
        errors.append({"id": "error:agents", "kind": "error", "text": f"Agents: {type(exc).__name__}", "source": "agents"})
    try:
        for inc in learn.open_incidents():
            blockers.append({"id": f"incident:{inc['id']}", "kind": "incident",
                             "text": f"{inc['id']}: {inc.get('what', '')[:120]}", "source": inc.get("source", "learning")})
    except Exception as exc:  # noqa: BLE001
        errors.append({"id": "error:learning", "kind": "error", "text": f"Learning: {type(exc).__name__}", "source": "learning"})
    try:
        for fl in flags.active(now):
            active_flags.append({"id": f"flag:{fl['name']}:{fl['scope']}", "kind": fl["name"],
                                 "text": flags.describe(fl), "source": fl["scope"]})
    except Exception as exc:  # noqa: BLE001
        errors.append({"id": "error:flags", "kind": "error", "text": f"Flags: {type(exc).__name__}", "source": "flags"})
    return {"blockers": blockers, "flags": active_flags, "errors": errors}


def git(cwd, *args):
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=2, check=False)    # the session hook has 20 s for the whole status
    return r.stdout.splitlines() if r.returncode == 0 else []


def worktrees(cwd="."):
    """The working folders of the repo `cwd` is in, the main one first; none outside a repo."""
    try:
        rows = git(cwd, "worktree", "list", "--porcelain")
    except subprocess.TimeoutExpired:
        return []
    return [r[9:] for r in rows if r.startswith("worktree ") and (Path(r[9:]) / ".git").exists()]


def loose_ends(cwd=".", days=7, most=5):
    """Work a new session could redo: recent branches not merged into HEAD, and other worktrees with uncommitted changes."""
    end, here, trees = time.time() + 4, Path(cwd).resolve(), worktrees(cwd)
    rows = [r.split("\t", 4) for r in git(cwd, "for-each-ref", "--no-merged=HEAD", "--sort=-committerdate", "refs/heads", "--format="
                                          "%(refname:short)%09%(committerdate:unix)%09%(committerdate:relative)%09%(worktreepath)%09%(subject)")]
    out = [f"branch {name}, {age}: {subject}" + (f" ({tree})" if tree else "") for name, when, age, tree, subject in rows
           if time.time() - int(when) < days * 86400 and tree not in trees[:1]]
    for tree in [t for t in trees if not here.is_relative_to(Path(t).resolve())]:
        if len(out) >= most:
            break
        try:
            if time.time() > end:
                raise subprocess.TimeoutExpired("git", 4)
            if n := len(git(tree, "status", "--porcelain")):
                out.append(f"worktree {tree}: {n} uncommitted")
        except subprocess.TimeoutExpired:
            out.append(f"worktree {tree}: not checked, git took too long")
    return out[:most] + ([f"and {len(out) - most} more"] if len(out) > most else [])


def standing_rules(cwd="."):
    """The `Standing:` rows of the project's decisions.md that no later row supersedes: `D4: rule [evidence]`."""
    book = Path((worktrees(cwd) or [cwd])[0]) / "decisions.md"
    if not book.is_file():
        return []
    rows = [[c.strip() for c in re.split(r"(?<!\\)\|", line.strip().removesuffix("|"))[1:]]
            for line in book.read_text(encoding="utf-8").splitlines() if re.match(r"\s*\| *D\d+ *\|", line)]
    gone = {i for r in rows if len(r) == 7 for i in re.findall(r"\bD\d+\b", r[6])}
    out = []
    for r in rows:
        rule = re.match(r"[*`]*standing:[*`]*\s*(.*)", r[3] if len(r) > 3 else "", re.IGNORECASE)
        if rule and r[0] not in gone:
            out.append(f"{r[0]}: {rule[1]} [{r[5] or 'no check yet'}]" if len(r) == 7 else
                       f"{' | '.join(r)} [this row needs 7 columns, a | in a cell written as \\|]")
    return out


def tidy_section(a):
    """What to tidy in the current project, the one whose tasks show, and the shared memory and skills folders."""
    here = {p.resolve() for p in (Path((worktrees() or ["."])[0]), project(a)) if p}
    out = [line for p in sorted(here) for line in tidy.report(p)]
    for p in sorted({Path(CFG[k]).resolve() for k in ("memory_dir", "skills_dir")} - here):
        n, mb, _ = tidy.clutter(p)
        if n > tidy.MANY_BACKUPS:
            out.append(f"{p} holds {n} backup files ({mb:.0f} MB)")
    return out


def _default_learning(a):
    return learning_section()


SECTIONS = [("flags", lambda a: flags_section(a)), ("tasks", lambda a: tasks_section(a.tasks)), ("jobs", lambda a: jobs_section()),
            ("machine", lambda a: machine_section()), ("timer", lambda a: timer_section()),
            ("watches", lambda a: watches_section()), ("memory", lambda a: memlint.lint() if (memlint.SHARED / "INDEX.md").exists() else {"error": "no shared memory (optional)"}),
            ("skills", lambda a: skillcheck.check()), ("learning", _default_learning),
            ("resume", lambda a: resume_section()), ("services", lambda a: sorted(services.view().items())),
            ("handoffs", lambda a: sorted(handoffs.pending().items())),
            ("agents", lambda a: sorted(agents.downs().items())), ("usage", lambda a: usage_section(a)),
            ("standing", lambda a: standing_rules()), ("loose_ends", lambda a: loose_ends()),
            ("tidy", tidy_section)]


def project(a):
    return Path(a.tasks).parent if getattr(a, "tasks", None) else None


def flags_section(a):
    """Live flags; `away` only where the orchestration extension is on, since nothing else honours it."""
    on = stackconfig.ext_on(project(a))
    return [f for f in flags.active() if f["name"] != "away" or on]


def usage_section(a):
    """Budget warnings, from the orchestration extension, for an opted-in project only."""
    import usage
    return usage.warnings()


def resume_section():
    import resume
    files = None if resume.adapter() else resume.transcripts()    # one listing: the session hook has 20 s in all
    return [f"{s} ({p.parent.name}) idle {i} min, {w}" for p in resume.graphs() for s, _, i, w in resume.due(p, files=files)]


def learning_section(scan=True):
    import learn
    if not scan:
        return {"line": learn.summary(learn.report())}
    try:
        learn.scan()
    except SystemExit as exc:    # another session's scan holds the lock
        return {"line": f"{learn.summary(learn.report())} | scan skipped: {exc}"}
    return {"line": learn.summary(learn.report())}


NEEDS = {"timer": "commit-queue", "watches": "commit-queue"}  # sections shown only with their module installed
EXT_SECTIONS = {"usage"}  # shown only in a project opted in to the orchestration extension


WAITING_ON_DISK = {"standing", "loose_ends", "tidy"}  # git calls and folder walks: run beside the rest


def status(a, scan=True, only=None):
    def read(fn):
        try:
            return learning_section(scan=scan) if fn is _default_learning else fn(a)
        except FileNotFoundError as exc:    # a module or file this machine has not set up yet
            return {"error": f"not set up ({exc.filename} missing)"}
        except Exception as exc:  # noqa: BLE001  one broken source must not hide the others
            return {"error": f"{type(exc).__name__}: {exc}"}
    todo = [(name, fn) for name, fn in SECTIONS if (not only or name in only) and NEEDS.get(name) in (None, *CFG["modules"])
            and (name not in EXT_SECTIONS or stackconfig.ext_on(project(a)))]
    with ThreadPoolExecutor(len(WAITING_ON_DISK)) as pool:
        beside = {name: pool.submit(read, fn) for name, fn in todo if name in WAITING_ON_DISK}
        mine = {name: read(fn) for name, fn in todo if name not in beside}
        return {name: beside[name].result() if name in beside else mine[name] for name, _ in todo}


JOB_DAYS = 3


def news(event):
    """A job a session still has to know about: recent, and not ended well."""
    recent = event.get("t", "") >= (datetime.now() - timedelta(days=JOB_DAYS)).isoformat()
    return recent and not (event.get("event") == "end" and event.get("rc") in (None, "0"))


def show(r):
    fl = r.get("flags", [])
    if isinstance(fl, dict):
        print("flags:", fl["error"])
        fl = []
    try:
        granted = ", ".join(flags.powers()) or "nothing"
    except ValueError as e:
        granted = f"nothing ({e})"
    say = {"pause": ("PAUSED ", ". In that scope: finish the step in hand, write the handoff, claim nothing new, then stop."),
           "away": ("AWAY ", f". In that scope I may decide: {granted} (flags.py can"
                    " <power>, tag the decisions.md row); other owner questions go in handoff.md and I work on.")}
    for f in sorted(fl, key=lambda f: list(say).index(f["name"]) if f["name"] in say else len(say)):
        head, tail = say.get(f["name"], ("flag ", ""))
        print(head + flags.describe(f) + tail)
    if (lp := stackconfig.loop_describe(stackconfig.of_project())).startswith("invalid"):
        print(f"loop: {lp}.")
    elif lp != "full":
        print(f"loop: {lp}. The owner set it: skip the off steps, record no receipt for them, report them as off.")
    for name, say in (("standing", "standing rules (they hold for everything added too; check each before saying done):"),
                      ("loose_ends", "loose ends (before giving out or redoing the same work, look here; another session may hold one):")):
        rows = r.get(name)
        if isinstance(rows, dict):
            print(f"{name}:", rows["error"])
        elif rows:
            print(say, *rows, sep="\n  ")
    if td := r.get("tidy"):
        print("tidy:", *([td["error"]] if isinstance(td, dict) else td), sep="\n  ")
    t = r["tasks"]
    if "error" in t:
        print("tasks:", t["error"])
    else:
        print("tasks:", "; ".join(t["problems"]) or "graph ok", "| running:", ", ".join(t["running"]) or "none",
              "| bottlenecks:", ", ".join(f"{k} ({n})" for k, n in t["bottlenecks"]) or "none")
        for k in t["agent"]:
            print("  next  ", k)
        for k in t["student"]:
            print("  ASK   ", k)
        if t.get("later"):
            print("  LATER ", ", ".join(t["later"]), "(put off by the owner: don't ask again before then)")
        for k in t.get("hashout", []):
            print("  HASH  ", k, "(no open tasks: add the next ones, or close it with `met`)")
    print("jobs:")
    if "error" in r["jobs"]:
        print("  error:", r["jobs"]["error"])
    else:
        live = {j: e for j, e in r["jobs"].items() if news(e)}
        for j, e in live.items():
            print(f"  {j}: {e}")
        print(f"  and {len(r['jobs']) - len(live)} that ended well or are over {JOB_DAYS} days old (eventlog.py state)")
    m = r["machine"]
    print("machine:", m.get("error") or f"{m['free_gb']} of {m['total_gb']} GB free; heavy: {m['heavy'] or 'free'}; "
          f"slots: {', '.join(m['slots']) or 'none'}; queue: {', '.join(m['queue']) or 'empty'}")
    if m.get("top"):
        full = m.get("commit_gb")
        print("most memory:", ", ".join(f"{name}{f' x{n}' if n > 1 else ''} {gb} GB" for name, n, gb in m["top"]) +
              (f"; Windows has promised {full[0]:.1f} of the {full[1]:.1f} GB it can" if full else ""))
    if "disk_free_gb" in m:
        low = CFG["disk_low_gb"]
        print("disk free:", ", ".join(f"{d} {g} GB{f' LOW (under {low:g} GB): writes may fail' if g < low else ''}"
                                      for d, g in m["disk_free_gb"].items()))
    tm = r.get("timer")
    if tm and "error" in tm:
        print("timer:", tm["error"])
    elif tm:
        print("timer:", "alive" if tm["alive"] else "NOT RUNNING")
        for repo, f in tm["folders"].items():
            print(f"  {repo}: {f['done']}, next due {f['due']}, unpushed {f['unpushed']}")
    if "watches" in r:
        w = r["watches"]
        print("watches:", w["error"] if isinstance(w, dict) else ", ".join(f"{x['id']} {x['state']}" for x in w) or "none")
    ho = r.get("handoffs", [])
    if ho:
        print("handoffs:", ho["error"] if isinstance(ho, dict) else ", ".join(
            f"{h} {s.upper() if s == 'expired' else s}" for h, s in ho) + " (devloop.py handoffs list)")
    ag = r.get("agents", [])
    if ag:
        print("agents down:", ag["error"] if isinstance(ag, dict) else ", ".join(
            f"{n} until {d['until']} ({d['reason'][:60]})" for n, d in ag))
    us = r.get("usage", [])
    if us:
        print("usage:", us["error"] if isinstance(us, dict) else "; ".join(us) + " (devloop.py usage list)")
    sv = r.get("services", [])
    if sv:
        print("services:", sv["error"] if isinstance(sv, dict) else ", ".join(f"{n} {s}" for n, s in sv))
    mm = r["memory"]
    print("memory:", mm["error"] if isinstance(mm, dict) else f"{len(mm)} problems (python memlint.py)" if mm else "ok")
    sk = r.get("skills", [])
    print("skills:", sk["error"] if isinstance(sk, dict) else f"{len(sk)} problems (python skillcheck.py)" if sk
          else "ok")
    lr = r.get("learning", {})
    print("learning:", lr.get("error") or lr.get("line", "") + " (python learn.py report)")
    rs = r.get("resume", [])
    print("resume due:", rs["error"] if isinstance(rs, dict) else "; ".join(rs) + " (python resume.py)" if rs else "none")


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="status", choices=["status"])
    ap.add_argument("--tasks", default=TASKS)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    r = status(a)
    if a.json:
        print(json.dumps(r, indent=1, default=str))
    else:
        show(r)


if __name__ == "__main__":
    main(sys.argv[1:])
