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
    pkg.mkdir()
    for m in MODULES:
        shutil.copy(TOOLS / f"{m}.py", pkg)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SLOTS_", "EVENTLOG", "DEVSTACK_", "CLAUDE"))}
    env.update(HOME=str(home), USERPROFILE=str(home), GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_1="safe.directory", GIT_CONFIG_VALUE_1="*",
               GIT_CONFIG_KEY_0=f"url.{TOOLS.parent.as_uri()}.insteadOf", GIT_CONFIG_VALUE_0=suite.REPO)

    def devloop(*args):
        r = subprocess.run([sys.executable, str(pkg / "suite.py"), *args], cwd=tmp_path, env=env, capture_output=True,
                           text=True, timeout=100)
        return r.returncode, r.stdout + r.stderr

    settings, config = home / ".claude" / "settings.json", home / ".devstack.json"
    code, out = devloop("status")
    assert code == 1 and "devloop setup" in out, out

    code, out = devloop("setup")
    assert code == 0 and "nothing is set up yet" in out, out
    assert not settings.exists() and not config.exists() and not (home / ".claude" / "skills").exists()

    code, out = devloop("setup", "--apply")
    assert "record:" in out, out
    record = re.search(r"record: (.+)", out).group(1)
    assert set(json.loads(config.read_text(encoding="utf-8"))["modules"]) == {"jobs", "devloop-research", "evidence-ext", "orchestration-ext"}
    assert (home / ".claude" / "skills" / "jobs" / "SKILL.md").is_file()
    hook = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["Stop"][0]["hooks"][0]["command"]
    assert Path(suite.base_python()).as_posix() in hook and "my home/.claude-shared-skills/tools/hooks.py" in hook, hook

    code, out = devloop("flags", "list")
    assert code == 0, out

    code, out = devloop("setup", "--rollback", record)
    assert code == 0 and not settings.exists() and not config.exists(), out
