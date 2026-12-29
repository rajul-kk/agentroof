"""tidy.py: nothing is lost when a long note is shortened, and what the status block says to tidy."""
import subprocess

import pytest
import tidy

LOG = "# Log\n\n## Standing rules\n- owner: never push\n" + "".join(f"- entry {i} {'x' * 90}\n" for i in range(100))


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True, check=False).stdout


@pytest.fixture
def log(tmp_path):
    f = tmp_path / "context.md"
    f.write_bytes(LOG.encode())
    return f


def test_trim_keeps_every_byte_and_puts_what_still_matters_on_top(log):
    archive = tidy.trim(log, 2, "## Still needed\n- owner: never push\n", today="2026-01-01")
    now, old = log.read_bytes(), archive.read_bytes()
    assert now.startswith(b"# Log\n\n## Still needed\n- owner: never push\n\nOlder entries") and now.count(b"# Log") == 1
    kept = now[now.index(b"- entry"):]
    assert old.split(b"2026-01-01\n\n", 1)[1] + kept == LOG.encode() and 1024 < len(kept) <= 2048

    log.write_bytes(now + b"- entry new\n" * 300)
    second = log.read_bytes()
    tidy.trim(log, 1, today="2026-01-02")
    moved = archive.read_bytes()[len(old):].split(b"2026-01-02\n\n", 1)[1]
    assert archive.read_bytes().startswith(old) and second.startswith(moved) and log.read_bytes().endswith(second[len(moved):])


def test_trim_to_nothing_replaces_a_brief_and_archives_the_old_one(log):
    archive = tidy.trim(log, 0, "# Brief\nshort\n")
    assert log.read_bytes().startswith(b"# Brief\nshort\n\nOlder entries") and archive.read_bytes().endswith(LOG.encode())


def test_trim_keeps_a_line_added_while_it_works(log, monkeypatch):
    def add_line(*_):
        with open(log, "ab") as f:
            f.write(b"- late\n")
    monkeypatch.setattr(tidy, "keep_out_of_git", add_line)
    tidy.trim(log, 1)
    assert log.read_bytes().endswith(b"- late\n")


def test_trim_stops_when_the_file_was_rewritten(log, monkeypatch):
    monkeypatch.setattr(tidy, "keep_out_of_git", lambda *_: log.write_bytes(b"new\n"))
    with pytest.raises(SystemExit, match="rewritten"):
        tidy.trim(log, 1)
    assert log.read_bytes() == b"new\n"


def test_the_archive_stays_out_of_git_when_the_log_does(log, tmp_path):
    git(tmp_path, "init", "-q")
    exclude = tmp_path / ".git" / "info" / "exclude"
    exclude.write_text("/context.md", encoding="utf-8")
    tidy.trim(log, 1)
    assert git(tmp_path, "status", "--porcelain") == ""
    assert exclude.read_text(encoding="utf-8") == "/context.md\n/context-archive.md\n"


def test_apply_needs_a_word_on_what_must_stay(log, capsys):
    tidy.main(["trim", str(log), "--keep-kb", "2"])
    out = capsys.readouterr().out
    assert "4: - owner: never push" in out and "3: ## Standing rules" in out and "entry 5 " not in out
    with pytest.raises(SystemExit, match="--carry"):
        tidy.main(["trim", str(log), "--apply"])
    assert log.read_bytes() == LOG.encode()


def test_report_names_long_notes_clutter_and_other_systems(tmp_path):
    assert tidy.report(tmp_path) == []
    (tmp_path / "handoff.md").write_text("x" * 13 * 1024, encoding="utf-8")
    for i in range(21):
        (tmp_path / f"a.json.bak-{i}").write_text("x", encoding="utf-8")
    flows = tmp_path / ".github" / "workflows"
    flows.mkdir(parents=True)
    (flows / "t.yml").write_text("os: [ubuntu-latest, windows-2022]", encoding="utf-8")
    long, backups, systems = tidy.report(tmp_path)
    assert "handoff.md is 13 KB (limit 12)" in long and "21 backup files" in backups and "ubuntu, windows" in systems
    assert tidy.main(["status", str(tmp_path)]) == 0 and len(list(tmp_path.glob("*.bak-*"))) == 21
