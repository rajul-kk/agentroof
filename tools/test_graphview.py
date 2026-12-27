"""The import graph's modules, choice of boxes, colours and drawing."""
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import graphview
import pytest


needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node to run the drawing")


@pytest.fixture
def repo(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)
    for name, text in {"main": "import model\nimport data\n", "model": "import data\n", "data": "", "alone": "", "test_model": "import model\n"}.items():
        (tmp_path / f"{name}.py").write_text(text)
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "first")
    return tmp_path


def commit(repo):
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "more"], check=True)


def links(got):
    return {(x["from"], x["to"]): x["kind"] for x in got["links"]}


def draw(got):
    run = ("globalThis.ELK=require('./elk.bundled.js');let s='';process.stdin.on('data',d=>s+=d).on('end',()=>"
           "require('./graph.js').graphSvg(JSON.parse(s)).then(x=>process.stdout.write(x)))")
    return subprocess.run(["node", "-e", run], cwd=graphview.HERE, input=json.dumps(got), text=True, capture_output=True, check=True).stdout


def boxes(got):
    return {b["id"]: b["kind"] for b in got["boxes"]}


def test_the_whole_project_leaves_tests_out(repo):
    got = graphview.view(repo)
    assert set(boxes(got)) == {"main.py", "model.py", "data.py", "alone.py"} and got["note"] == "1 test file left out."
    assert set(links(got)) == {("main.py", "model.py"), ("main.py", "data.py"), ("model.py", "data.py")}
    assert "test_model.py" in got["places"]


def test_one_file_shows_only_its_own_links_tests_included(repo):
    got = graphview.view(repo, "model.py")
    assert set(links(got)) == {("main.py", "model.py"), ("test_model.py", "model.py"), ("model.py", "data.py")}
    assert boxes(got)["model.py"] == "here" and "alone.py" not in boxes(got) and got["across"]
    with pytest.raises(ValueError, match="no module, folder or Python file"):
        graphview.view(repo, "nope.py")


def test_a_comparison_marks_new_and_removed_files_and_links_and_loops(repo):
    (repo / "score.py").write_text("")
    (repo / "main.py").write_text("import model\nimport score\n")
    (repo / "data.py").write_text("import model\n")
    (repo / "alone.py").unlink()
    got = graphview.view(repo, against="HEAD")
    assert links(got) == {("main.py", "model.py"): "same", ("main.py", "score.py"): "new", ("main.py", "data.py"): "gone",
                          ("model.py", "data.py"): "loop", ("data.py", "model.py"): "loop",
                          ("test_model.py", "model.py"): "same"}
    assert next(x["n"] for x in got["links"] if x["kind"] == "gone") == 1
    assert boxes(got)["score.py"] == "new" and boxes(got)["alone.py"] == "gone"
    for bad in ("nope", "--output=x"):
        with pytest.raises(ValueError, match="no commit"):
            graphview.view(repo, against=bad)


def test_a_file_that_does_not_parse_is_named(repo):
    (repo / "main.py").write_text("import (")
    assert "missing: main.py." in graphview.view(repo, against="HEAD")["note"]
    with pytest.raises(SystemExit, match="could not be read: main.py"):
        graphview.main([str(repo), "--check"])
    commit(repo)
    (repo / "main.py").write_text("import model\n")
    assert "missing: main.py at HEAD." in graphview.view(repo, against="HEAD")["note"]


def test_a_commit_is_read_whole_and_a_folder_counts_the_files_it_holds_now(repo):
    (repo / "a/s").mkdir(parents=True)
    for f in "xyz":
        (repo / f"a/s/{f}.py").write_text("")
    (repo / ".gitattributes").write_text("a export-ignore\n")
    commit(repo)
    assert graphview.view(repo, against="HEAD")["note"] == "No file or import was added or removed."
    (repo / "a/s/x.py").unlink()
    (repo / "a/one.py").write_text("")
    got = graphview.view(repo, "a", "HEAD")
    assert [(b["id"], b["kind"], b["sub"]) for b in got["boxes"]] == [("a/one.py", "new", "a"), ("a/s", "same", "2 files")]
    assert "doesn't show changes inside" in got["note"]


def test_what_is_left_out_is_said(repo, tmp_path_factory):
    (repo / "tests").mkdir()
    (repo / "tests/test_a.py").write_text("")
    assert graphview.view(repo, "tests")["note"] == "Inside tests. 1 test file left out."
    (repo / "graph.json").write_text(json.dumps({"modules": {"App": ["tools/a*"], "Typo": ["ap/*"]}}), encoding="utf-8-sig")
    (repo / "tools").mkdir()
    for f in "ab":
        (repo / f"tools/{f}.py").write_text("")
    assert graphview.view(repo)["note"].startswith("No files for Typo in graph.json.")
    got = graphview.view(repo, "tools")
    assert boxes(got).keys() == {"tools/b.py"} and got["note"] == "Inside tools, without the files of other modules."
    bare = tmp_path_factory.mktemp("bare")
    subprocess.run(["git", "init", "-q", str(bare)], check=True)
    assert graphview.view(bare)["note"] == "No Python files to show."


def test_a_large_project_shows_folders_and_a_comparison_only_what_changed(repo):
    (repo / "src/app").mkdir(parents=True)
    for n in range(graphview.MANY + 1):
        (repo / f"src/app/m{n}.py").write_text("import model\n" if n < 2 else "")
    got = graphview.view(repo)
    assert boxes(got).keys() == {"src", "main.py", "model.py", "data.py", "alone.py"}
    assert next(x["n"] for x in got["links"] if x["from"] == "src") == 2
    many = graphview.view(repo, str(Path("src/app")))
    assert many["boxes"] == [] and "too many" in many["note"] and "src/app" in many["places"]
    commit(repo)
    assert graphview.view(repo, against="HEAD")["note"] == "No file or import was added or removed."
    (repo / "alone.py").write_text("import data\n")
    assert links(graphview.view(repo, against="HEAD"))["alone.py", "data.py"] == "new"


def test_named_modules_group_files_and_the_check_reports_their_loops(repo):
    (repo / "graph.json").write_text(json.dumps({"modules": {"Top": ["main.py", "data.py"], "Middle": ["model*"]}}))
    got = graphview.view(repo)
    assert links(got) == {("Top", "Middle"): "loop", ("Middle", "Top"): "loop"} and boxes(got).keys() == {"Top", "Middle", "alone.py"}
    assert boxes(graphview.view(repo, "Top")).keys() == {"main.py", "data.py"}
    with pytest.raises(SystemExit, match="loop: Middle, Top"):
        graphview.main([str(repo), "--check"])
    (repo / "graph.json").unlink()
    with pytest.raises(SystemExit) as clean:
        graphview.main([str(repo), "--check"])
    assert clean.value.code == 0
    for bad in ('{"modules": {"Top": "main.py"}}', "[]", "{"):
        (repo / "graph.json").write_text(bad)
        with pytest.raises(ValueError, match="graph.json must hold"):
            graphview.view(repo)


def test_the_page_needs_no_other_file_and_escapes_its_data(repo):
    got = {**graphview.view(repo), "note": "</script><b>"}
    text = graphview.page(got)
    assert "</script><b>" not in text and "src=" not in text.split("<script>")[0] and "new ELK()" in text


def test_the_layout_library_is_the_published_file():
    assert hashlib.sha384((graphview.HERE / "elk.bundled.js").read_bytes()).hexdigest() == "93b385c2db0c7c5c9853be736613e40bc5510129c6ad6d69c5abd49e8cce88ed81e4ce60bfa3d818e9046194eb56dbe8"


@needs_node
def test_the_drawing_keeps_names_and_kinds_and_escapes_them():
    svg = draw({"across": False, "boxes": [{"id": "a<b", "name": "a<b", "sub": "x", "kind": "new"}, {"id": "c", "name": "c", "sub": "x", "kind": "same"}],
                "links": [{"from": "a<b", "to": "c", "kind": "gone", "n": 2}]})
    assert 'class="new" data-at="a&#60;b"' in svg and '<path class="gone"' in svg and "a&#60;b imports c (2 imports)" in svg and "a<b" not in svg


@needs_node
def test_no_arrow_runs_through_a_box(repo):
    for n in range(12):
        (repo / f"m{n}.py").write_text("import data\nimport main\n" + "".join(f"import m{k}\n" for k in range(n)))
    for at in (None, "data.py"):
        got = graphview.view(repo, at)
        svg = draw(got)
        rects = [tuple(map(float, r)) for r in re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', svg)]
        paths = re.findall(r'<path class="\w+" d="([^"]+)"', svg)
        assert len(rects) == len(got["boxes"]) and len(paths) == len(got["links"])
        for d in paths:
            pts = [tuple(map(float, p)) for p in re.findall(r"([\d.]+) ([\d.]+)", d)]
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                for x, y, w, h in rects:
                    assert (max(ax, bx) <= x + .1 or min(ax, bx) >= x + w - .1 or max(ay, by) <= y + .1 or min(ay, by) >= y + h - .1), d


def test_devloops_own_modules_import_in_one_direction():
    assert graphview.check(graphview.HERE.parent) == []
