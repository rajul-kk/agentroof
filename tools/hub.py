"""A task list several computers share: one ref in a git repo, changed only if nobody changed it first (README.md)."""
import json
import os
import subprocess
import time
import urllib.request
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from random import uniform
from urllib.parse import urlsplit

SYNCED, FETCHED, TIP = "refs/devloop/synced", "refs/devloop/fetched", "refs/devloop/tip"
FIXED = ("status", "claim", "accepted", "ended_by")
MARKS = ("-c", "user.name=devloop", "-c", "user.email=devloop@localhost")


class Refused(SystemExit):
    """The shared repo did not take the write."""


class Moved(Refused):
    """Someone changed the shared list first."""


def git(repo, *args, inp=None):
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], input=(inp or "").encode(), capture_output=True, timeout=60,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"})
    except subprocess.TimeoutExpired:
        raise Refused(f"git {args[0]}: no answer in 60 s") from None
    out, err = (b.decode("utf-8", "replace").strip() for b in (r.stdout, r.stderr))
    if r.returncode:
        raise Refused(f"git {args[0]}: {err or out}")
    return out


def of(path):
    """The `hub` entry ({url, branch}) of a shared task list, else None."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc.get("hub") if isinstance(doc, dict) else None


def ref(hub):
    return f"refs/devloop/{hub['branch']}"


def remote(repo, hub, name):
    """The commit a ref of the shared repo is at, or ""."""
    return git(repo, "ls-remote", hub["url"], name)[:40]


def checked(url, branch):
    """The `hub` entry for a repo whose clock every computer can read: an https address, or a folder on this computer."""
    if urlsplit(url).scheme != "https" and not Path(url).is_dir():
        raise SystemExit(f"{url}: use the repo's https address, whose host also gives the time claims expire by")
    return {"url": url, "branch": branch}


def clock(hub):
    """The shared repo's time, so a computer's wrong clock can't end a claim; a repo on disk uses this computer's."""
    url = urlsplit(hub["url"])
    if url.scheme != "https":
        return datetime.now().astimezone()
    head = urllib.request.Request(f"https://{url.hostname}", method="HEAD")
    try:
        with urllib.request.urlopen(head, timeout=15) as r:
            return parsedate_to_datetime(r.headers["Date"]).astimezone()
    except (OSError, TypeError, ValueError) as exc:
        raise Refused(f"no time from {url.hostname}: {exc}") from None


def fetch(path, hub):
    """The shared list as it is now."""
    repo = Path(path).parent
    git(repo, "fetch", "-q", "--no-write-fetch-head", "--no-tags", hub["url"], f"+{ref(hub)}:{FETCHED}")
    return shown(repo, FETCHED)


def shown(repo, name):
    return json.loads(git(repo, "cat-file", "blob", f"{name}:tasks.json"))


def keep(path, text, write):
    """Make `text`, the list at FETCHED, this computer's copy."""
    write(path, text)
    git(Path(path).parent, "update-ref", SYNCED, FETCHED)


def pull(path, hub, write):
    """Bring this computer's copy up to date; refused while it holds edits the shared list lacks."""
    mine = json.loads(Path(path).read_text(encoding="utf-8"))
    if mine != shown(Path(path).parent, SYNCED) and mine != shown(Path(path).parent, FETCHED):
        raise Refused(f"{path} was edited here: share the edits with `taskgraph.py {path} send`")
    new = fetch(path, hub)
    if new != mine:
        write(path, json.dumps(new, indent=1))
    git(Path(path).parent, "update-ref", SYNCED, FETCHED)


def push(path, hub, text, write, work=None, first=False):
    """Replace the shared list, and move the branch to `work` in the same step, unless the list changed since the fetch."""
    repo = Path(path).parent
    old = "" if first else git(repo, "rev-parse", FETCHED)
    tree = git(repo, "mktree", inp=f"100644 blob {git(repo, 'hash-object', '-w', '--stdin', inp=text)}\ttasks.json\n")
    new = git(repo, *MARKS, "commit-tree", tree, *(["-p", old] if old else []), "-m", "tasks")
    try:
        git(repo, "push", "-q", "--atomic", f"--force-with-lease={ref(hub)}:{old}", hub["url"], f"{new}:{ref(hub)}",
            *([f"{work}:refs/heads/{hub['branch']}"] if work else []))
    except Refused as exc:
        try:
            now = remote(repo, hub, ref(hub))
        except Refused:
            raise Refused(f"no answer from the shared repo, so the change may or may not be in: look before you repeat it ({exc})") from None
        if now != new:                              # equal: it landed and only the answer was lost
            raise (Moved("the shared list kept changing; try again") if now != old else exc) from None
    git(repo, "update-ref", FETCHED, new)
    keep(path, text, write)


def retried(fn):
    """Run `fn` again from a fresh read when another computer wrote first."""
    def again(*args, **kwargs):
        for left in range(9, -1, -1):
            try:
                return fn(*args, **kwargs)
            except Moved:
                if not left:
                    raise
                time.sleep(uniform(0, 1))
    return again


def merged(old, mine, new):
    """`new` with the edits that turned `old` into `mine`; refused where both changed one entry, or for a claim or status."""
    out = json.loads(json.dumps(new))
    for part in {*old, *mine} - {"tasks"}:
        if mine.get(part) != old.get(part):
            if new.get(part) != old.get(part) or part == "hub":
                raise Refused(f"{part}: changed on the shared list too; redo that edit on the new copy")
            out.pop(part, None)
            out |= {part: mine[part]} if part in mine else {}
    for t in [*mine["tasks"], *(old["tasks"].keys() - mine["tasks"].keys())]:
        was, now = old["tasks"].get(t), mine["tasks"].get(t)
        if was == now:
            continue
        if new["tasks"].get(t) != was:
            raise Refused(f"{t}: changed on the shared list too; redo that edit on the new copy")
        if now is None or any(now.get(k) != (was or {"status": "todo"}).get(k) for k in FIXED if k in now or k in (was or {})):
            raise Refused(f"{t}: use claim, release, done or drop to change who has it or its state")
        out["tasks"][t] = now
    return out


def gated(hub):
    """Whether GitHub requires a check on the shared branch; False when that can't be seen (another host, no `gh`)."""
    project = urlsplit(hub["url"]).path.strip("/").removesuffix(".git")
    try:
        r = subprocess.run(["gh", "api", f"repos/{project}/rules/branches/{hub['branch']}"], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and b"required_status_checks" in r.stdout


def tip(repo, hub):
    """Fetch the shared branch; its newest commit."""
    git(repo, "fetch", "-q", "--no-write-fetch-head", "--no-tags", hub["url"], f"+refs/heads/{hub['branch']}:{TIP}")
    return git(repo, "rev-parse", TIP)
