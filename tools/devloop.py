"""One command for the loop tools.

CLI: python devloop.py status [--tasks <tasks.json>] [--json]
                     | pause [--here | --scope all|project:<absolute-folder>|agent:<x>] [--for 8h] [reason] | unpause [--scope ...]
                     | away [--here | --scope project:<absolute-folder>] [--for 3d] [reason] | back [--scope ...]   (orchestration-ext)
                     | flags list | set <name> ... | clear <name> ...   (flags.py)
                     | tick                      (start dead daemons, run due periodic services: services.py)
                     | inbox [--grouped] [--json] | ps [--json] | usage ... | releases ...   (orchestration-ext extension: its SKILL.md)
                     | bench <name> [--against REF]  (is the working tree faster than a commit, with nothing worse: bench.py)
                     | quality REPO REF PROFILE OUTPUT  (advisory comparison of trusted pytest snapshots: evidence-ext)
                     | hypothesis <new|brief|attack|round|answer|rule|revise|drop|status|check> ...  (devloop-research)
                     | goal "Goal: <what>. Done when: <how we will know>. Limits: <what it may not do or use>"   (in the project's folder)
                     | settings [name=value]... [--project <folder>] [--apply]   (what the owner switched, for every project or one)
                     | <taskgraph verb> [args]   (plan, next, claim, done, ...; on the tasks.json above the cwd)
                     | <tool> [args]             (tools: agents, handoffs, services, install, skills, sessions, events, learn, slots, queue,
                                                  launch, receipts, brief, lessons, rooms, ready, onboard, detect, dashboard, mcp, safemerge, worktrees, tidy)
"""
import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import flags  # noqa: E402
import stackconfig
import taskgraph  # noqa: E402

TOOLS = {name: name for name in ("bench", "flags", "agents", "handoffs", "services", "install", "learn", "slots", "launch",
                                 "receipts", "brief", "onboard", "dashboard", "safemerge", "worktrees", "tidy", "lessons", "rooms", "ready")}
EXT_TOOLS = ("inbox", "ps", "usage", "releases")  # the orchestration-ext extension; releases is machine-wide
TOOLS.update(skills="skillcheck", sessions="resume", events="eventlog", queue="dispatch", mcp="mcp_server")
TASK_VERBS = {"next", "blocked", "check", "claims", "plan", "claim", "renew", "release", "done", "drop", "start",
              "ambitions", "ambition", "retire", "serve", "goals", "add", "share", "send", "land", "approve", "met", "link", "verify", "checked", "ask", "decide", "later", "after", "number"}


def main(argv):
    cmd, args = (argv[0], argv[1:]) if argv else ("status", [])
    if cmd == "status":
        near = [] if any(a.startswith("--tasks") for a in args) else taskgraph.project_tasks(os.getcwd(), default=False)
        importlib.import_module("loop").main(["status", *(["--tasks", str(near)] if near else []), *args])
    elif cmd in ("pause", "unpause", "away", "back"):
        flags.main(["set" if cmd in ("pause", "away") else "clear", "away" if cmd in ("away", "back") else "pause", *args])
    elif cmd == "tick":
        importlib.import_module("services").main(["tick", *args])
    elif cmd == "goal":
        # never the config's default list: the goal would land in another project
        path = taskgraph.project_tasks(os.getcwd(), default=False)
        taskgraph.main([str(path or "tasks.json"), cmd, *args])
        if path is None:
            tidy = importlib.import_module("tidy")
            for name in ("tasks.json", "tasks.json.lock"):
                tidy.hide(Path.cwd() / name)
    elif cmd in TASK_VERBS:
        path = taskgraph.project_tasks(os.getcwd())
        if path is None:
            raise SystemExit('no tasks.json above this folder and none set as "tasks" in ~/.devstack.json')
        taskgraph.main([str(path), cmd, *args])
    elif cmd == "quality":
        if not stackconfig.ext_tools(stackconfig.EVIDENCE):
            raise SystemExit("quality is in the evidence-ext extension, not installed here (install.py --modules)")
        return importlib.import_module(cmd).main(args)
    elif cmd == "hypothesis":
        if not stackconfig.ext_tools(stackconfig.RESEARCH):
            raise SystemExit("hypothesis is in the devloop-research extension, not installed here (install.py --modules)")
        return importlib.import_module("hypotheses").main(args)
    elif cmd in EXT_TOOLS:
        if not stackconfig.ext_tools():
            raise SystemExit(f"{cmd} is in the orchestration-ext extension, not installed here (install.py --modules)")
        if cmd != "releases" and not stackconfig.CFG["orchestration"]:
            raise SystemExit(f'{cmd}: no project is listed in "orchestration" in ~/.devstack.json')
        return importlib.import_module(cmd).main(args)
    elif cmd == "answer":
        importlib.import_module("lessons").main([cmd, *args])
    elif cmd == "detect":
        return importlib.import_module("onboard").main(["detect", *args])
    elif cmd == "settings":
        return importlib.import_module("onboard").main([cmd, *args])
    elif cmd in TOOLS:
        mod = importlib.import_module(TOOLS[cmd])
        return mod.main() if cmd == "skills" else mod.main(args)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
