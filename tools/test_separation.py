"""separation.py: what each file is for, what is worth a look, and an edit that closes an import loop."""
import subprocess

import hooks
import pytest
import separation


@pytest.fixture
def repo(tmp_path):
    def put(name, text):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    put("base.py", '"""Shared settings."""\n')
    for n in "abc":
        put(f"{n}.py", f'"""Does {n}."""\nimport base\n')
    put("big.py", "import a\n\n\ndef long():\n" + "    x = 1\n" * 120)
    put("test_a.py", "import a\n")
    put("pkg/__init__.py", "from . import one\n")
    put("pkg/one.py", "VALUE = 1\n")
    put("pkg/two.py", "from pkg import one\n")
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)
    return tmp_path


def test_files_get_a_role_a_description_and_what_is_worth_a_look(repo):
    rows = {r["file"]: r for r in separation.files(repo)}
    assert {f: rows[f]["role"] for f in ("base.py", "a.py", "big.py", "test_a.py")} == {
        "base.py": "shared", "a.py": "part", "big.py": "entry", "test_a.py": "test"}
    assert rows["base.py"]["does"] == "Shared settings." and rows["base.py"]["notes"] == []
    assert rows["big.py"]["notes"] == ["long is 121 lines", "does not say what it is for"]
    assert rows["test_a.py"]["notes"] == []


def test_a_file_git_ignores_is_left_out(repo):
    (repo / ".gitignore").write_text("runs/\n", encoding="utf-8")
    (repo / "runs").mkdir()
    (repo / "runs" / "copy.py").write_text("import a\n", encoding="utf-8")
    assert "runs/copy.py" not in [r["file"] for r in separation.files(repo)]


def test_an_edit_that_closes_a_loop_is_reported_and_others_are_not(repo):
    (repo / "base.py").write_text("import json\nimport a\n", encoding="utf-8")
    assert separation.load_loop(repo / "base.py", "import a\n") == ["base.py", "a.py", "base.py"]
    assert separation.load_loop(repo / "base.py", "import json\n") is None                 # the loop is not this edit's
    assert separation.load_loop(repo / "b.py", "import base\n") is None                    # it leads to the loop, not through b
    (repo / "base.py").write_text("def f():\n    import a\n", encoding="utf-8")
    assert separation.load_loop(repo / "base.py", "    import a\n") is None                # not at load time
    assert separation.load_loop(repo / "pkg/one.py", "VALUE = 1\n") is None
    (repo / "pkg/one.py").write_text("from pkg.two import x\n", encoding="utf-8")
    assert separation.load_loop(repo / "pkg/one.py", "from pkg.two import x\n") == ["pkg/one.py", "pkg/two.py", "pkg/one.py"]


def test_the_edit_hook_says_so_once_per_edit(repo):
    (repo / "base.py").write_text("import a\n", encoding="utf-8")
    out = hooks.comment_check({"tool_input": {"file_path": str(repo / "base.py"), "new_string": "import a"}})
    assert "base.py -> a.py -> base.py" in out["hookSpecificOutput"]["additionalContext"]
    assert hooks.comment_check({"tool_input": {"file_path": str(repo / "c.py"), "new_string": "import base"}}) is None
