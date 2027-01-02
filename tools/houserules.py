"""The owner's rules for what others will see, as checks the commit commands run, so every agent meets them."""
import re
from pathlib import Path

import stackconfig

AGENTS = r"claude|anthropic|codex|openai|chatgpt|copilot|gemini"
CREDIT = re.compile(rf"co-authored-by:[^\n]*\b(?:{AGENTS})\b|(?:generated|written|made|created) (?:with|by) \[?(?:{AGENTS})\b", re.IGNORECASE)
NOTES = ("goals.md", "ambitions.md", "context.md", "context-archive.md", "decisions.md", "handoff.md", "plan.md", "tasks-plan.md", "tasks.json")
MACHINERY = re.compile(r"\b(?:devloop|dev-loop|looptools|taskgraph|" + "|".join(map(re.escape, NOTES)) + r")\b", re.IGNORECASE)


def private(repo):
    """Whether `repo` must not show the workflow; the stack's own repo is about it."""
    return (stackconfig.setting("private_workflow", repo)
            and not stackconfig.same(stackconfig.main_folder(repo), stackconfig.CFG["skills_dir"]))


def message_problem(text, repo):
    """Why a commit message or pull request text breaks a rule that is on for `repo`, or None."""
    if stackconfig.setting("no_ai_credit", repo) and (m := CREDIT.search(text)):
        return f"no_ai_credit is on, and the text says `{m.group(0)}`: leave it out"
    if private(repo) and (m := MACHINERY.search(text)):
        return f"private_workflow is on, and the text names `{m.group(0)}`: say what the change does instead"
    return None


def file_problem(path, repo, tracked):
    """Why the file `path` of `repo` may not be committed under a rule that is on, or None."""
    if not tracked and Path(path).name in NOTES and private(repo):
        return f"{path}: private_workflow is on, so this note stays out of the repo (.git/info/exclude)"
    text = (Path(repo) / path).read_text(encoding="utf-8", errors="ignore")
    if stackconfig.setting("no_ai_credit", repo) and (m := CREDIT.search(text)):
        return f"{path}: no_ai_credit is on, and it says `{m.group(0)}`: leave it out"
    return None
