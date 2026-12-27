"""Checks for the advisory engineering profile."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "tools")]
import codegraph  # noqa: E402


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def test_architecture_debt_and_expiry():
    from datetime import date

    import importrules

    def scan(*pairs):
        return dict(files=list("abcd"), edges=[(a, b, "eager", "bare") for a, b in pairs])

    base = scan("ab", "ba")
    new = scan("ab", "ba", "ac", "cd", "dc")
    policy = {"allowed": {"a": [], "c": ["d"]}, "exceptions": [
        dict(source="a", target="c", phase="eager", until="2026-01-02", reason="migration")]}
    before = importrules.compare(base, new, policy, date(2026, 1, 1))
    assert before["inherited"] == [("a", "b", "eager")] and before["new"] == []
    assert before["waived"] == [("a", "c", "eager")]
    assert before["new_cycles"] == [("c", "d")] and before["inherited_cycles"] == [("a", "b")]
    after = importrules.compare(base, new, policy, date(2026, 1, 2))
    assert after["expired"] == after["new"] == before["waived"] and not after["waived"]


def test_disposable_comparison_and_missing_checks(tmp_path, monkeypatch):
    from copy import deepcopy

    import quality
    monkeypatch.setenv("TEMP", str(tmp_path))
    config = quality.profile(dict(paths=["."], roots=["."], tests=["test_unit.py"], outputs=[], external=[], policy={}))
    files = {"test_unit.py": b"import os, pathlib\ndef test_ok():\n assert pathlib.Path(os.environ['DEVSTACK_CONFIG']).is_file()\n"}
    side = quality.inspect_source(files, config)
    side.update(environment=quality.fingerprint(), runs=[quality.run(files, config) for _ in range(2)])
    assert quality.assess(side, side) == "clean", side["runs"]
    changed = deepcopy(side)
    changed["environment"] = {}
    assert quality.assess(side, changed) == "environment-mismatch"
    for code, expected in [("def test_ok(): assert False", "regression"), ("def test_else(): pass", "missing-check"),
                           ("import pytest\ndef test_ok(): pytest.skip()", "missing-check")]:
        candidate = quality.run({"test_unit.py": code.encode()}, config)
        assert quality.assess(side, dict(side, runs=[candidate, candidate])) == expected
        assert quality.assess(side, dict(side, runs=[side["runs"][0], candidate])) == "unstable"


def test_profile_compares_snapshots_in_isolation(tmp_path, monkeypatch):
    import json
    import tempfile

    import quality

    put(tmp_path / "pytest.ini", "[pytest]\naddopts = --bad-external-option")
    put(tmp_path / "conftest.py", "raise AssertionError('foreign conftest')")
    alias = tmp_path / "alias"
    alias.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(alias / ".."))
    repo = tmp_path / "my repo"
    test = """import warnings, sample
from pathlib import Path
def test_value():
    warnings.warn(str(Path.cwd()))
    Path('result').write_text(str(sample.VALUE))
"""
    base = {"src/sample.py": "VALUE = 1", "tests/test_it.py": test, "src/removed.py": ""}
    put(repo / "src/sample.py", "VALUE = 2")
    put(repo / "src/added.py", "")
    put(repo / "tests/test_it.py", test.replace("\n", "\r\n"))
    put(repo / "src/ignored.py", "")
    def git(args):
        if "ls-tree" in args:
            return b"".join(f"100644 blob abc\t{name}\0".encode() for name in base)
        if "ls-files" in args:
            return "\0".join([*base, "src/added.py"]).encode()
        assert "--filters" in args
        return base[args[-1].split(":./")[1]].encode()
    monkeypatch.setattr(quality.subprocess, "check_output", git)
    monkeypatch.setattr(quality, "fingerprint", lambda: {})
    monkeypatch.setattr(codegraph, "git", lambda *args: "abc")
    config = tmp_path / "profile.json"
    put(config, json.dumps(dict(paths=["src", "tests"], roots=["src"], tests=["tests"], outputs=["result"],
                                external=[], policy={})))
    report = tmp_path / "compare.json"
    quality.main([str(repo), "HEAD", str(config), str(report)])
    result = json.loads(report.read_text())
    assert result["outcome"] == "regression"
    assert result["changes"]["files"] == ["src/added.py", "src/removed.py", "src/sample.py"]
    assert result["changes"]["line_endings_only"] == ["tests/test_it.py"]
    assert not result["changes"]["warnings"] and not result["architecture"]["new"]
    assert not (repo / "result").exists()


def test_frozen_test_catches_weakened_candidate(monkeypatch):
    import buildreport
    import pytest
    import quality
    config = dict(paths=['.'], roots=['.'], external=[], tests=['test_value.py'], outputs=[], policy={})
    frozen = {'test_value.py': b'import sample\ndef test_value(): assert sample.x == 1'}
    base = dict(frozen, **{'sample.py': b'x=1'})
    changed = {'sample.py': b'x=2', 'test_value.py': b'def test_value(): pass'}
    monkeypatch.setattr(quality, 'snapshot', lambda repo, ref, paths: base if ref else changed)
    monkeypatch.setattr(quality, 'fingerprint', dict)
    report = quality.compare(None, 'base', config, frozen)
    assert report['outcome'] == 'regression'
    assert report['candidate']['files']['test_value.py'] == quality.digest(changed['test_value.py'])
    assert not buildreport.passed([{'rc': 'timeout'}] * 2, ['one'])
    assert not buildreport.passed([dict(rc=0, tests={'one': 'passed'})] * 2, ['one', 'two'])
    changed['conftest.py'] = b'raise AssertionError()'
    with pytest.raises(ValueError, match='configuration'):
        quality.compare(None, 'base', config, frozen)
