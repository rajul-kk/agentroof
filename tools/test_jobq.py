"""The queue on its own: a clean home folder, real detached jobs, and only the files the package lists."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import slots

TOOLS = Path(__file__).resolve().parent
MODULES = re.search(r"py-modules = (\[.*\])", (TOOLS.parent / "standalone" / "job-queue" / "pyproject.toml").read_text(encoding="utf-8")).group(1)


@pytest.fixture
def jobq(tmp_path):
    """Runs the packaged files alone, with no config and no other devloop file beside them."""
    (tmp_path / "pkg").mkdir()
    (tmp_path / "my work").mkdir()
    for m in json.loads(MODULES):
        shutil.copy(TOOLS / f"{m}.py", tmp_path / "pkg")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SLOTS_", "EVENTLOG", "DEVSTACK_"))}
    env.update(HOME=str(tmp_path), USERPROFILE=str(tmp_path), SLOTS_MARGIN_GB="0", SLOTS_OS_RESERVE_GB="0")

    def call(*args, **more_env):
        return subprocess.run([sys.executable, str(tmp_path / "pkg" / "jobq.py"), *args], cwd=tmp_path / "my work",
                              env=env | more_env, capture_output=True, text=True, timeout=100)
    return call


def until(check, seconds=30):
    end = time.monotonic() + seconds
    while not (got := check()):
        assert time.monotonic() < end, "timed out"
        time.sleep(0.2)
    return got


def test_a_job_runs_detached_and_wait_reports_its_exit_code(jobq, tmp_path):
    good = jobq("run", "--gb", "0.1", sys.executable, "-c", "print('hi')")
    bad = jobq("run", "--gb", "0.1", "--name", "bad", "--", sys.executable, "-c", "raise SystemExit(3)")
    assert good.returncode == bad.returncode == 0, good.stderr + bad.stderr
    ids = good.stdout.strip(), bad.stdout.strip()
    done = jobq("wait", ids[0])
    assert done.returncode == 0 and "rc=0" in done.stdout, done.stdout + done.stderr
    log = Path(re.search(r"output: (.+)", good.stderr).group(1))
    assert log.read_text(encoding="utf-8").split() == ["hi", "rc=0"] and tmp_path in log.parents
    both = jobq("wait", *ids)
    assert both.returncode == 1 and "bad: rc=3" in both.stdout


def test_a_job_with_no_stated_time_expects_its_past_one(jobq, tmp_path):
    cmd = ("run", "--wait", "--gb", "0.1", "--name", "nap")
    for more in ((), ("--min", "7"), ()):
        out = jobq(*cmd, *more, sys.executable, "-c", "pass")
        assert out.returncode == 0, out.stdout + out.stderr
    log = next(tmp_path.rglob("learning.jsonl"))
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert [r["expected_min"] for r in rows if r["kind"] == "timing"] == [30, 7, 1]


def test_cancel_stops_a_running_job_and_the_processes_it_started(jobq, tmp_path):
    beat = tmp_path / "beat"
    child = f"import time\nwhile True:\n    open({str(beat)!r}, 'w').write(str(time.time()))\n    time.sleep(0.1)"
    (tmp_path / "my work" / "parent.py").write_text(
        f"import subprocess, sys\nsubprocess.run([sys.executable, '-c', {child!r}])\n", encoding="utf-8")
    run = jobq("run", "--gb", "0.1", sys.executable, "parent.py").stdout.strip()
    until(beat.exists)
    assert f"running  {run}" in jobq("status").stdout
    out = jobq("cancel", run)
    assert out.returncode == 0 and "rc=cancelled" in out.stdout, out.stdout + out.stderr
    last = beat.stat().st_mtime_ns
    time.sleep(1)
    assert beat.stat().st_mtime_ns == last
    assert "running" not in jobq("status").stdout
    again = jobq("cancel", run)
    assert again.returncode == 1 and "already ended" in again.stderr


def test_a_job_that_does_not_fit_waits_and_can_be_cancelled(jobq):
    run = jobq("run", "--gb", "0.1", sys.executable, "-c", "print('ran')", SLOTS_MARGIN_GB="100000").stdout.strip()
    until(lambda: f"waiting  {run}" in jobq("status").stdout)
    out = jobq("cancel", run)
    assert out.returncode == 0 and "rc=cancelled" in out.stdout, out.stdout + out.stderr
    assert "waiting" not in jobq("status").stdout


def test_bad_commands_and_ids_are_refused_before_anything_is_queued(jobq):
    for args, why in ((("run",), "no command"), (("run", "cd a && b"), "not a program"), (("cancel", "nope"), "no jobq job"),
                      (("wait", "nope"), "no jobq job")):
        out = jobq(*args)
        assert out.returncode and why in out.stderr, out.stderr


def test_macos_memory_counts_the_pages_it_can_hand_out():
    text = ("Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages free:                    100.\n"
            "Pages active:                  900.\nPages inactive:                 20.\nPages speculative:               3.\n"
            "Pages wired down:              500.\n")
    assert slots.mac_free_pages(text) == 123


def test_this_machine_reports_free_memory():
    total, free = slots.memory_gb()
    assert 0 < free < total
