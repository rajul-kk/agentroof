"""What a task asks the owner, sorted by what they have to do: plain functions on a loaded tasks.json (docs/tasks.md)."""
import re
from datetime import date, datetime

KINDS = {    # kind: (what the owner does, whether the agent must recommend an answer)
    "choose": ("Pick one", True),
    "approve": ("Approve", True),
    "check": ("Look at a result", True),
    "do": ("Do it yourself", False),
}
OLD = {"allow": "approve", "spend": "approve", "publish": "approve", "tell": "do"}    # the names 0.3.0 wrote
HEAD = "# Decisions\n\n| id | date | who | decision | why | evidence | supersedes |\n|---|---|---|---|---|---|---|\n"


def for_owner(task):
    """True for a task the owner does: any owner but "agent" ("owner", "student"); no owner means an agent's."""
    return task.get("owner", "agent") != "agent"


def kind(task):
    """What a task waiting on the owner asks of them; "" when it doesn't say."""
    said = "approve" if task.get("step") == "ok" else task.get("ask", {}).get("kind", "")
    return OLD.get(said, said)


def _open(doc, tid):
    t = doc["tasks"].get(tid)
    if not t or t.get("status", "todo") != "todo":
        raise SystemExit(f"{tid} is {t['status']}" if t else f"no task {tid}")
    return t


def ask(doc, tid, what, decision, options="", pick=""):
    """Put a task in front of the owner with the one thing it needs from them."""
    what = OLD.get(what, what)
    if what not in KINDS:
        raise SystemExit("say what you need: `ask <id> <kind> <question>`, where kind is\n" + "\n".join(f"  {k}: {v[0].lower()}" for k, v in KINDS.items()))
    if not 4 <= len(decision.split()) <= 30:
        raise SystemExit("ask in one plain sentence of 4 to 30 words")
    choices = [o.strip() for o in options.split("|") if o.strip()]
    if (what == "choose") != (2 <= len(choices) <= 4):
        raise SystemExit('give 2 to 4 answers to pick from: --options "A | B"' if what == "choose" else "only `choose` takes --options")
    if re.search(r"\b(pay|cost|spend|buy)\b", decision, re.IGNORECASE) and not re.search(r"\d", decision):
        raise SystemExit("say the cost in the question, as a number: money, hours or GB")
    answer, _, why = (s.strip() for s in pick.partition(":"))
    allowed = choices or ["yes", "no"]
    if (KINDS[what][1] or pick) and (answer.lower() not in map(str.lower, allowed) or len(why.split()) < 3):
        raise SystemExit(f'say what you recommend and why: --pick "{allowed[0]}: <the reason>", starting with one of {", ".join(allowed)}')
    t = _open(doc, tid)
    t.pop("later", None)
    t["decision"] = decision
    t["ask"] = {"kind": what, "options": choices, "pick": answer, "why": why}
    if not for_owner(t):
        t.update(owner="owner", lent=True)


def decide(doc, tid, words):
    """Record the owner's answer: the task goes back to agents to act on it, or is done when it was the owner's own to do."""
    t = _open(doc, tid)
    if not for_owner(t) or t.get("step"):
        raise SystemExit(f"{tid} " + ("is a goal's plan: use `approve`" if t.get("step") else "asks the owner nothing"))
    if not words.strip():
        raise SystemExit("give the owner's words")
    own = kind(t) in ("", "do") and not t.get("lent") and (kind(t) or not t.get("decision"))
    asked = t.pop("decision", None) or t.get("what", "")
    t.setdefault("answers", []).append({"asked": asked, "said": words, "on": date.today().isoformat()})
    for k in ("later", "ask", "lent"):
        t.pop(k, None)
    if own:
        t["status"] = "done"
    else:
        t.pop("owner")
    return asked


def later(doc, tid, words):
    """Record that the owner put a task off, in their words; a date at the end brings it back on that day."""
    m = re.fullmatch(r"(.*?)\s*(\d{4}-\d\d-\d\d)?", words.strip(), re.S)
    if not m[1]:
        raise SystemExit("give the owner's words, then the date if they named one")
    until = m[2] and datetime.strptime(m[2], "%Y-%m-%d").date().isoformat()
    _open(doc, tid)["later"] = {"why": m[1], "until": until}


def row(old, question, answer, why, where):
    """(the text of decisions.md with the owner's answer as its newest row, that row's id)."""
    n = max((int(m) for m in re.findall(r"^\|\s*D(\d+)\s*\|", old, re.MULTILINE)), default=0) + 1
    q, a = (" ".join(s.split()).replace("|", "\\|") for s in (question, answer))
    new = f'| D{n} | {date.today().isoformat()} | owner: "{a}" | {q}: {a} | {why} | {where} | - |\n'
    rows = old.splitlines(keepends=True)
    last = max((i for i, ln in enumerate(rows) if ln.startswith("|")), default=None)
    if last is None:
        rows.append(("\n" if old.endswith("\n") else "\n\n" if old else "") + HEAD)
        last = len(rows) - 1
    rows[last] += "" if rows[last].endswith("\n") else "\n"
    return "".join(rows[:last + 1] + [new] + rows[last + 1:]), f"D{n}"
