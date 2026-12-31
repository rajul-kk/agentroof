"""The full-suite command: a clean home folder, the packaged files alone, and a download from this repo instead of the web."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import suite

TOOLS = Path(__file__).resolve().parent
MODULES = json.loads(re.search(r"py-modules = (\[.*\])", (TOOLS.parent / "pyproject.toml").read_text(encoding="utf-8")).group(1))


def test_setup_previews_then_applies_and_the_command_then_runs_the_suite(tmp_path):
    home, pkg = tmp_path / "my home", tmp_path / "pkg"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude-work" / "projects").mkdir(parents=True)     # a second account
    (home / ".claude-work" / "settings.json").write_text("{}", encoding="utf-8")
    (home / ".claude-notes").mkdir()
    work = tmp_path / "web-shop"
    work.mkdir()
    pkg.mkdir()
    for m in MODULES:
        shutil.copy(TOOLS / f"{m}.py", pkg)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SLOTS_", "EVENTLOG", "DEVSTACK_", "CLAUDE"))}
    env.update(HOME=str(home), USERPROFILE=str(home), GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_1="safe.directory", GIT_CONFIG_VALUE_1="*",
               GIT_CONFIG_KEY_0=f"url.{TOOLS.parent.as_uri()}.insteadOf", GIT_CONFIG_VALUE_0=suite.REPO)

    def devloop(*args, cwd=tmp_path):
        r = subprocess.run([sys.executable, str(pkg / "suite.py"), *args], cwd=cwd, env=env, capture_output=True,
                           text=True, timeout=100)
        return r.returncode, r.stdout + r.stderr

    settings, config = home / ".claude" / "settings.json", home / ".devstack.json"
    code, out = devloop("status")
    assert code == 1 and "devloop setup" in out, out

    code, out = devloop("setup", "--tools-only")
    assert code == 0 and "The commands work now" in out and not settings.exists() and not config.exists(), out
    code, out = devloop("setup")
    assert code == 0 and "nothing is set up yet" in out, out
    assert not settings.exists() and not config.exists() and not (home / ".claude" / "skills").exists()

    code, out = devloop("setup", "--apply")
    assert code == 0 and "record:" in out and "Goal:" in out, out     # a first install must not end in an error
    record = re.search(r"record: (.+)", out).group(1)
    cfg = json.loads(config.read_text(encoding="utf-8"))
    assert cfg["modules"] == ["jobs"] and (home / ".claude-shared-memory" / "lints" / "common.md").is_file() and [Path(d).name for d in cfg["account_dirs"]] == [".claude", ".claude-work"]
    assert (home / ".claude-work" / "skills" / "devloop" / "SKILL.md").is_file() and "hooks.py" in (
        home / ".claude-work" / "settings.json").read_text(encoding="utf-8")
    assert (home / ".claude" / "skills" / "jobs" / "SKILL.md").is_file()
    hook = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["Stop"][0]["hooks"][0]["command"]
    assert Path(suite.base_python()).as_posix() in hook and "my home/.claude-shared-skills/tools/hooks.py" in hook, hook

    code, out = devloop("flags", "list")
    assert code == 0, out

    code, out = devloop("goal", "Goal: say hello. Done when: hello.py prints hello.", cwd=work)
    assert code == 0 and "use devloop, plan goal1" in out, out
    code, out = devloop("status", cwd=work)
    assert "tasks: graph ok" in out and "say hello" in out, out
    code, out = devloop("dashboard", "--once")
    assert code == 0 and "web-shop" in out, out

    code, out = devloop("setup", "--all")
    assert code == 0 and all(m in out for m in ("devloop-research", "evidence-ext", "orchestration-ext")) and "commit-queue" not in out, out

    code, out = devloop("setup", "--rollback", record)
    assert code == 0 and not settings.exists() and not config.exists(), out
