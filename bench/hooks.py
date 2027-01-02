"""Benchmark: what the hooks add to ordinary work, each call a fresh Python as the harness starts it. CLI: python bench/hooks.py <command | edit>"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import stackconfig

WORK = stackconfig.CFG["skills_dir"]    # the installed copy, so both versions compared are asked about the same files
CALLS = {
    "command": ("bash-guard", [{"command": c} for c in ("ls -la", "git status --short", "python -m json.tool graph.json", "grep -rn main tools | head")]),
    "edit": ("comment-check", [{"file_path": str(Path(WORK, f)), "new_string": s} for f, s in (
        ("tools/cost.py", "    total = 0"), ("tools/loop.py", "import stackconfig"), ("README.md", "text"), ("tools/rooms.py", "    return out"))]),
}
hook, inputs = CALLS[sys.argv[1]]
for given in inputs * 3:
    event = json.dumps({"session_id": "bench000", "cwd": WORK, "tool_name": "Bash", "tool_input": given})
    r = subprocess.run([sys.executable, "-S", str(ROOT / "tools" / "hooks.py"), hook], input=event, capture_output=True, text=True, check=True)
    print(r.stdout, r.stderr)
