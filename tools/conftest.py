"""Every test's event, learning, flag and handoff records and lints are in its own tmp_path, never the machine's live ones."""
import subprocess

import eventlog
import learn
import memlint
import pytest
import stackconfig


@pytest.fixture(autouse=True)
def _private_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "events.jsonl")
    monkeypatch.setattr(learn, "LOG", tmp_path / "learning.jsonl")
    monkeypatch.setitem(stackconfig.CFG, "settings", {})
    monkeypatch.setitem(stackconfig.CFG, "projects", {})
    monkeypatch.setattr(memlint, "SHARED", tmp_path / "no-memory")
    monkeypatch.setattr(subprocess.Popen, "__init__", subprocess.Popen.__init__)    # undoes proc.no_popups
