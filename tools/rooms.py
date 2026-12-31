"""Give each project folder or git worktree its own ports, names and temp folder, so two of them never collide.

CLI: rooms run [--only NAME]... <command...>    run it with this folder's settings; {port}, {port1}..{port9} and {name} are filled in
     rooms set KEY=VALUE...                     add settings for every folder of this project, such as DATABASE_URL=postgres://localhost/{name}
     rooms env                                  print the settings, for a script or a test
     rooms list | forget [FOLDER]               who has what; forget the folder's place (its number is never given again)

A room is 10 ports, a name such as shop_7, a temp and a cache folder. --only takes something there is one of (gpu, emulator): it waits its turn.
"""
import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

FIRST, WIDTH, LAST = 20000, 10, 32000    # below the ports Linux (32768 up) and Windows (49152 up) hand out by themselves
HOME = Path(os.environ.get("ROOMS_DIR", Path.home() / ".rooms"))


class Lock:
    """An operating-system lock on one file; it goes when its holder exits, however that happens."""

    def __init__(self, name, wait_s=20.0, waiting=None):
        self.path, self.wait_s, self.waiting = HOME / f"{name}.lock", wait_s, waiting

    def __enter__(self):
        HOME.mkdir(parents=True, exist_ok=True)
        self.fh, end = open(self.path, "a+b"), None if self.wait_s is None else time.monotonic() + self.wait_s
        while True:
            try:
                self.fh.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if self.waiting:
                    print(self.waiting, file=sys.stderr, flush=True)
                    self.waiting = None
                if end and time.monotonic() > end:
                    self.fh.close()
                    raise SystemExit(f"{self.path} is held; try again") from None
                time.sleep(0.2)

    def __exit__(self, *_):
        self.fh.close()


def places(folder):
    """(the folder that gets the room, the project it belongs to): a linked git worktree has its own room in the same project."""
    folder = Path(folder).resolve()
    for d in (folder, *folder.parents):
        if (d / ".git").is_dir():
            return d, d
        if (d / ".git").is_file():
            git_dir = (d / (d / ".git").read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()).resolve()
            return d, git_dir.parents[2] if git_dir.parent.name == "worktrees" else d
    return folder, folder


def load():
    f = HOME / "rooms.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"next": 1, "rooms": {}, "settings": {}}


def save(data):
    tmp = HOME / "rooms.json.tmp"
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, HOME / "rooms.json")


def free(port):
    """Whether a program could listen on this port now; Windows also refuses ports it keeps for itself."""
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as s:
                if os.name == "nt":
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                s.bind((host, port))
        except OSError:
            if family == socket.AF_INET:
                return False
    return True


def room(folder):
    """This folder's room, made on first use: {number, port, name, project}."""
    where, project = places(folder)
    with Lock("rooms"):
        data = load()
        mine = data["rooms"].get(where.as_posix())
        if not mine:
            while True:
                n = data["next"]
                port, data["next"] = FIRST + WIDTH * n, n + 1
                if port + WIDTH > LAST:
                    raise SystemExit(f"no ports left below {LAST}: remove {HOME / 'rooms.json'} once no project uses its names any more")
                if all(free(port + i) for i in range(WIDTH)):
                    break
            word = re.sub(r"[^a-z0-9]+", "_", project.name.lower()).strip("_")[:30] or "room"
            mine = data["rooms"][where.as_posix()] = {"number": n, "port": port, "name": f"{word}_{n}", "project": project.as_posix()}
            save(data)
        return mine, data["settings"].get(project.as_posix(), {}), where != project


def fill(text, mine):
    """`text` with {port}, {port1}..{port9} and {name} filled in; other braces stay as they are."""
    return re.sub(r"\{(?:port(\d?)|(name))\}", lambda m: mine["name"] if m[2] else str(mine["port"] + int(m[1] or 0)), text)


def settings(mine, own, worktree):
    """The variables a command gets."""
    own_dir = HOME / mine["name"]
    out = {"PORT": str(mine["port"]), "ROOM": mine["name"], **{k: (own_dir / "tmp").as_posix() for k in ("TMPDIR", "TMP", "TEMP")},
           "XDG_CACHE_HOME": (own_dir / "cache").as_posix()}
    if worktree:    # the main checkout keeps docker's usual name, or its volumes would seem empty
        out["COMPOSE_PROJECT_NAME"] = mine["name"]
    return out | {k: fill(v, mine) for k, v in own.items()}


def fixed_ports(folder):
    """Ports a compose file gives to one container for good: two rooms can't both have them."""
    out = []
    for f in (Path(folder, n) for n in ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")):
        text = f.read_text(encoding="utf-8", errors="replace") if f.is_file() else ""
        out += [f"{f.name}: {m}" for m in re.findall(r"^\s*-\s*[\"']?(?:[\d.]+:)?(\d{2,5}):\d{2,5}", text, re.MULTILINE)]
    return out


def run(command, only):
    mine, own, worktree = room(Path.cwd())
    command = [fill(c, mine) for c in command]
    used = " ".join(command + list(own.values()))
    if taken := [p for p in range(mine["port"], mine["port"] + WIDTH) if str(p) in used and not free(p)]:
        raise SystemExit(f"port {taken[0]} of this folder's room is in use: is it still running from before? Stop it, then run this again")
    for p in fixed_ports(Path.cwd()) if command[0].startswith("docker") else []:
        print(f"{p} is a fixed port, so only one copy can run: write it as ${{PORT}} to give each folder its own", file=sys.stderr)
    env = os.environ | settings(mine, own, worktree)
    for k in ("TMPDIR", "XDG_CACHE_HOME"):
        Path(env[k]).mkdir(parents=True, exist_ok=True)
    exe = shutil.which(command[0]) or command[0]
    held = []
    try:
        for name in sorted(set(only)):    # one order for everyone, so two commands never wait on each other
            held.append(Lock(f"only-{re.sub(r'[^A-Za-z0-9_-]', '_', name)}", None, f"waiting for {name}").__enter__())
        return subprocess.run([exe, *command[1:]], env=env, check=False).returncode
    except FileNotFoundError:
        raise SystemExit(f"{command[0]!r} is not a program") from None
    except KeyboardInterrupt:
        return 130
    finally:
        for lock in held:
            lock.__exit__()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rooms", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="verb", required=True)
    r = sub.add_parser("run")
    r.add_argument("--only", action="append", default=[])
    r.add_argument("command", nargs=argparse.REMAINDER)
    sub.add_parser("set").add_argument("pairs", nargs="+")
    sub.add_parser("env")
    sub.add_parser("list")
    sub.add_parser("forget").add_argument("folder", nargs="?", default=".")
    a = ap.parse_args(argv)
    if a.verb == "run":
        command = a.command[1:] if a.command[:1] == ["--"] else a.command
        return run(command, a.only) if command else ap.error("no command to run")
    if a.verb == "set":
        if bad := [p for p in a.pairs if not re.match(r"[A-Za-z_]\w*=", p)]:
            ap.error(f"write it as KEY=VALUE, not {bad[0]!r}")
        project = places(Path.cwd())[1].as_posix()
        with Lock("rooms"):
            data = load()
            data["settings"].setdefault(project, {}).update(p.split("=", 1) for p in a.pairs)
            save(data)
    elif a.verb == "env":
        print("\n".join(f"{k}={v}" for k, v in settings(*room(Path.cwd())).items()))
    elif a.verb == "list":
        for folder, m in load()["rooms"].items():
            print(f"{m['name']}  ports {m['port']}-{m['port'] + WIDTH - 1}  {folder}{'' if Path(folder).is_dir() else '  (folder is gone)'}")
    else:
        where = places(a.folder)[0].as_posix()
        with Lock("rooms"):
            data = load()
            if not (gone := data["rooms"].pop(where, None)):
                raise SystemExit(f"{where} has no room")
            save(data)
        print(f"forgot {gone['name']}; its databases, volumes and {HOME / gone['name']} are still there")
    return 0


if __name__ == "__main__":
    sys.exit(main())
