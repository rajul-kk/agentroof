"""Each project's own lints: what went wrong here before, asked again when a task touches the same thing (behaviour: README.md).

CLI: python lessons.py [list [category]]                     this project's list: its own, the common ones and what it imports
                     | for <files...>                        the ones that fit these files best
                     | add <category> "<rule>" "<why>. Wrong: `<code>`. Right: `<code>`."
                     | import <project> | unimport <project> | projects
                     | promote <id>                          a second project hit it: move it to the common list
"""
import re
import sys
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

import memlint
import stackconfig
from stalelock import FileLock, write_atomic

CATEGORIES = {"architecture": "how the parts and their data fit together", "bugs": "logic, parsing, state and names",
              "memory": "RAM and disk", "speed": "time, repeated work and what a run costs",
              "machine": "shells, files, jobs and other systems", "research": "experiments, evidence and simulation",
              "upkeep": "tests, docs, comments and moving code"}
COMMON, ASKED, COMPLEX = "common", 3, 4    # lints asked per task; code files changed that make a task complex
CODE = {".py", ".js", ".jsx", ".ts", ".tsx", ".sh", ".ps1", ".rs", ".go", ".c", ".cc", ".cpp", ".h", ".hpp", ".java", ".rb", ".cs", ".swift",
        ".kt", ".tcl", ".v", ".sv", ".sql"}
CONCRETE = re.compile(r"`[^`\n]*[\w)\]][(/._=:\[ -][^`\n]*`")    # code, not a single quoted word
WRONG, RIGHT = (re.compile(rf"\b(?:{w})\b:?\s*`([^`\n]+)`", re.IGNORECASE) for w in ("wrong|bad", "right|good"))
HEAD = re.compile(r"^(Folder|Imports|Also):[ \t]*(.*)$", re.MULTILINE)


def lists(shared=None):
    """{project: {path, folder, imports, also}} for every lint list there is; `also` are other names it goes by in the learning log."""
    out = {}
    for f in sorted((Path(shared or memlint.SHARED) / "lints").glob("*.md")):
        head = dict(HEAD.findall(f.read_text(encoding="utf-8").split("\n## ")[0]))
        out[f.stem] = {"path": f, "folder": head.get("Folder", "").strip(),
                       **{k.lower(): [n for n in re.split(r"[,\s]+", head.get(k, "")) if n] for k in ("Imports", "Also")}}
    return out


def name_of(folder, shared=None):
    """The list of the project `folder` is in; a renamed folder needs only its `Folder:` line changed."""
    home = stackconfig.project_folder(folder)
    known = next((n for n, v in lists(shared).items() if v["folder"] and stackconfig.same(v["folder"], home)), None)
    return known or re.sub(r"[^a-z0-9]+", "-", home.name.lower()).strip("-") or "project"


def read(path):
    """[{id, title, body, how, pattern, category, project}] of one list."""
    text, out = path.read_text(encoding="utf-8"), []
    heads = [(m.start(), m.group(1).strip().lower()) for m in re.finditer(r"^## (.+)$", text, re.MULTILINE)]
    at = [m.start() for m in memlint.ENTRY.finditer(text)]
    for pos, (i, title, how, _, body) in zip(at, memlint.lint_entries(files=[path])):
        out.append({"id": i, "title": title, "body": body, "how": how, "pattern": memlint.pattern(body), "project": path.stem,
                    "category": next((h for p, h in reversed(heads) if p < pos), "")})
    return out


def entries(folder, shared=None):
    """A project's lints: its own first, then the common ones, then those of the projects it imports."""
    known, name = lists(shared), name_of(folder, shared)
    order = dict.fromkeys([name, COMMON, *known.get(name, {}).get("imports", [])])
    return [e for n in order if n in known for e in read(known[n]["path"])]


def rank(folder, files, text="", top=ASKED, shared=None):
    """The lints that share the rarest words with the files and the task; one missed here lately counts a little more."""
    mine = entries(folder, shared)
    scored = memlint.lints_for(files, len(mine), entries=[(e["id"], e["title"], e["how"], "", e["body"]) for e in mine], text=text)
    late = missed_here(name_of(folder, shared), Path(folder))
    by_id = {e["id"]: e for e in mine}
    order = sorted(scored, key=lambda r: -(r[0] + (1 if r[1] in late else 0)))
    return [by_id[i] for score, i, *_ in order if score > 0][:top]


def missed_here(name, folder, days=60):
    """Lints that reviews found broken again in this project."""
    import learn
    refs, since = project_refs(name, folder), (learn.now() - timedelta(days=days)).isoformat()
    return {r["lint"] for r in learn.repeats(learn.records()) if r["ref"] in refs and r["t"] >= since}


def view(folder):
    """What the dashboard shows of a project's lints, and how many of its review findings were a known mistake, now and before."""
    import learn
    name, here, now = name_of(folder), Path(folder), learn.now()
    missed = missed_here(name, here)
    refs, recs = project_refs(name, here), learn.records()
    found = {r["id"]: r["t"] for r in recs if r["kind"] == "incident" and r["id"] in refs and r.get("source") == "review"}
    old = {r["ref"] for r in learn.repeats(recs)}
    cuts = [(now - timedelta(days=d)).isoformat() for d in (0, 14, 28)]
    return {"lints": [{**{k: e[k] for k in ("id", "title", "body", "category", "project", "how")}, "again": e["id"] in missed} for e in entries(folder)],
            "imports": lists().get(name, {}).get("imports", []),
            "again": [{"found": len(ids), "known": len(old & ids)} for hi, lo in zip(cuts, cuts[1:])
                      for ids in [{i for i, t in found.items() if lo < t <= hi}]]}


def project_refs(name, folder):
    """The incidents recorded for a project: under a name it goes by, or the path of any folder that reads its list."""
    import learn
    here = {name, folder.name.lower(), *lists().get(name, {}).get("also", [])}
    of = {}
    for r in learn.records():
        if r.get("kind") == "incident" and r.get("repo"):
            of.setdefault(str(r["repo"]), set()).add(r["id"])
    return {i for repo, ids in of.items() if (name_of(repo) if Path(repo).is_absolute() else repo.lower()) in here for i in ids}


def head_text(name, folder):
    return f"# Lints: {name}\n\nFolder: {Path(folder).as_posix()}\nImports:\n"


def insert(text, category, entry):
    """`text` with `entry` at the end of its category's section, which is added when missing."""
    m = re.search(rf"^## {category}\n.*?(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    if not m:
        return f"{text.rstrip()}\n\n## {category}\n\n{entry.strip()}\n"
    return text[:m.end()].rstrip() + f"\n{entry.strip()}\n" + ("\n" + text[m.end():] if text[m.end():] else "")


def lock(shared=None):
    root = Path(shared or memlint.SHARED) / "lints"
    root.mkdir(parents=True, exist_ok=True)
    return FileLock(root / "lists", 10.0)


def pair(body):
    """(wrong code, right code) a lint shows, each "" when it shows none."""
    return tuple(m.group(1) if (m := rx.search(body)) else "" for rx in (WRONG, RIGHT))


def add(folder, category, title, body, shared=None):
    """Write a new lint into this project's list under the next free id; refuses one that is there already."""
    if category not in CATEGORIES:
        raise SystemExit(f"category must be one of {', '.join(CATEGORIES)}")
    if (n := len(f"{title} {body}".split())) > memlint.MAX_WORDS or len(body.split()) < 5:
        raise SystemExit(f"{n} words: give the rule, why, and an example, in at most {memlint.MAX_WORDS}")
    if bad := memlint.pattern_problem(body):
        raise SystemExit(bad)
    if not all(pair(body)):
        raise SystemExit("too general to act on: show the code that went wrong and what to write instead, as Wrong: `open(path)`. Right: `open(path, encoding=\"utf-8\")`.")
    words = memlint.title_words(title)
    for e in entries(folder, shared):
        both = memlint.title_words(e["title"])
        if words and both and len(words & both) / len(words | both) >= 0.5:
            raise SystemExit(f"{e['id']} in {e['project']} says nearly the same: widen it instead ({e['title']})")
    with lock(shared):
        name = name_of(folder, shared)
        path = Path(shared or memlint.SHARED) / "lints" / f"{name}.md"
        text = path.read_text(encoding="utf-8") if path.exists() else head_text(name, stackconfig.project_folder(folder))
        i = memlint.next_id("L", Path(shared or memlint.SHARED))
        write_atomic(path, insert(text, category, f"- **{i} {title.rstrip('.')}.** {body.strip()}").encode())
    return i


def set_import(folder, other, on=True, shared=None):
    """Read another project's list too, live and never copied; or stop."""
    with lock(shared):
        known, name = lists(shared), name_of(folder, shared)
        if on and (other not in known or other in (name, COMMON)):
            raise SystemExit(f"no other project {other}; there are: {', '.join(n for n in known if n not in (name, COMMON)) or 'none'}")
        path = Path(shared or memlint.SHARED) / "lints" / f"{name}.md"
        text = path.read_text(encoding="utf-8") if path.exists() else head_text(name, stackconfig.project_folder(folder))
        now = [n for n in known.get(name, {}).get("imports", []) if n != other] + ([other] if on else [])
        write_atomic(path, re.sub(r"^Imports:.*$", f"Imports: {', '.join(now)}".rstrip(), text, count=1, flags=re.MULTILINE).encode())
    return now


def promote(lint, shared=None):
    """Move a lint to the common list, in the same category."""
    with lock(shared):
        known = lists(shared)
        at = next(((n, e) for n, v in known.items() if n != COMMON for e in read(v["path"]) if e["id"] == lint), None)
        if not at:
            raise SystemExit(f"no project has its own lint {lint}")
        src, dest = known[at[0]]["path"], Path(shared or memlint.SHARED) / "lints" / f"{COMMON}.md"
        text = src.read_text(encoding="utf-8")
        m = next(m for m in memlint.ENTRY.finditer(text) if m.group(1) == lint)
        old = dest.read_text(encoding="utf-8") if dest.exists() else "# Lints: common\n"
        write_atomic(dest, insert(old, at[1]["category"], m.group(0)).encode())    # first: a crash between the two leaves a copy, not a loss
        write_atomic(src, (text[:m.start()] + text[m.end():]).encode())
    return f"{lint} moved from {at[0]} to {COMMON}"


# ---- a task and the lints it is asked about ----
def git(where, *args, env=None, given=None, must=False):
    import os
    import subprocess
    r = subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
                       input=given, env=os.environ | (env or {}))
    if r.returncode and must:
        raise SystemExit(f"can't tell what changed in {where}: {r.stderr.strip()[-400:]}")
    return r.stdout if r.returncode == 0 else ""


def ask(doc, tid, project, where):
    """Note on a claimed task which lints it must answer and the commit it starts from; returns them."""
    task = doc["tasks"][tid]
    if task.get("step") or "asked" in task or not stackconfig.setting("lessons", project):
        return [e for e in entries(project) if e["id"] in task.get("asked", {})]
    files = [Path(project, u[5:]) for u in task.get("uses", []) if u.startswith("file:")]
    found = [e for e in rank(project, files, f"{tid.replace('-', ' ')} {task.get('what', '')}", 3 * ASKED) if CONCRETE.search(e["body"])][:ASKED]
    task["asked"], task["start"] = {e["id"]: None for e in found}, git(where, "rev-parse", "HEAD").strip()
    with suppress(SystemExit):    # without it changes count from the last commit, which asks about more
        task["seen"] = snapshot(where)
    return found


def alike(tasks, tid, top=2):
    """Finished tasks whose name and description share the most words with this one: what they took and what their check caught."""
    def words(t):
        return {w for w in re.findall(r"[a-z]{4,}", f"{t} {tasks[t].get('what', '')}".lower())} - memlint.STOP
    mine = words(tid)
    scored = sorted(((len(mine & (w := words(t))) / (len(mine | w) or 1), t) for t, v in tasks.items()
                     if t != tid and v.get("status") == "done" and not v.get("step")), reverse=True)
    out = []
    for score, t in scored[:top]:
        v = tasks[t]
        facts = [f"{v['minutes']} min"] if v.get("minutes") else []
        facts += [f"its check failed {n} time(s) first"] if (n := v.get("tries", 0) - 1) > 0 else []
        if score >= 0.2:
            out.append(f"{t} ({', '.join(facts) or 'done'}): {v.get('what', '')}")
    return out


def brief(doc, tid, found):
    """What an agent reads when it claims a task."""
    out = ["Mistakes made before that this task may repeat; if it grows to "
           f"{COMPLEX} code files, `done` asks where each is handled (`taskgraph.py <tasks.json> answer {tid} <id> <file:line>`):"] if found else []
    for e in found:
        wrong, right = pair(e["body"])
        out.append(f"  {e['id']} {e['title']}." + (f"\n     wrong: `{wrong}`\n     right: `{right}`" if wrong and right else f" {e['body'][:260]}"))
    past = alike(doc["tasks"], tid)
    return "\n".join(out + (["Similar finished tasks:", *(f"  {p}" for p in past)] if past else []))


def snapshot(where):
    """A git tree of the folder as it is now, untracked code included, made without touching its index; "" outside git."""
    import shutil
    import tempfile
    top = git(where, "rev-parse", "--show-toplevel").strip()
    if not top:
        return ""
    index = Path(top, git(top, "rev-parse", "--git-path", "index").strip())
    with tempfile.TemporaryDirectory() as d:
        env = {"GIT_INDEX_FILE": str(Path(d, "index"))}
        if index.is_file():
            shutil.copy2(index, env["GIT_INDEX_FILE"])
        new = [f for f in git(top, "ls-files", "--others", "--exclude-standard", "-z", env=env, must=True).split("\0")
               if f and (p := Path(top, f)).suffix in CODE and p.is_file() and p.stat().st_size < 2 ** 20]
        loose = ("-c", "core.safecrlf=false")
        git(top, *loose, "add", "-u", env=env, must=True)
        git(top, *loose, "update-index", "--add", "--remove", "-z", "--stdin", env=env, given="".join(f + "\0" for f in new), must=True)
        return git(top, "write-tree", env=env, must=True).strip()


def changed(where, task):
    """{file: its added lines} since the task was claimed in the repo `where` is in; {} when that can't be told."""
    top = git(where, "rev-parse", "--show-toplevel").strip()
    since = next((s for s in (task.get("seen"), task.get("start")) if s and top and git(top, "cat-file", "-t", s)), None)    # git may prune `seen`
    if not since:
        return {}
    both = (since, snapshot(top))
    names = git(top, "diff", "--name-only", "-z", "--diff-filter=AM", *both, must=True).split("\0")
    out, name = {Path(top, f): [] for f in names if f}, None    # from here, as the lines below leave out what git calls binary
    for ln in git(top, "-c", "core.quotePath=off", "diff", "-U0", "--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/",
                  *both, must=True).splitlines():
        if ln.startswith("+++ "):
            name = Path(top, ln[6:].rstrip("\t")) if ln.startswith("+++ b/") else None    # git ends a name with a space in it with a tab
            if name:
                out.setdefault(name, [])
        elif name and ln.startswith("+"):
            out[name].append(ln[1:])
    return out


def theirs(doc, tid, other, files, where):
    """Leave files another running task in this folder changed to that task, which is then asked about them however few it has."""
    import autolint
    import learn
    task, them = (doc["tasks"].get(t, {}) for t in (tid, other))
    here, there = ((t.get("claim") or {}).get("where") for t in (task, them))
    if tid == other or not here or not there or not stackconfig.same(here, there)             or datetime.fromisoformat(them["claim"]["until"]) <= learn.now():
        raise SystemExit(f"{other} is not another task running in the folder of {tid}; answer for the file here")
    if not them.get("asked"):
        raise SystemExit(f"{other} is asked about no lint, so nobody would answer for these files; answer for them here")
    paths, seen = [Path(where, f).resolve() for f in files], {f.resolve() for f in changed(where, them)}
    for p in paths:
        if p.as_posix() in them.get("theirs", {}):
            raise SystemExit(f"{other} left {p.name} to {them['theirs'][p.as_posix()][0]}; answer for it here")
        if p not in seen or not p.is_file():
            raise SystemExit(f"{other} would not be asked about {p.name}: name files changed since it was claimed")
    task.setdefault("theirs", {}).update({p.as_posix(): [other, autolint.sha256(p)] for p in paths})
    them["took"] = True


def left_to_others(task, tasks):
    """The files this task left to one that still answers for them, or has: it was not dropped or released, and the file is as it was then."""
    import autolint
    return {Path(f) for f, (other, sha) in task.get("theirs", {}).items()
            if tasks.get(other, {}).get("status") in ("running", "done") and Path(f).is_file() and autolint.sha256(Path(f)) == sha}


def is_test(path):
    return bool(re.search(r"(^|[_.-])(test|tests|spec|conftest)([_.-]|$)", path.stem.lower())) or "tests" in path.parts


def not_ready(project, tid, task, where, tasks):
    """Why a task can't be done yet: an unanswered lint on a complex change, or a line that breaks a lint marked `Blocks done`."""
    left = left_to_others(task, tasks)
    files = {f: lines for f, lines in changed(where, task).items() if f.resolve() not in left}
    out = [f"{f.as_posix()}: {i} {msg}" for f, lines in files.items() for i, msg in blocking(project, f, lines)]
    if out:
        out.append(f'fix them, or if one is wrong here run `python {Path(__file__).with_name("learn.py").as_posix()} false <Lnn> "<why>"`')
    code = [f for f in files if f.suffix in CODE and not is_test(f)]
    complex_ = len(code) >= COMPLEX or task.get("took")
    left = [i for i, said in task.get("asked", {}).items() if not said]
    if complex_ and left:
        titles = {e["id"]: e["title"] for e in entries(project)}
        out += [f"this task changed {len(code)} code files{' and took some over' if task.get('took') else ''}, so say where each of these is handled:",
                *(f'  taskgraph.py <tasks.json> answer {tid} {i} "<file:line, or n/a: why>"   {titles.get(i, "")}'
                  + (f" (sent back: {task['sent_back'][i]})" if i in task.get("sent_back", {}) else "") for i in left),
                f"another running task here changed some of these files? `taskgraph.py <tasks.json> theirs {tid} <that task> <files>` leaves them to it"]
    elif complex_ and stackconfig.setting("second_look", project) and (
            new := {i: said for i, said in task.get("asked", {}).items() if task.get("looked", {}).get(i) != said}):
        by_id = {e["id"]: e for e in entries(project)}
        out += ["another agent, one that wrote none of this, must check these answers against the code:",
                *(f"  {i} {by_id[i]['title'] if i in by_id else ''}\n     answer: {said}" for i, said in new.items()),
                f"  it opens each line and says whether the lint holds there and in the rest of the change, in {where}. Then it runs:",
                f"  taskgraph.py <tasks.json> checked {tid} <its name> " + " ".join(f"{i}=ok" for i in new) + '   (or <lint>="wrong: <why>")']
    return out


def blocking(project, path, lines):
    """Added lines that break a lint its list marks `Blocks done`, unless it was called a false alarm in the last day."""
    import autolint
    import learn
    own = {name_of(project), COMMON}
    hard = {e["id"] for e in entries(project) if e["project"] in own and "Blocks done" in e["body"]}
    since = (learn.now() - timedelta(days=1)).isoformat()
    hard -= {r["lint"] for r in learn.records() if r.get("kind") == "false" and r["t"] >= since}
    return [(i, msg) for i, msg in autolint.check_edit(path, "\n".join(lines), project) if i in hard] if hard else []


def names(code):
    return set(re.findall(r"[A-Za-z_]\w{2,}", code))


def answer(doc, tid, lint, said, where):
    """Record where a change handles a lint: a line this task wrote, or why the lint does not apply to it."""
    task = doc["tasks"].get(tid, {})
    asked = task.get("asked", {})
    if lint not in asked:
        raise SystemExit(f"{tid} was not asked about {lint}; it was asked: {', '.join(asked) or 'nothing'}")
    lines = {f.resolve(): [ln.strip() for ln in ls] for f, ls in changed(where, task).items()}
    if not lines:
        raise SystemExit("this task has changed no file yet; answer once the code is written")
    body = next((e["body"] for v in lists().values() for e in read(v["path"]) if e["id"] == lint), "")
    wrong, right = pair(body)
    if m := re.match(r"n/a:\s*(.+)", said, re.IGNORECASE | re.DOTALL):
        calls = [c for c in re.findall(r"\w+(?=\()", wrong) if len(c) > 2]
        hit = next((f"{f.name}: `{ln[:100]}`" for f, ls in lines.items() for ln in ls for c in calls if re.search(rf"\b{c}\(", ln)), None)
        if hit:
            raise SystemExit(f"it does apply: this lint is about `{wrong}`, and this task wrote {hit}. Give that line and say why it is right")
        if len(m.group(1).split()) < 5 or not any(f.name in said for f in lines):
            raise SystemExit("say in a sentence why it does not apply, naming a file you changed: `n/a: export.py opens no file as text`")
        asked[lint] = said
        return
    m = re.match(r"(.+?):(\d+)\b[\s,:-]*(.*)", said, re.DOTALL)
    f = Path(where, m.group(1)).resolve() if m else None
    text = f.read_text(encoding="utf-8", errors="replace").splitlines() if f and f.is_file() else []
    if not m or not 1 <= int(m.group(2)) <= len(text):
        raise SystemExit("give a line that exists, such as src/app.py:42 (then any words), or `n/a: <why>`")
    line = text[int(m.group(2)) - 1].strip()
    if line not in lines.get(f, []) or not re.match(r"[^#/*]*\w", line):
        raise SystemExit(f"{m.group(1)}:{m.group(2)} is not code this task wrote (`{line[:100]}`): give the line that handles it")
    if not names(line) & names(right or " ".join(re.findall(r"`([^`\n]+)`", body))) and len(m.group(3).split()) < 5:
        raise SystemExit(f"`{line[:100]}` shares nothing with " + (f"the right way, `{right}`" if right else "the code in this lint") +
                         ": give the line that does it, or add a sentence that says how this one does")
    asked[lint] = f"{m.group(1)}:{m.group(2)} `{line[:120]}` {m.group(3)}".strip()


def look(doc, tid, agent, marks):
    """Another agent's word on each answer: `<lint>=ok`, or `<lint>=wrong: <why>`, which asks the question again."""
    task = doc["tasks"].get(tid, {})
    asked = task.get("asked", {})
    if agent == (task.get("claim") or {}).get("agent"):
        raise SystemExit(f"{agent} holds {tid}: an agent that wrote none of it checks the answers")
    for mark in marks:
        i, _, word = mark.partition("=")
        if not asked.get(i):
            raise SystemExit(f"{tid} has no answer for {i or mark}")
        if word == "ok":
            task.setdefault("looked", {})[i] = asked[i]
            task.get("sent_back", {}).pop(i, None)
        elif (m := re.match(r"wrong:\s*(.+)", word, re.DOTALL)) and len(m.group(1).split()) >= 3:
            task.setdefault("sent_back", {})[i] = f"{m.group(1)} [{agent}]"
            asked[i] = None
        else:
            raise SystemExit(f"{mark}: say {i}=ok or {i}=\"wrong: <why>\"")


def main(argv):
    cmd, args, here = argv[0] if argv else "list", argv[1:], Path.cwd()
    if cmd == "list":
        found = [e for e in entries(here) if not args or e["category"] == args[0]]
        for c in dict.fromkeys(e["category"] for e in found):
            print(f"{c}: {CATEGORIES.get(c, '')}")
            print("\n".join(f"  {e['id']} [{e['project']}, {'asked' if e['how'] == 'manual' else 'automatic'}] {e['title']}"
                            for e in found if e["category"] == c))
        print(f"{len(found)} lints; {sum(e['how'] != 'manual' for e in found)} checked automatically")
    elif cmd == "for" and args:
        print("\n".join(f"{e['id']} [{e['category']}, {e['project']}] {e['title']}. {e['body']}" for e in rank(here, args, top=8)))
    elif cmd == "add" and len(args) == 3:
        print(add(here, *args))
    elif cmd in ("import", "unimport") and len(args) == 1:
        print("imports:", ", ".join(set_import(here, args[0], cmd == "import")) or "none")
    elif cmd == "projects":
        for n, v in lists().items():
            print(f"{n}: {len(read(v['path']))} lints" + (f", imports {', '.join(v['imports'])}" if v["imports"] else ""))
    elif cmd == "promote" and len(args) == 1:
        print(promote(args[0]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
