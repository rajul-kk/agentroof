"""What this machine has, read without changing anything: config, tools, harnesses, projects, sessions (docs/setup.md)."""
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

import agents
import dispatch
import proc
import resume
import skillcheck
import slots
import stackconfig
import taskgraph

PROBE_TOOLS = ("python", "git", "pytest", "ruff", "gh", "docker", "bash", "claude", "codex")
SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}
PLUGIN = "devloop@agentroof"


def is_staged(tools_dir):
    p = Path(tools_dir)
    return p.name == "bin" and (p.parent / "current.json").exists()


def _probe_hooks_mode(acct):
    f = Path(acct) / "settings.json"
    if not f.is_file():
        return "none"
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "error"
    if not isinstance(data, dict):
        return "error"
    plugins = data.get("enabledPlugins")
    if isinstance(plugins, dict) and plugins.get(PLUGIN):
        return "plugin"
    hooks_map = data.get("hooks")
    if not isinstance(hooks_map, dict):
        return "none"
    for entries in hooks_map.values():
        if isinstance(entries, list) and any(
            "hooks.py " in str(h.get("command", "")).replace('"', "")
            for e in entries if isinstance(e, dict)
            for h in (e.get("hooks") or []) if isinstance(h, dict)
        ):
            return "hooks"
    return "none"


def _walk_projects(roots, max_depth):
    found = set()
    for root in roots:
        base = Path(root).resolve()
        if not base.is_dir():
            continue
        for cur, dirs, files in os.walk(base, followlinks=False):
            p = Path(cur)
            if "tasks.json" in files or ".git" in dirs or ".git" in files:
                found.add(p.resolve())
            rel_depth = len(p.relative_to(base).parts)
            dirs[:] = [] if rel_depth >= max_depth else sorted(d for d in dirs if d not in SKIP_DIRS and not (p / d).is_symlink())
    return sorted(found)


def _inspect_project(folder, orch_set):
    p = Path(folder).resolve()
    entry = {
        "path": p.as_posix(),
        "name": p.name,
        "has_git": (p / ".git").exists(),
        "has_tasks": (p / "tasks.json").is_file(),
        "has_handoff": (p / "handoff.md").is_file(),
        "has_goals": (p / "goals.md").is_file(),
        "in_orchestration": p.as_posix() in orch_set,
        "open_tasks": 0,
        "live_claims": [],
    }
    if entry["has_tasks"]:
        try:
            tasks = taskgraph.load(p / "tasks.json")
            entry["open_tasks"] = sum(v.get("status") in ("todo", "running") for v in tasks.values())
            for tid, v in sorted(tasks.items()):
                st = taskgraph.claim_state(v)
                if st and st[0] == "live":
                    entry["live_claims"].append({"task": tid, "agent": st[1], "until": st[2]})
        except Exception as exc:  # noqa: BLE001
            entry["error"] = f"{type(exc).__name__}: {exc}"
    return entry


def detect(cfg=None, cfg_path=None, cwd=None, roots=(), max_depth=2, include_processes=True, now=None):
    """Read-only snapshot of config, machine, tools, harnesses, projects and threads."""
    now = now or datetime.now()
    cfg_file = Path(cfg_path) if cfg_path else stackconfig.config_path()
    cfg = stackconfig.load(cfg_file) if cfg is None else cfg
    cwd = Path(cwd or os.getcwd()).resolve()
    errors = {}
    root = Path(cfg["skills_dir"])
    try:
        avail_mods = sorted(n for n, p in skillcheck.available(root).items() if p.parent.name != "core")
    except Exception as exc:  # noqa: BLE001
        avail_mods = []
        errors["modules"] = f"{type(exc).__name__}: {exc}"
    configured = cfg_file.exists() and bool(
        cfg.get("autonomy") or cfg.get("loop") or cfg.get("agents") or cfg.get("orchestration") or cfg.get("tasks")
        or cfg.get("modules") or cfg.get("services") or cfg.get("resources") or cfg.get("budgets")
    )
    cfg_info = {
        "path": cfg_file.as_posix(),
        "exists": cfg_file.exists(),
        "configured": configured,
        "autonomy": cfg.get("autonomy", ""),
        "loop": stackconfig.loop_describe(cfg),
        "skills_dir": Path(cfg["skills_dir"]).as_posix(),
        "tools_dir": Path(cfg["tools_dir"]).as_posix(),
        "local_md_exists": (root / "LOCAL.md").is_file(),
        "modules": list(cfg.get("modules", [])),
        "available_modules": avail_mods,
        "orchestration": [Path(p).resolve().as_posix() for p in cfg.get("orchestration", [])],
        "ext_installed": stackconfig.EXT in cfg.get("modules", []) and (root / "extensions" / stackconfig.EXT / "tools").is_dir(),
        "is_staged_release": is_staged(cfg["tools_dir"]),
    }
    try:
        total, free = slots.memory_gb()
        ram_total, ram_free = round(total, 1), round(free, 1)
    except Exception as exc:  # noqa: BLE001
        ram_total, ram_free = None, None
        errors["memory"] = f"{type(exc).__name__}: {exc}"
    try:
        eff = slots.effective_limits(cfg)
    except Exception as exc:  # noqa: BLE001
        eff = {"limits": dict(slots.LIMIT), "os_reserve_gb": slots.OS_RESERVE_GB,
               "margin_gb": slots.MARGIN_GB, "medium_min_free_gb": slots.MEDIUM_MIN_FREE_GB, "sources": {}}
        errors["resources"] = f"{type(exc).__name__}: {exc}"
    try:
        disk_free = slots.disks(cfg["disks"])
    except Exception as exc:  # noqa: BLE001
        disk_free = {}
        errors["disks"] = f"{type(exc).__name__}: {exc}"
    try:
        active_slots = len(slots.holders(slots.ROOT, prune=False))
        queued_jobs = len(dispatch.waiting(slots.ROOT))
    except Exception as exc:  # noqa: BLE001
        active_slots, queued_jobs = 0, 0
        errors["slots"] = f"{type(exc).__name__}: {exc}"
    machine = {
        "os": sys.platform,
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "cpus": os.cpu_count(),
        "ram_total_gb": ram_total,
        "ram_free_gb": ram_free,
        "disks": disk_free,
        "effective_limits": {k: eff[k] for k in ("limits", "os_reserve_gb", "margin_gb", "medium_min_free_gb")},
        "limit_sources": eff["sources"],
        "env_overrides": sorted(k for k, v in eff["sources"].items() if v == "env"),
        "active_slots": active_slots,
        "queued_jobs": queued_jobs,
    }
    tools = {}
    for name in PROBE_TOOLS:
        if name == "python":
            found = sys.executable
        elif name == "bash":
            cand = proc.exe("bash")
            found = cand if cand != "bash" or shutil.which("bash") else None
        else:
            found = shutil.which(name)
        tools[name] = {"available": bool(found), "path": found}
    marker = next((m for m in cfg["agent_env_markers"] if any(k == m or k.startswith(m) for k in os.environ)), None)
    harnesses = {
        "account_dirs": [{"path": Path(p).as_posix(), "exists": Path(p).is_dir(), "hooks_mode": _probe_hooks_mode(p)}
                         for p in cfg["account_dirs"]],
        "skill_dirs": [{"path": Path(p).as_posix(), "exists": Path(p).is_dir()} for p in cfg["harness_skill_dirs"]],
        "agent_env_marker": marker,
        "detected_dirs": [p.as_posix() for name in (".claude", ".codex", ".gemini", ".cursor")
                          if (p := Path.home() / name).is_dir()],
    }
    orch_set = set(cfg_info["orchestration"])
    proj_dirs = {cwd}
    if (nearest := taskgraph.project_tasks(cwd, default=False)):
        proj_dirs.add(nearest.resolve().parent)
    try:
        for g in resume.graphs(now):
            proj_dirs.add(Path(g).resolve().parent)
    except Exception as exc:  # noqa: BLE001
        errors["graphs"] = f"{type(exc).__name__}: {exc}"
    for o in [*cfg_info["orchestration"], *cfg["names"]]:
        if Path(o).is_dir():
            proj_dirs.add(Path(o).resolve())
    for p in _walk_projects(roots, max_depth):
        proj_dirs.add(p)
    projects = [_inspect_project(d, orch_set) for d in sorted(proj_dirs, key=lambda x: x.as_posix())]
    try:
        reg = agents.registry(cfg)
    except Exception as exc:  # noqa: BLE001
        reg = {}
        errors["agents"] = f"{type(exc).__name__}: {exc}"
    try:
        downs = agents.downs(now)
    except Exception as exc:  # noqa: BLE001
        downs = {}
        errors["agents_state"] = f"{type(exc).__name__}: {exc}"
    reg_list = [{"name": n, "roles": e["roles"], "channel": e["channel"],
                 "state": "down" if n in downs else "in service",
                 "until": downs[n]["until"] if n in downs else None} for n, e in sorted(reg.items())]
    running = None
    if include_processes:
        try:
            running = resume.running_cmdlines()
        except Exception as exc:  # noqa: BLE001
            errors["processes"] = f"{type(exc).__name__}: {exc}"
    sessions, sids = [], set()
    cutoff = now.timestamp() - 7 * 86400
    try:
        for tr in resume.transcripts():
            if tr.stat().st_mtime < cutoff:
                continue
            sid, tr_cwd, acct = resume.identity(tr)
            sid8 = sid[:8]
            sids.add(sid8)
            sessions.append({
                "sid8": sid8,
                "cwd": tr_cwd,
                "account": acct,
                "idle_min": round((now.timestamp() - tr.stat().st_mtime) / 60),
                "running": bool(running is not None and resume.is_running(tr, running)),
            })
    except Exception as exc:  # noqa: BLE001
        errors["sessions"] = f"{type(exc).__name__}: {exc}"
    holders = {}
    for proj in projects:
        for cl in proj["live_claims"]:
            aid = cl["agent"]
            row = holders.setdefault(aid, {"agent_id": aid, "project": proj["path"], "tasks": [],
                                           "enrollment": "unregistered"})
            row["tasks"].append(cl["task"])
            name_part = aid.split(":", 1)[0]
            sid_part = aid.rsplit(":", 1)[-1] if ":" in aid else ""
            if name_part in reg:
                row["enrollment"] = "registered"
            elif sid_part in sids:
                row["enrollment"] = "session"
    threads = {"registered_agents": reg_list, "sessions": sessions, "claim_holders": list(holders.values())}
    shared = {"events_log": Path(cfg["events_log"]).as_posix(), "slots_dir": Path(cfg["slots_dir"]).as_posix()}
    return {"config": cfg_info, "machine": machine, "tools": tools, "harnesses": harnesses,
            "projects": projects, "threads": threads, "shared_state": shared, "sources_errors": errors}


def describe(d):
    c, m, t = d["config"], d["machine"], d["tools"]
    lines = [
        f"config: {c['path']} ({'configured' if c['configured'] else 'unconfigured' if c['exists'] else 'absent'})"
        f" | autonomy: {c['autonomy'] or 'unset'} | loop: {c['loop']} | modules: {', '.join(c['modules']) or 'core only'}",
        f"machine: {m['os']}, py {m['python']}, {m['cpus']} CPUs, RAM {m['ram_free_gb']}/{m['ram_total_gb']} GB free,"
        f" slots {m['active_slots']} active / {m['queued_jobs']} queued",
        f"limits: {m['effective_limits']['limits']} reserve={m['effective_limits']['os_reserve_gb']} GB"
        f" margin={m['effective_limits']['margin_gb']} GB"
        + (f" (env overrides: {', '.join(m['env_overrides'])})" if m["env_overrides"] else ""),
        "tools: " + ", ".join(k for k, v in t.items() if v["available"]),
        f"projects ({len(d['projects'])}):",
    ]
    for p in d["projects"]:
        marks = [x for x, ok in (("tasks", p["has_tasks"]), ("orch", p["in_orchestration"]), ("git", p["has_git"])) if ok]
        lines.append(f"  - {p['path']} [{','.join(marks) or 'dir'}] open={p['open_tasks']} claims={len(p['live_claims'])}")
    lines.append(f"agents: {len(d['threads']['registered_agents'])} registered, "
                 f"{len(d['threads']['sessions'])} recent sessions, {len(d['threads']['claim_holders'])} claim holders")
    if d["sources_errors"]:
        lines.append("errors: " + ", ".join(f"{k}={v}" for k, v in d["sources_errors"].items()))
    return "\n".join(lines)
