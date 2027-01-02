"""Claude Code hooks for the dev loop: python hooks.py session | bash-guard | memory-check | comment-check | stop |
pre-compact | stuck (behaviour: README.md)."""
import json
import ntpath
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import stackconfig
from stackconfig import CFG

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from gitguard import COMMITQ, norm, plans  # noqa: E402
SCHED = Path(CFG["commit_schedule"])
MEMORY_DIRS = (Path(CFG["memory_dir"]).name, r"\memory" + "\\", "/memory/")
NUDGES = Path(CFG["events_log"]).parent / "stop-nudges.json"
STUCK, STUCK_AT = Path(CFG["events_log"]).parent / "stuck.json", 3
CODE_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".sh", ".ps1", ".rs", ".go", ".c", ".cc", ".cpp", ".h", ".java", ".rb"}
DEF_DOC = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+(\w+)[^\n]*:[ \t]*\n\s*[rbuRBU]?(\"\"\"|''')(.*?)\2",
                     re.MULTILINE | re.DOTALL)
NARRATION = re.compile(r"\b(previously|now (?:uses|does|returns|takes)|changed (?:from|to)|"
                       r"was (?:added|changed|removed|fixed|wrong)|(?:per|after|from) (?:the )?(?:review|owner)|"
                       r"review (?:round|finding)|reviewer (?:asked|said|found)|as requested|we (?:added|changed|now)|"
                       r"(?:fixed|changed|added|removed) (?:on )?\d{1,2} [A-Z][a-z]{2}|R\d+ (?:finding|fix))\b",
                       re.IGNORECASE)
STOP_REASON = re.compile(r"^\W*Stopping:\s*(\S.*)", re.MULTILINE | re.IGNORECASE)

# the tool must be the command word, so `echo "python <<EOF"` is not a heredoc to python
HEREDOC = re.compile(r"(?:^|[\s;&|(])(python3?|py|sed|perl|node|cat|tee)(?:\.exe)?\s[^\n]*<<-?\s*(['\"]?)(\w+)\2",
                     re.MULTILINE)
# the Bash tool halves every `\\` even inside a quoted heredoc, while a lone `\n` or `C:\Users` arrives intact;
# an unquoted delimiter also lets bash rewrite `\$`, `` \` `` and a line-ending backslash
CHANGED = {True: re.compile(r"\\\\"), False: re.compile(r"\\\\|\\\$|\\`|\\$", re.MULTILINE)}
QUOTED = r""""(?:\\.|[^"\\])*"|'[^']*'"""
VALUE = rf"""(?:{QUOTED}|[^\s"';&|])+"""
GIT = rf"\bgit\b((?:\s+(?:-[Cc]\s+{VALUE}|(?!-[Cc]\s)-{VALUE}))*)\s+"    # git and its options before the subcommand
GIT_WRITE = re.compile(GIT + r"(?:commit|push)\b")
GIT_DIR = re.compile(rf"\s-C\s*({VALUE})")
PUBLISHED = re.compile(GIT + r"commit\b|\bgh\s+pr\s+(?:create|edit|comment)\b")
SAID = re.compile(rf"\s(?:-[a-zA-Z]*[mbt]|--(?:message|body|title))[=\s]*({QUOTED})")
SAID_IN = re.compile(rf"\s(?:-[a-zA-Z]*F|--(?:file|body-file))[=\s]*({VALUE})")
# config block_hand_pushes: pushes are the schedulers' job only, never by hand, in any repo
HAND_PUSH = re.compile(GIT + r"(?:push|remote\s+(?:add|set-url))\b|\bgh\s+repo\s+create\b")
# skipping or redirecting git hooks would bypass gitguard.py, the git-side copy of these rules
SKIP_HOOKS = re.compile(r"\bgit\b[^\n;&|]*(\s--no-verify\b|core\.hooksPath(=|\s+[^\s-]))", re.IGNORECASE)
COMMIT_N = re.compile(GIT + rf"commit(?:[ \t]+{VALUE})*?[ \t]+-[aeiopqsvz]*n")    # -n is short for --no-verify
CD = re.compile(r"\b(?:cd|Set-Location|sl|pushd|Push-Location)\s+(?:-Path\s+|-LiteralPath\s+)?(\"[^\"]+\"|'[^']+'|[^\s;&|]+)",
                re.IGNORECASE)


def scheduled_repos(sched=SCHED):
    return [norm(d["repo"]) for d in plans(sched) if "repo" in d]


def heredoc_with_backslash(cmd):
    """The tool a heredoc feeds when its body holds a backslash sequence that would arrive changed, else None."""
    for m in HEREDOC.finditer(cmd):
        body = []
        for ln in cmd[m.end():].split("\n")[1:]:
            if ln.strip() == m.group(3):
                break
            body.append(ln)
        if CHANGED[bool(m.group(2))].search("\n".join(body)):
            return m.group(1)
    return None


def by_file(cmd):
    """`cmd` with every heredoc body that would arrive changed saved to a file it reads instead; None when bash was meant to fill in the body."""
    import hashlib
    import time
    folder, out, at = Path(CFG["events_log"]).parent / "scripts", "", 0
    for m in HEREDOC.finditer(cmd):
        end = re.compile(rf"^[ \t]*{re.escape(m.group(3))}[ \t]*$", re.MULTILINE).search(cmd, m.end())
        first = cmd.find("\n", m.end())
        if m.start() < at or not end or first < 0:
            continue
        body = cmd[first + 1:end.start()]
        if not CHANGED[bool(m.group(2))].search(body):
            continue
        if not m.group(2) and re.search(r"(?<!\\)[$`]", body):
            return None
        mark = re.search(r"<<-?\s*(['\"]?)\w+\1$", m.group(0))
        body = re.sub(r"^\t+", "", body, flags=re.MULTILINE) if mark.group(0).startswith("<<-") else body
        body = body if m.group(2) else re.sub(r"\\([\\$`])", r"\1", body.replace("\\\n", ""))
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.iterdir():
            if time.time() - old.stat().st_mtime > 86400:
                old.unlink(missing_ok=True)
        f = folder / f"{hashlib.sha1(body.encode()).hexdigest()[:10]}.txt"
        f.write_text(body, encoding="utf-8", newline="\n")
        out += cmd[at:m.start() + mark.start()] + f'< "{f.as_posix()}"' + cmd[m.end():first]
        at = end.end()
    return out + cmd[at:]


def step_into(folder, path):
    """The folder `cd path` leads to from `folder`; a path with a shell variable is returned as it is."""
    path = os.path.expanduser(path.replace('"', "").replace("'", ""))
    if os.name == "nt":
        path = re.sub(r"^/([A-Za-z])(?:/|$)", r"\1:/", path)    # Git Bash's /d/Work
    return path if "$" in path else ntpath.normpath(ntpath.join(folder, path))


def queued_repo_commit(cmd, cwd, repos):
    """The scheduled repo a `git commit`/`git push` in `cmd` would touch, else None."""
    for m in GIT_WRITE.finditer(cmd):
        where = cwd or ""
        for path in CD.findall(cmd[:m.start()]) + GIT_DIR.findall(m.group(1)):
            where = step_into(where, path)
        where = norm(where)
        for r in repos:
            if where == r or where.startswith(r + "/"):
                return r
    return None


def deny(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def bash_guard(event, repos=None):
    cmd = event.get("tool_input", {}).get("command", "")
    tool = heredoc_with_backslash(cmd)
    if tool:
        import learn
        learn.hit("L15", event.get("cwd") or "")
        return deny(f"Blocked by the L15 hook: a heredoc fed to {tool} holds a backslash sequence that arrives changed "
                    "(`\\\\` is halved; with an unquoted delimiter also `\\$`, `\\`` and a line-ending `\\`). A lone "
                    "backslash such as `\\n` or `C:\\Users` is fine. " +
                    (f"The text is saved as you wrote it; run this instead:\n{ready}" if (ready := by_file(cmd)) else
                     "Write the text with the Write/Edit tool and run the file instead."))
    if CFG["block_hand_pushes"] and HAND_PUSH.search(cmd):
        return deny("Blocked by the push hook: pushes and remotes are the schedulers' job, never by hand (the "
                    "commit-queue skill). Queue the commit with commitq.py add instead.")
    if SKIP_HOOKS.search(cmd) or COMMIT_N.search(re.sub(QUOTED + '|"(?s:.*)', "x", cmd)):    # an unclosed quote runs to the end
        return deny("Blocked by the hooks guard: --no-verify (-n) and core.hooksPath skip the git hooks (gitguard.py). "
                    "Queue the commit with commitq.py add instead.")
    repo = GIT_WRITE.search(cmd) and queued_repo_commit(cmd, event.get("cwd"), scheduled_repos() if repos is None else repos)
    if repo:
        return deny(f"Blocked by the commit-queue hook: {repo} is committed and pushed only through "
                    f"{COMMITQ} add, which the timer paces. Queue the commit instead.")
    return no_credit(cmd, event.get("cwd")) or no_room(cmd, event.get("cwd")) or no_port(cmd, event.get("cwd"))


def no_credit(cmd, cwd=None):
    """Refuses a commit or pull request whose text breaks a house rule that is on."""
    import houserules
    for m in PUBLISHED.finditer(cmd):
        where = cwd or "."
        for path in CD.findall(cmd[:m.start()]) + GIT_DIR.findall(m.group(1) or ""):
            where = step_into(where, path)
        said = " ".join(SAID.findall(cmd[m.end():]) + [text_of(step_into(where, f)) for f in SAID_IN.findall(cmd[m.end():])])
        if why := houserules.message_problem(said, where):
            return deny(f"Blocked by the house rules: {why}.")
    return None


def text_of(path):
    """What a file says, or nothing when it can't be read yet."""
    try:
        return Path(path.replace(ntpath.sep, "/")).read_text(encoding="utf-8", errors="replace")    # step_into writes Windows slashes
    except OSError:
        return ""


def no_room(cmd, cwd=None):
    """Refuses a heavy command while memory is short or other jobs wait, and says how to queue it."""
    import heavy
    if "jobs" not in CFG["modules"] or not heavy.is_heavy(cmd) or not stackconfig.setting("queue", cwd):
        return None
    import slots
    jobq = f'"{Path(sys.executable).as_posix()}" "{(HERE / "jobq.py").as_posix()}"'
    why = heavy.advice(cmd, slots.memory_gb()[1], len(slots.waiting(slots.ROOT)), jobq)
    return deny(why) if why else None


def no_port(cmd, cwd=None):
    """Refuses a server whose port is taken, and says how to start it in its folder's own room."""
    import heavy
    for path in CD.findall(cmd):
        cwd = step_into(cwd or "", path)
    cwd = cwd or "."
    if not heavy.server_ports(cmd, cwd) or not stackconfig.setting("rooms", cwd):
        return None
    import rooms
    why = heavy.own_port(cmd, rooms.free, f'"{Path(sys.executable).as_posix()}" "{(HERE / "rooms.py").as_posix()}"', cwd)
    return deny(why) if why else None


def memory_check(event):
    path = str(event.get("tool_input", {}).get("file_path", ""))
    if not any(d in path for d in MEMORY_DIRS):
        return None
    import memlint
    found = memlint.lint()
    if not found:
        return None
    text = ("memlint after this memory edit:\n" + "\n".join(found[:20]) +
            f"\n(INDEX.md is the source: `python {(HERE / 'memlint.py').as_posix()} --fix` rewrites the copies.)")
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}


def comment_problems(path, text):
    """Lines that break devloop step 2 (comments minimal) in code just written: long docstrings, narration, density."""
    suffix = Path(path).suffix.lower()
    if suffix not in CODE_EXT:
        return []
    found = []
    if suffix == ".py":
        for m in DEF_DOC.finditer(text):
            if (n := m.group(3).strip().count("\n") + 1) > 3:
                found.append(f"a {n}-line docstring under `{m.group(1)}`")
    comments = [c for ln in text.splitlines() if (c := full_or_trailing_comment(ln, suffix))]
    found += [f"narration comment: `{c[:80]}`" for c in comments if NARRATION.search(c)]
    code = [ln.strip() for ln in text.splitlines() if ln.strip()]
    whole = [ln for ln in code if ln.startswith(comment_mark(suffix)) and not ln.startswith("#!")]
    if len(code) >= 15 and len(whole) >= 6 and len(whole) > 0.25 * len(code):
        found.append(f"{len(whole)} comment-only lines in {len(code)} non-blank lines")
    return found


def comment_mark(suffix):
    return "#" if suffix in (".py", ".sh", ".ps1", ".rb") else "//"


def full_or_trailing_comment(line, suffix):
    mk, s = comment_mark(suffix), line.strip()
    if s.startswith(mk) and not s.startswith(("#!", "# noqa", "# type:", "# -*-")):
        return s[len(mk):].strip()
    if f"  {mk} " in line:
        before, after = line.split(f"  {mk} ", 1)
        before = re.sub(r"\\.", "", before)
        if before.count('"') % 2 == 0 and before.count("'") % 2 == 0:   # an odd quote count: the mark is in a string
            return after.strip()
    return None


LIVE_COPY = ("{path} is in the copy every agent on this computer runs, so this edit is live now and untested. Undo it, change a git worktree "
             "of that folder instead, and land it with `safemerge --land <branch> python tools/selftest.py`.")


def live_copy(path):
    """Whether `path` is a tracked file of the installed stack itself, not of a worktree or its untracked notes."""
    root = Path(CFG["skills_dir"]).resolve()
    if not path or not Path(path).resolve().is_relative_to(root) or not (root / ".git").is_dir():
        return False
    import subprocess
    return subprocess.run(["git", "-C", str(root), "ls-files", "--error-unmatch", str(Path(path).resolve())],
                          capture_output=True, check=False).returncode == 0


def comment_check(event):
    ti = event.get("tool_input", {})
    path = str(ti.get("file_path", ""))
    text = "\n".join([ti.get("content") or "", ti.get("new_string") or ""] +
                     [e.get("new_string", "") for e in ti.get("edits") or []])
    import autolint
    import learn
    out = [LIVE_COPY.format(path=path)] if live_copy(path) else []
    if stackconfig.setting("short_comments", Path(path).parent) and (found := comment_problems(path, text)):
        learn.hit("L145", path)
        out.append(f"comment-check on {path} (devloop step 2: a one-line docstring, plus usage for scripts; a comment "
                   "only where the code can't say why; no history or review narration). Trim now:\n- " +
                   "\n- ".join(found[:8]))
    try:
        known = autolint.check_edit(path, text)
    except Exception as exc:  # noqa: BLE001  the comment findings must still get through
        known = []
        print(f"hooks.py autolint: {type(exc).__name__}: {exc}", file=sys.stderr)
    if Path(path).suffix.lower() == ".py" and "import" in text:
        import separation
        try:
            loop = separation.load_loop(path, text)
        except Exception as exc:  # noqa: BLE001
            loop = None
            print(f"hooks.py separation: {type(exc).__name__}: {exc}", file=sys.stderr)
        if loop:
            out.append(f"separation: this import closes a loop as the files load: {' -> '.join(loop)}. Move what they share "
                       "into a file both import, or pass it in as an argument (devloop step 4, untangle.md).")
    if known:
        for lint in sorted({i for i, _ in known}):
            learn.hit(lint, path)
        out.append(f"autolint on {path}: mistakes made before. Fix them now, or if one is wrong here run "
                   f'`python {(HERE / "learn.py").as_posix()} false <Lnn> "<why>"`:\n- ' +
                   "\n- ".join(f"{i} {msg}" for i, msg in known[:8]))
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "\n".join(out)}} if out else None


def session(event):
    import io
    from contextlib import redirect_stdout

    import loop
    buf = io.StringIO()
    with redirect_stdout(buf):
        loop.main(["status"])
    import lessons
    known = lessons.entries(event.get("cwd") or os.getcwd())
    arch = [f"{e['id']} {e['title']}" for e in known if e["category"] == "architecture"]
    text = ("loop.py status at session start:\n" + buf.getvalue() +
            (f"\n{len(known)} lints apply to this project (`lessons.py list`); claiming a task shows the ones it may repeat. "
             "Architecture lints, for any design (full text: `lessons.py list architecture`, then `lessons.py for <files>`):\n" +
             "\n".join(arch) if arch else ""))
    text += here_rules(event.get("cwd"))
    path, sid8, left = graph_session(event) if event.get("source") == "compact" else (None, "", None)
    if left is not None:
        import taskgraph
        text += (f"\n\nJust compacted: read {path.parent / 'handoff.md'} ({age(path.parent / 'handoff.md')}) and "
                 f"your snapshot {taskgraph.snapshot_path(path, sid8)} before acting, then rewrite handoff.md if it is stale.")
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}


def here_rules(cwd):
    """The optional rules on or off for this project where the instruction file says otherwise."""
    root = CFG["skills_dir"]
    known = " ".join(Path(f).read_text(encoding="utf-8") for f in CFG["instruction_files"][:1] if Path(f).is_file())
    add, drop = [], []
    for on, text in stackconfig.optional_rules(root, cwd).values():
        title = text.split("**")[1]
        if on != (f"- **{title}**" in known):
            (add if on else drop).append(stackconfig.fill(text, CFG) if on else title)
    return ("\n\nThe owner's rules for this project too:\n" + "\n".join(add) if add else "") + (
        f"\n\nThe owner turned these rules off for this project: {', '.join(drop)}." if drop else "")


def graph_session(event, path=None):
    """(tasks.json, session id's first 8 chars, work_left) for the hook event's project; work_left None if not ours."""
    import taskgraph
    path, sid8 = path or taskgraph.project_tasks(event.get("cwd")), str(event.get("session_id", ""))[:8]
    return path, sid8, taskgraph.work_left(taskgraph.load(path), sid8) if path else None


def age(path):
    if not path.exists():
        return "missing"
    mins = int((datetime.now().timestamp() - path.stat().st_mtime) // 60)
    return f"written {mins} min ago"


def stop(event, path=None):
    """Sends a session that worked the task graph back to work while it holds a task or agent tasks are free."""
    import eventlog
    import flags
    cap = CFG["stop_nudges"]
    path, sid8, left = graph_session(event, path)
    if not cap or not left or not (left[0] or left[1]) or not stackconfig.setting("nudges", event.get("cwd")):
        return None
    if m := STOP_REASON.search(event.get("last_assistant_message") or ""):
        eventlog.emit("stop-guard", "stopped", session=sid8, reason=m.group(1)[:300])
        return None
    if flags.session_pause(path, sid8):
        eventlog.emit("stop-guard", "paused", session=sid8)
        return None
    if event.get("background_tasks"):    # Claude Code wakes the session when one exits (eventlog.py wait)
        eventlog.emit("stop-guard", "waiting", session=sid8)
        return None
    held, free, mark = left
    def step(last):
        n = last.get("n", 0) if last.get("mark") == mark else 0     # progress since the last nudge resets the cap
        return None if n >= cap else {"n": n + 1, "mark": mark}
    new = session_entry(NUDGES, sid8, step)
    if new is None:
        return None
    eventlog.emit("stop-guard", "nudge", session=sid8, held=held, free=free[:5])
    return {"decision": "block", "reason": (
        f"devloop stop guard ({new['n']} of {cap} without progress): " +
        (f"you hold {', '.join(held)}; " if held else "") + (f"free agent tasks: {', '.join(free[:5])}. " if free else "") +
        f"Carry on: finish the held task or claim the next free one (`taskgraph.py {path.as_posix()} plan`). "
        "Waiting on jobs: start `eventlog.py wait <jobs>` in the background and end the turn; you are woken when "
        "they finish. Stop only when the owner says so, for an owner question, every free task waiting on a "
        "review or another agent, a budget or round limit, or the same task failing twice: then end your message "
        "with a line `Stopping: <reason>`.")}


def stuck(event):
    """After the same tool call fails STUCK_AT times in one session, tells the agent to change approach."""
    import hashlib
    if event.get("is_interrupt"):
        return None
    sid8, tool = str(event.get("session_id", ""))[:8], event.get("tool_name", "?")
    call = {k: v for k, v in (event.get("tool_input") or {}).items() if k != "description"}    # prose, not the call
    key = hashlib.sha1(json.dumps([tool, call], sort_keys=True, default=str).encode()).hexdigest()[:12]
    n = session_entry(STUCK, sid8, lambda mine: {**mine, key: mine.get(key, 0) + 1})[key]
    if n % STUCK_AT:
        return None
    err = str(event.get("error", ""))[:300]
    if n == STUCK_AT:
        import learn
        learn.incident("stuck", f"{tool} failed {n} times unchanged: {err}", session=sid8, key=f"stuck|{sid8}|{key}")
    return {"hookSpecificOutput": {"hookEventName": "PostToolUseFailure", "additionalContext": (
        f"stuck-check: this exact {tool} call has now failed {n} times in this session (last error: {err}). Do not "
        "run it again unchanged. Read the error, then change the command or approach, work another task, or, if the "
        "task itself is failing for the second time, mark it blocked and stop with `Stopping: <reason>`. "
        "An incident is open in the learning log for devloop step 5.")}}


def session_entry(path, sid8, step):
    """Under a lock, sets this session's entry in a per-session JSON file to step(old entry); None leaves it."""
    import taskgraph
    path.parent.mkdir(parents=True, exist_ok=True)
    with taskgraph.locked(path):
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        new = step(data.get(sid8) if isinstance(data.get(sid8), dict) else {})    # older versions stored a bare int
        if new is not None:
            taskgraph.write_atomic(path, json.dumps({k: data[k] for k in list(data)[-200:] if k != sid8} | {sid8: new}))
    return new


def last_texts(transcript, n=3, size=600):
    """The last `n` assistant text blocks of a transcript (JSON lines), oldest first, each cut to `size` chars."""
    import eventlog
    if not transcript:
        return []
    out = []
    for e in reversed(eventlog.tail(0, transcript, 2_000_000)):
        content = e.get("message", {}).get("content") if e.get("type") == "assistant" else None
        for c in reversed(content if isinstance(content, list) else []):
            if isinstance(c, dict) and c.get("type") == "text" and c.get("text", "").strip():
                out.append(c["text"].strip()[:size])
        if len(out) >= n:
            break
    return out[:n][::-1]


def pre_compact(event, path=None):
    """Writes this session's handoff-auto-<sid8>.md and returns text Claude Code adds to the summary prompt."""
    path, sid8, left = graph_session(event, path)
    if left is None:
        return None
    import taskgraph
    held, free, _ = left
    handoff, snap = path.parent / "handoff.md", taskgraph.snapshot_path(path, sid8)
    snap.write_text("\n".join([
        f"# Snapshot before compaction ({datetime.now().isoformat(timespec='minutes')}, {event.get('trigger', '?')}, "
        f"session {sid8})", "", "Written by hooks.py, not the agent; handoff.md is the brief.", "",
        f"- held by this session: {', '.join(held) or 'none'}", f"- free agent tasks: {', '.join(free) or 'none'}",
        f"- handoff.md: {age(handoff)}", "", "## Last assistant messages", "",
        *[f"> {t}".replace("\n", "\n> ") + "\n" for t in last_texts(event.get("transcript_path"))]]), encoding="utf-8")
    return (f"Keep in the summary: the tasks this session holds ({', '.join(held) or 'none'}), the next action for "
            f"each, running jobs with their logs, open owner questions and decisions made. Tell the resumed agent to "
            f"read {handoff} ({age(handoff)}) and {snap} first, rewrite handoff.md if stale, and keep working the "
            f"task graph with devloop.")


def rules(event, part="."):
    """SessionStart context for a plugin install: the always-on rules (ALWAYS.md of the stack, or of the module at
    `part`) that install.py would write into the instruction file."""
    root = Path(CFG["skills_dir"])
    f = root / part / "ALWAYS.md"
    text = stackconfig.fill(f.read_text(encoding="utf-8"), CFG) if f.exists() else ""
    if part != ".":
        name = Path(part).name
        if name not in CFG["modules"]:
            text += f"\n\nThe {name} plugin is on, but its status and tools stay off until `modules` in ~/.devstack.json lists it."
    elif not (root / "LOCAL.md").exists():
        text += ("\n\nNo LOCAL.md beside core/: take this machine's values from LOCAL.example.md's defaults and "
                 "~/.devstack.json (a plugin update replaces this folder, so a LOCAL.md kept here would be lost).")
    return context(text)


def context(text):
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text.strip()}} if text else None


HOOKS = {"rules": rules, "session": session, "bash-guard": bash_guard, "memory-check": memory_check, "comment-check": comment_check,
         "stop": stop, "pre-compact": pre_compact, "stuck": stuck}


def main(name, *args):
    try:
        raw = sys.stdin.read()
        out = HOOKS[name](json.loads(raw) if raw.strip() else {}, *args)
    except Exception as exc:  # noqa: BLE001  a broken hook must never block work
        print(f"hooks.py {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return
    if out:
        print(out if isinstance(out, str) else json.dumps(out))  # PreCompact takes plain text


if __name__ == "__main__":
    main(*sys.argv[1:])
