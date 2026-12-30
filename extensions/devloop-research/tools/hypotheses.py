"""Hypotheses attacked by an agent that did not propose them, settled by evidence (rules: README.md).

CLI: devloop.py hypothesis [--file hypotheses.json] <verb> ...
  new <id> <agent> --claim C --predicts P --wrong-if W     write the hypothesis down before anyone tests it
  brief <id>                                               the text to send the antagonist
  attack <id> <agent> <kind> <what> --test T               kind: rival, artefact, noise, prior, scope or test
  round <id> <agent> kind=<what was checked> ...           end an attack round; all six kinds
  answer <id> <n> <agent> tested|source|conceded <result> [--evidence FILE|URL]
  rule <id> <n> <agent> closed|open <why>                  never by the proposer
  revise <id> <agent> <why> [--claim C] [--predicts P] [--wrong-if W]
  drop <id> <agent> <why>                                  the hypothesis is refuted
  status [id] | check <id>                                 check exits 1 unless it survived
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import taskgraph
from stalelock import FileLock, write_atomic

KINDS = {
    "rival": "another explanation predicts the same result",
    "artefact": "the effect comes from the measurement, a data leak or a bug",
    "noise": "the effect is within the spread, or too few cases or seeds were run",
    "prior": "published work contradicts it, or already shows it",
    "scope": "it holds only for the cases tried",
    "test": "the planned test would pass even if the claim were false",
}
ROUNDS = 3    # an attack still open this many rounds after it was raised goes to the owner
CARD = ("claim", "predicts", "wrong_if")


def digest(root, ref):
    """sha256 of an evidence file under or outside `root`; None for a URL."""
    if re.match(r"https?://\S+$", ref):
        return None
    p = Path(root, ref)
    if not p.is_file():
        raise SystemExit(f"no evidence file {p}")
    return hashlib.sha256(p.read_bytes()).hexdigest()


def is_open(attack, root):
    """An attack stands until someone else closed it, on evidence that has not changed since unless it was conceded."""
    ans = attack.get("answer")
    if not ans or not attack.get("ruling", {}).get("closed"):
        return True
    if ans["how"] == "conceded":    # the changed claim closed it, not the file
        return False
    return bool(ans.get("sha")) and (not Path(root, ans["evidence"]).is_file() or digest(root, ans["evidence"]) != ans["sha"])


def verdict(h, root):
    """(state, numbers of the open attacks)."""
    version = len(h["versions"])
    left = [n for n, a in enumerate(h["attacks"], 1) if is_open(a, root)]
    if h.get("dropped"):
        return "refuted", left
    if left:
        rounds = max(len(h["rounds"]) - h["attacks"][n - 1]["after"] for n in left)
        return ("contested" if rounds >= ROUNDS else "under attack"), left
    if not any(r["version"] == version for r in h["rounds"]):
        return ("not attacked" if version == 1 else "changed since the last attack round"), left
    return ("survived" if version == 1 else "survived, narrowed"), left


def describe(hid, h, root):
    state, left = verdict(h, root)
    card = h["versions"][-1]
    out = [f"{hid}: {state} (version {len(h['versions'])}, {len(h['rounds'])} rounds)"]
    out += [f"  {k.replace('_', ' ')}: {card[k]}" for k in CARD]
    for n, a in enumerate(h["attacks"], 1):
        out.append(f"  {n}. [{'OPEN' if n in left else 'closed'}] {a['kind']}: {a['what']} | test: {a['test']}")
        if ans := a.get("answer"):
            out.append(f"     {ans['how']}: {ans['what']}" + (f" ({ans['evidence']})" if ans["evidence"] else ""))
        if rule := a.get("ruling"):
            out.append(f"     ruled {'closed' if rule['closed'] else 'open'}: {rule['why']}")
    return "\n".join([*out, *([f"  dropped: {h['dropped']['why']}"] if h.get("dropped") else [])])


def brief(hid, h, root):
    kinds = "\n".join(f"- {k}: {v}" for k, v in KINDS.items())
    return f"""Try to prove this hypothesis wrong. You did not write it, and agreeing with it is not useful.

{describe(hid, h, root)}

Go through all six kinds of attack:
{kinds}

An attack counts only with a test or a source that would settle it, and what that test shows if you are right. Look
for the cheapest test that could end the hypothesis. Search for published work yourself; give links. Check each
answer above against its evidence, not its wording. Finding nothing is a valid result: say what you checked.

Reply with: attacks (kind, what is wrong, the test that settles it), a ruling for each answered attack (closed or
open, why), and one line per kind on what you checked."""


def change(path, hid, agent, edit):
    """Load, let `edit(h)` change the hypothesis, and save, under the file's lock."""
    with FileLock(path):
        doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if hid not in doc:
            raise SystemExit(f"no hypothesis {hid} in {path}")
        if doc[hid].get("dropped"):
            raise SystemExit(f"{hid} was dropped: propose a new one")
        edit(doc[hid])
        write_atomic(path, json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    print(f"{hid} ({agent}): {verdict(doc[hid], path.parent)[0]}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="hypothesis", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file")
    sub = ap.add_subparsers(dest="verb", required=True)

    def verb(name, *args):
        p = sub.add_parser(name)
        for a in args:
            p.add_argument(a)
        return p
    p = verb("new", "id", "agent")
    for k in CARD:
        p.add_argument(f"--{k.replace('_', '-')}", required=True)
    verb("brief", "id")
    p = verb("attack", "id", "agent")
    p.add_argument("kind", choices=KINDS)
    p.add_argument("what")
    p.add_argument("--test", required=True)
    verb("round", "id", "agent").add_argument("checked", nargs="+")
    p = verb("answer", "id")
    p.add_argument("n", type=int)
    p.add_argument("agent")
    p.add_argument("how", choices=("tested", "source", "conceded"))
    p.add_argument("what")
    p.add_argument("--evidence", default="")
    p = verb("rule", "id")
    p.add_argument("n", type=int)
    p.add_argument("agent")
    p.add_argument("ruling", choices=("closed", "open"))
    p.add_argument("why")
    p = verb("revise", "id", "agent", "why")
    for k in CARD:
        p.add_argument(f"--{k.replace('_', '-')}")
    verb("drop", "id", "agent", "why")
    verb("status").add_argument("id", nargs="?")
    verb("check", "id")
    a = ap.parse_args(argv)

    tasks = taskgraph.project_tasks(Path.cwd(), default=False)
    path = Path(a.file).resolve() if a.file else (tasks.parent if tasks else Path.cwd()) / "hypotheses.json"
    now = datetime.now().isoformat(timespec="seconds")
    if a.verb in ("status", "brief", "check"):
        doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if a.id and a.id not in doc:
            raise SystemExit(f"no hypothesis {a.id} in {path}")
        if a.verb == "brief":
            print(brief(a.id, doc[a.id], path.parent))
            return 0
        print("\n".join(describe(k, h, path.parent) for k, h in doc.items() if a.id in (None, k)) or "no hypotheses")
        return int(a.verb == "check" and not verdict(doc[a.id], path.parent)[0].startswith("survived"))
    if blank := [k for k, v in vars(a).items() if isinstance(v, str) and k not in ("evidence", "file") and not v.strip()]:
        raise SystemExit(f"empty: {', '.join(blank)}")
    if a.verb == "new":
        with FileLock(path):
            doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if a.id in doc:
                raise SystemExit(f"{a.id} exists: revise it, or use a new id")
            doc[a.id] = {"by": a.agent, "versions": [{**{k: getattr(a, k) for k in CARD}, "why": "", "t": now}], "attacks": [], "rounds": []}
            write_atomic(path, json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
        print(f"{a.id}: not attacked")
        return 0

    def edit(h):
        mine = a.agent == h["by"]
        if a.verb in ("answer", "revise", "drop") and not mine:
            raise SystemExit(f"{a.verb} is for the proposer, {h['by']}")
        if a.verb in ("attack", "round", "rule") and mine:
            raise SystemExit(f"{a.verb} is for an agent that did not propose it")
        if a.verb in ("answer", "rule") and not 1 <= a.n <= len(h["attacks"]):
            raise SystemExit(f"no attack {a.n}")
        version = len(h["versions"])
        if a.verb == "attack":
            h["attacks"].append({"by": a.agent, "kind": a.kind, "what": a.what, "test": a.test, "version": version, "after": len(h["rounds"]), "t": now})
        elif a.verb == "round":
            seen = dict(c.split("=", 1) for c in a.checked if "=" in c)
            if missing := [k for k in KINDS if not seen.get(k, "").strip()]:
                raise SystemExit(f"say what was checked for: {', '.join(missing)}")
            h["rounds"].append({"by": a.agent, "version": version, "checked": {k: seen[k] for k in KINDS}, "t": now})
        elif a.verb == "answer":
            if a.how != "conceded" and not a.evidence:
                raise SystemExit("an argument is not an answer: give --evidence, or concede")
            sha = digest(path.parent, a.evidence) if a.evidence else None
            attack = h["attacks"][a.n - 1]
            attack["answer"] = {"how": a.how, "what": a.what, "evidence": a.evidence, "sha": sha, "t": now}
            attack.pop("ruling", None)
        elif a.verb == "rule":
            attack = h["attacks"][a.n - 1]
            if a.ruling == "closed" and not attack.get("answer"):
                raise SystemExit(f"attack {a.n} has no answer yet")
            if a.ruling == "closed" and attack["answer"]["how"] == "conceded" and version == attack["version"]:
                raise SystemExit(f"attack {a.n} was conceded: the proposer revises or drops the hypothesis first")
            attack["ruling"] = {"by": a.agent, "closed": a.ruling == "closed", "why": a.why, "t": now}
        elif a.verb == "revise":
            new = {k: getattr(a, k) or h["versions"][-1][k] for k in CARD}
            if all(new[k] == h["versions"][-1][k] for k in CARD):
                raise SystemExit("nothing changed: give --claim, --predicts or --wrong-if")
            h["versions"].append({**new, "why": a.why, "t": now})
        else:
            h["dropped"] = {"why": a.why, "t": now}
    change(path, a.id, a.agent, edit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
