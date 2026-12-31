"""Commands known to need a lot of memory or a port, and what to do when there is no room for one (behaviour: README.md)."""
import json
import re
import shlex
from pathlib import Path

GB = 3.0
BEFORE = re.compile(r"(?:(?:time|env|sudo|exec|npx|bunx|uvx?|run|poetry|pnpm exec|(?:\S*[/\\])?(?:python|py)[\d.]*(?:\.exe)?\s+-m|\w+=\S*)\s+)*")
BUILDS = [re.compile(p + r"\s*$" if whole else p + r"(?!\S)") for whole, p in (
    (False, r"(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?build"), (True, r"(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test"), (False, r"next\s+build"),
    (False, r"cargo\s+build"), (True, r"cargo\s+test(?:\s+-\S+)*"), (False, r"docker\s+(?:build|buildx\s+build|compose\s+(?:up|build))"),
    (False, r"bazel(?:isk)?\s+(?:build|test)"), (False, r"make\s+(?:.*\s)?-j\d*"), (True, r"ninja(?:\s+-j\s*\d+)?"),
    (False, r"(?:\./)?gradlew?\s+(?:.*\s)?(?:build|assemble\w*|test)"), (False, r"mvn\s+(?:.*\s)?(?:package|install|test)"), (True, r"tox"),
    (False, r"go\s+(?:build|test)\s+(?:.*\s)?\./\.\.\."), (True, r"jest"), (True, r"vitest\s+run"))]
SERVERS = [(re.compile(p + r"(?!\S)"), ports) for p, ports in (
    (r"next\s+(?:dev|start)", (3000,)),
    (r"vite(?:\s+(?:dev|serve))?(?!\s+(?:build|optimize))", (5173,)), (r"(?:uvicorn|gunicorn)", (8000,)), (r"flask\s+(?:.*\s)?run", (5000,)), (r"http\.server", (8000,)),
    (r"(?:\S*python[\d.]*(?:\.exe)?\s+)?\S*manage\.py\s+runserver", (8000,)), (r"rails\s+(?:s|server)", (3000,)))]
SCRIPT = re.compile(r"(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?([\w:-]+)")
PORT = re.compile(r"(?:--port[= ]|-p[= ]?|\bPORT=|--bind[= ]\S*:|--listen[= ]\S*:|http\.server\s+|runserver\s+(?:\S*:)?)(\d{2,5})\b")
SMALL = re.compile(r"\.py\b|::|(?:^|\s)-k\b|(?:^|\s)--(?:co|collect-only|version|help)\b")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.MULTILINE | re.DOTALL)
QUOTED = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'")


def commands(cmd):
    """Each command of a shell line: (as written, without the likes of `env X=1` and `python -m`)."""
    bare = QUOTED.sub("x", HEREDOC.sub("", cmd))    # text in quotes starts nothing
    for part in map(str.strip, re.split(r"[;&|()\n]+", bare)):
        yield part, part[BEFORE.match(part).end():].strip()


def script(name, folder):
    """What `npm run <name>` runs in a folder, or nothing."""
    try:
        return str(json.loads(Path(folder, "package.json").read_text(encoding="utf-8"))["scripts"][name])
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def server_ports(cmd, folder="."):
    """The ports the servers a shell line starts will want: the one it names, else that server's usual one."""
    out = []
    for whole, part in commands(cmd):
        if (m := SCRIPT.match(part)) and (runs := script(m.group(1), folder)) and not SCRIPT.match(runs):
            out += [int(p.group(1))] if (p := PORT.search(whole)) and server_ports(runs) else server_ports(runs)
        elif ports := next((ports for p, ports in SERVERS if p.match(part)), None):
            out += [int(m.group(1))] if (m := PORT.search(whole)) else ports
    return out


def is_heavy(cmd):
    """True for whole builds and full test runs; a test run that names a file or a test is not one."""
    for _, part in commands(cmd):
        if any(p.match(part) for p in BUILDS) or (m := re.match(r"pytest(?:\s+(.*))?$", part)) and not SMALL.search(m.group(1) or ""):
            return True
    return False


def advice(cmd, free_gb, waiting, jobq):
    """How to queue `cmd` when it is heavy and there is no room for it now, else None."""
    if not is_heavy(cmd) or (free_gb >= GB + 1 and not waiting):
        return None
    why = f"{free_gb:.1f} GB of memory is free" + (f" and {waiting} queued job(s) come first" if waiting else "")
    return (f"This looks like a heavy command, and {why}. Queue it, so it starts when it fits:\n"
            f"  {jobq} run --wait bash -c {shlex.quote(cmd)}\n"
            "Run that line in the background; it ends with the command's own result. A smaller run (one test file) needs no queue.")


def own_port(cmd, free, rooms, folder="."):
    """How to start `cmd` in a room of its own when a port it wants is taken, else None."""
    taken = next((n for n in server_ports(cmd, folder) if not free(n)), None)
    if taken is None:
        return None
    return (f"Port {taken} is taken, so this server would fail or answer for another folder. If that is your own earlier server, use it or stop it. "
            f"If not, start this one with ports, names and a temp folder of its own:\n  {rooms} run bash -c {shlex.quote(PORT.sub(lambda m: m.group(0)[:-len(m.group(1))] + '{port}', cmd))}\n"
            "The server finds its port in $PORT; one that doesn't read it takes it as an option, such as `--port {port}`. Never stop a server you didn't start.")
