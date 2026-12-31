"""The command that must pass before a task counts as done (behaviour: README.md)."""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

LIMIT_S = 3600


def set_command(doc, tid, command):
    """Store a task's check; one that replaces a failed check stays on record beside it."""
    task = doc["tasks"].get(tid)
    if not task or not command.strip():
        raise SystemExit(f"no task {tid}" if not task else "give the command that shows the task is done")
    if doc.get("hub"):
        raise SystemExit("a shared list runs no commands from other computers: its repo's required check guards `land`")
    if command.split()[:2] == ["jobq", "run"] and "--wait" not in command.split():
        raise SystemExit("`jobq run` returns before the job ends, so it would always pass: use `jobq run --wait ...`")
    if task.get("failed_check") and task.get("verify") != command:
        task.setdefault("replaced_checks", []).append(task["verify"])
    task["verify"] = command


def queued(command):
    """The queue's form of a heavy command, so that finishing a task can't fill the machine; None for any other."""
    if not (importlib.util.find_spec("heavy") and importlib.util.find_spec("jobq")):    # the task board installed alone
        return None
    import heavy
    if not heavy.is_heavy(command):
        return None
    shell = ["cmd", "/c"] if os.name == "nt" else ["sh", "-c"]
    return [sys.executable, str(Path(__file__).with_name("jobq.py")), "run", "--wait", *shell, command]


def run(command, folder, limit_s=LIMIT_S):
    """(why it failed or None, the last lines of its output); a heavy one waits its turn without a limit."""
    if by_queue := queued(command):
        limit_s = None
    try:
        r = subprocess.run(by_queue or command, shell=not by_queue, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=limit_s, text=True, encoding="utf-8", errors="replace", check=False,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        return f"no result in {limit_s // 60} min", ""
    return f"exit code {r.returncode}" if r.returncode else None, "\n".join(r.stdout.strip().splitlines()[-15:])
