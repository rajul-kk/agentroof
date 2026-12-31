"""Commands known to need a lot of memory, and what to do when there is no room for one (behaviour: README.md)."""
import re
import shlex

GB = 3.0
BEFORE = re.compile(r"(?:(?:time|env|sudo|exec|npx|bunx|uvx?|run|poetry|pnpm exec|(?:\S*[/\\])?(?:python|py)[\d.]*(?:\.exe)?\s+-m|\w+=\S*)\s+)*")
BUILDS = [re.compile(p + r"\s*$" if whole else p + r"(?!\S)") for whole, p in (
    (False, r"(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?build"), (True, r"(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test"), (False, r"next\s+build"),
    (False, r"cargo\s+build"), (True, r"cargo\s+test(?:\s+-\S+)*"), (False, r"docker\s+(?:build|buildx\s+build|compose\s+(?:up|build))"),
    (False, r"bazel(?:isk)?\s+(?:build|test)"), (False, r"make\s+(?:.*\s)?-j\d*"), (True, r"ninja(?:\s+-j\s*\d+)?"),
    (False, r"(?:\./)?gradlew?\s+(?:.*\s)?(?:build|assemble\w*|test)"), (False, r"mvn\s+(?:.*\s)?(?:package|install|test)"), (True, r"tox"),
    (False, r"go\s+(?:build|test)\s+(?:.*\s)?\./\.\.\."), (True, r"jest"), (True, r"vitest\s+run"))]
SMALL = re.compile(r"\.py\b|::|(?:^|\s)-k\b|(?:^|\s)--(?:co|collect-only|version|help)\b")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.MULTILINE | re.DOTALL)
QUOTED = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'")


def is_heavy(cmd):
    """True for whole builds and full test runs; a test run that names a file or a test is not one."""
    bare = QUOTED.sub("x", HEREDOC.sub("", cmd))    # text in quotes starts nothing
    for part in re.split(r"[;&|()\n]+", bare):
        part = part.strip()
        part = part[BEFORE.match(part).end():].strip()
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
