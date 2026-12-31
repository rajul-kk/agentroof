"""The installed package's `devloop` command: fetches and sets up the whole suite, then runs its tools from any folder.

CLI: devloop setup            download the suite and preview what it would link and change (--all: with every add-on)
     devloop setup --tools-only    download it and stop there: the commands and the dashboard, nothing added to your agents
     devloop setup --apply    make those changes (undo: devloop setup --rollback <record>)
     devloop <command> ...    any command of tools/devloop.py, such as status, plan, claim or dashboard
"""
import os
import subprocess
import sys
from pathlib import Path

import stackconfig

REPO = "https://github.com/rajul-kk/agentroof"
NEXT = """
Ready. Open one of your projects in your coding agent, in a new chat, and say:

  Use devloop. Goal: <what you want>. Done when: <how you will know>. Limits: <what it may not do>.

See every project at once with `devloop dashboard`."""


def base_python():
    """The Python under the package's own environment, which an upgrade or `uvx` deletes; the hooks keep this path."""
    exe = getattr(sys, "_base_executable", None) or sys.executable
    return exe if os.name == "nt" else os.path.realpath(exe)


def modules(root, cfg):
    """Every add-on, but commit-queue only where its scheduler exists."""
    found = [p.name for part in ("modules", "extensions") for p in sorted((root / part).iterdir()) if (p / "SKILL.md").is_file()]
    return [m for m in found if m != "commit-queue" or Path(cfg["commit_schedule"]).is_dir()]


def setup(root, cfg, args):
    if not (root / "tools" / "install.py").is_file():
        print(f"downloading {REPO} to {root}", flush=True)
        if subprocess.run(["git", "clone", "-q", REPO, str(root)], check=False).returncode:
            raise SystemExit("the download failed; nothing else was changed")
    if "--tools-only" in args:
        print("The commands work now, such as `agentroof dashboard`. Nothing was added to your agents; `agentroof setup` shows what that would be.")
        return 0
    if "--all" in args:
        args = ["--modules", ",".join(modules(root, cfg)), *(a for a in args if a != "--all")]
    elif not stackconfig.config_path().exists() and not any(a.startswith(("--modules", "--rollback")) for a in args):
        args = ["--modules", "jobs", *args]
    code = run(root / "tools" / "install.py", args)
    if not {"--apply", "--rollback"} & set(args):
        print("nothing is set up yet: run `devloop setup --apply` to make these changes")
    elif not code and "--apply" in args:
        print(NEXT)
    return code


def run(script, args):
    try:
        return subprocess.run([base_python(), str(script), *args], check=False).returncode
    except KeyboardInterrupt:
        return 130


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cfg = stackconfig.CFG
    root = Path(cfg["skills_dir"])
    if argv[:1] == ["setup"]:
        return setup(root, cfg, argv[1:])
    if not (root / "tools" / "devloop.py").is_file():
        raise SystemExit(__doc__)
    return run(root / "tools" / "devloop.py", argv)


if __name__ == "__main__":
    sys.exit(main())
