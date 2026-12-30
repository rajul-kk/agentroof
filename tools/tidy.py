"""What a project's working files need: notes grown too long, backup clutter, and whether it must run on other systems.

CLI: python tidy.py [status] [folder]
     python tidy.py trim <file.md> [--keep-kb 24] [--carry <file>|none] [--apply]    (behaviour: README.md)
"""
import argparse
import os
import re
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

from stalelock import write_atomic

LIMIT_KB = {"context.md": 60, "handoff.md": 12, "goals.md": 24, "ambitions.md": 40, "untangle-log.md": 40, "docs/untangle-log.md": 40}
KEEP_KB = 24
MANY_BACKUPS = 20
BACKUP = re.compile(r"\.(bak|orig|rej)\b|~$")
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv"}
LIVE = re.compile(r"\b(owner|standing|must|never|always|do not|don't|todo|pending|waits?|waiting|blocked|open|running|launched|queued"
                  r"|next|not yet|owed|unresolved)\b", re.IGNORECASE)


def too_long(folder):
    """Each working file over its limit, with the command that shortens it."""
    out = []
    for name, limit in LIMIT_KB.items():
        f = Path(folder) / name
        if f.is_file() and (kb := f.stat().st_size / 1024) > limit:
            out.append(f"{f.as_posix()} is {kb:.0f} KB (limit {limit}): shorten it with tidy.py trim, which archives what it takes out")
    return out


def clutter(folder, seconds=1.5):
    """(backup files, their MB, whether the whole folder was looked at in time)."""
    n = size = 0
    end = time.monotonic() + seconds
    for root, dirs, files in os.walk(folder):
        if time.monotonic() > end:
            return n, size / 2**20, False
        dirs[:] = [d for d in dirs if d not in SKIP]
        for f in files:
            if BACKUP.search(f):
                n += 1
                try:
                    size += os.path.getsize(os.path.join(root, f))
                except OSError:    # deleted since the listing
                    pass
    return n, size / 2**20, True


def systems(folder):
    """The operating systems the project's CI runs on."""
    text = "".join(f.read_text(encoding="utf-8", errors="replace") for f in (Path(folder) / ".github" / "workflows").glob("*.y*ml"))
    return sorted(set(re.findall(r"\b(windows|ubuntu|macos)-(?:latest|\d)", text)))


def report(folder):
    out = too_long(folder)
    n, mb, whole = clutter(folder)
    if n > MANY_BACKUPS:
        out.append(f"{Path(folder).as_posix()} holds {n}{'' if whole else ' or more'} backup files ({mb:.0f} MB): list them, "
                   "delete the ones you made and no longer need, ask about the rest")
    if len(runs := systems(folder)) > 1:
        out.append(f"{Path(folder).as_posix()} runs on {', '.join(runs)}: before calling code done, go through cross-os.md (devloop skill)")
    return out


def split(data, keep):
    """(older part, newest part of at most `keep` bytes), cut where an entry or a section starts."""
    starts = [m.start() for m in re.finditer(rb"^(?:- |#)", data, re.MULTILINE)]
    at = next((i for i in starts if i >= len(data) - keep), len(data)) if keep < len(data) else 0
    return data[:at], data[at:]


def hide(path):
    """List the file in the repo's own `info/exclude`, unless git ignores it already or there is no repo."""
    def git(*args):
        return subprocess.run(["git", "-C", str(path.parent), *args], capture_output=True, text=True, encoding="utf-8", check=False)
    if git("check-ignore", "-q", path.name).returncode == 1:
        exclude = path.parent / git("rev-parse", "--git-path", "info/exclude").stdout.strip()
        exclude.parent.mkdir(exist_ok=True)
        old = exclude.read_text(encoding="utf-8") if exclude.is_file() else ""
        prefix = git("rev-parse", "--show-prefix").stdout.strip()
        write_atomic(exclude, f"{old}{'' if old.endswith(chr(10)) or not old else chr(10)}/{prefix}{path.name}\n")


def keep_out_of_git(path, archive):
    """Keep the archive out of git when the file it came from is kept out."""
    if subprocess.run(["git", "-C", str(path.parent), "check-ignore", "-q", path.name], capture_output=True, check=False).returncode == 0:
        hide(archive)


def trim(path, keep_kb=KEEP_KB, carry=None, today=None):
    """Move all but the newest `keep_kb` to `<name>-archive.md` word for word, with `carry` on top; the archive's path."""
    path = Path(path)
    archive = path.with_name(f"{path.stem}-archive.md")
    before = path.read_bytes()
    old, new = split(before, int(keep_kb * 1024))
    if not old:
        raise SystemExit(f"{path} is already under {keep_kb:g} KB")
    keep_out_of_git(path, archive)
    with open(archive, "ab") as f:
        f.write(f"\n\n# Moved from {path.name} on {today or date.today()}\n\n".encode() + old)
        f.flush()
        os.fsync(f.fileno())
    if not archive.read_bytes().endswith(old):
        raise SystemExit(f"{archive} does not hold what was moved; {path} is unchanged")
    title = b"" if carry and carry.startswith("# ") else next((ln + b"\n\n" for ln in old.splitlines()[:1] if ln.startswith(b"# ")), b"")
    head = title + (carry.strip() + "\n\n" if carry else "").encode() + (
        f"Older entries, word for word: `{archive.name}`. Search it before redoing anything.\n\n").encode()
    now = path.read_bytes()    # another session may have added a line meanwhile
    if not now.startswith(before):
        raise SystemExit(f"{path} was rewritten meanwhile and is unchanged; run it again (the archive has an extra copy)")
    write_atomic(path, head + new + now[len(before):])
    return archive


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tidy", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("status").add_argument("folder", nargs="?", default=".")
    t = sub.add_parser("trim")
    t.add_argument("file", type=Path)
    t.add_argument("--keep-kb", type=float, default=KEEP_KB, help="newest part that stays (0: only what --carry holds)")
    t.add_argument("--carry", help="file with what must stay in view: standing rules, open items, facts still needed; or none")
    t.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd != "trim":
        print("\n".join(report(getattr(a, "folder", "."))) or "nothing to tidy")
        return 0
    if a.apply:
        if not a.carry:
            raise SystemExit("write what must stay in view to a file and pass --carry <file>, or --carry none if nothing must")
        text = None if a.carry == "none" else Path(a.carry).read_text(encoding="utf-8")
        size = a.file.stat().st_size
        archive = trim(a.file, a.keep_kb, text)
        print(f"{a.file}: {size / 1024:.0f} KB -> {a.file.stat().st_size / 1024:.0f} KB; the rest is in {archive}")
        return 0
    old, new = split(a.file.read_bytes(), int(a.keep_kb * 1024))
    lines = old.decode("utf-8", "replace").splitlines()
    print(f"would move {len(lines)} lines ({len(old) / 1024:.0f} KB) and keep the newest {len(new) / 1024:.0f} KB. "
          "Headings and lines that may still matter; check each against reality:")
    for n, line in enumerate(lines, 1):
        if line.startswith("#") or LIVE.search(line):
            print(f"{n}: {line[:220]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
