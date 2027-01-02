"""`plan.md`, a readable page written from tasks.json, so the plan is kept in one file and only read in the other."""
from pathlib import Path

import ambitions
import questions
from stalelock import write_atomic

NAMES = ("plan.md", "tasks-plan.md")    # the second where the project has a plan.md of its own
MARK = "<!-- Written from tasks.json after every change; an edit here is lost. Notes: `note <task or ambition> \"<text>\"`. -->"


def note(doc, name, text):
    """Keep `text` as the prose of a task or an ambition; empty text removes it."""
    of = doc["tasks"].get(name) or doc["ambitions"].get(ambitions.known(doc, name))
    if of is None:
        raise SystemExit(f"no task or ambition {name}")
    if text.strip():
        of["note"] = text.strip()
    else:
        of.pop("note", None)


def line(tid, tasks):
    t = tasks[tid]
    left = [d for d in t.get("deps", []) if tasks.get(d, {}).get("status") != "done"]
    state = ("in progress" if t.get("claim") or t.get("status") == "running" else "put off" if t.get("later") else "waits on you" if questions.for_owner(t)
             else f"after {', '.join(left)}" if left else "ready")
    prose = "".join(f"\n  {ln}".rstrip(" ") for ln in t.get("note", "").splitlines())
    return f"- **{tid}** ({state}): {t.get('what', '')}{prose}"


def render(doc):
    """The page: what waits on the owner, each open ambition with its open tasks, then the tasks that serve none."""
    tasks, ambs = doc["tasks"], doc.get("ambitions", {})
    live = [t for t, v in tasks.items() if v.get("status", "todo") in ("todo", "running")]
    out, shown = ["# Plan", MARK], set()
    if yours := [t for t in live if questions.for_owner(tasks[t]) and not tasks[t].get("later")]:
        out.append("## Waiting on you")
        for t in yours:
            ask = tasks[t].get("ask", {})
            out.append(f"- **{t}**: {tasks[t].get('decision') or tasks[t].get('what', '')}"
                       + (f" Recommended: {ask['pick']}, because {ask['why']}" if ask.get("pick") else ""))
    view = ambitions.view(doc)
    for aid, a in view.items():
        if a["state"] in ("met", "retired"):
            continue
        out += [f"## {aid}: {a['what']}", f"{a['done']} of {a['total']} tasks done, confidence {a['confidence']}."]
        out += [ambs[aid]["note"]] if ambs[aid].get("note") else []
        out += [line(t, tasks) for t in a["goals"] if t in live and t not in shown]
        shown |= set(a["goals"])
    if rest := [t for t in live if t not in shown]:
        out += ["## Other tasks", *(line(t, tasks) for t in rest)]
    if closed := [f"- {aid}: {a['what']} ({a['state']})" for aid, a in view.items() if a["state"] in ("met", "retired")]:
        out += ["## Closed", *closed]
    text = ""
    for part in out:    # a blank line between blocks, none inside a list
        text += ("" if not text else "\n" if part.startswith("- ") and text.rsplit("\n\n", 1)[-1].startswith("- ") else "\n\n") + part
    return text + "\n"


def refresh(path, doc, start=False):
    """Rewrite the page beside tasks.json where the project has one, or begin one; a page of somebody's own is never touched."""
    pages = [Path(path).with_name(n) for n in NAMES]
    page = next((p for p in pages if p.exists() and MARK in p.read_text(encoding="utf-8", errors="replace")), None)
    if start and not page:
        page = next((p for p in pages if not p.exists()), None)
        if not page:
            raise SystemExit(f"neither of {' and '.join(NAMES)} here is one of these pages: move one first")
    if page:
        write_atomic(page, render(doc))
    return page
