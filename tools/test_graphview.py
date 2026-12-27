"""The import graph's choice of files, colours and layout."""
import re
import subprocess

import graphview
import pytest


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


def paths(svg, kind):
    return svg.count(f'<path class="{kind}"')


def test_the_whole_project_leaves_tests_out_and_puts_importers_on_top(repo):
    got = graphview.draw(repo)
    assert 'data-file="test_model.py"' not in got["svg"] and got["note"] == "1 test files left out."
    assert paths(got["svg"], "same") == 3 and "test_model.py" in got["files"]
    graph = {"main.py": {"model.py", "data.py"}, "model.py": {"data.py"}}
    assert graphview.layers({"main.py", "model.py", "data.py"}, graph) == [["main.py"], ["model.py"], ["data.py"]]


def test_one_file_shows_only_its_own_links_tests_included(repo):
    svg = graphview.draw(repo, file="model.py")["svg"]
    assert paths(svg, "same") == 3 and 'class="here" data-file="model.py"' in svg and "alone.py" not in svg
    with pytest.raises(ValueError, match="no Python file"):
        graphview.draw(repo, file="nope.py")


def test_a_comparison_marks_new_and_removed_files_and_links_and_loops(repo):
    (repo / "score.py").write_text("")
    (repo / "main.py").write_text("import model\nimport score\n")
    (repo / "data.py").write_text("import model\n")
    (repo / "alone.py").unlink()
    svg = graphview.draw(repo, against="HEAD")["svg"]
    assert (paths(svg, "new"), paths(svg, "gone"), paths(svg, "cycle")) == (1, 1, 2)
    assert 'class="new" data-file="score.py"' in svg and 'class="gone" data-file="alone.py"' in svg
    for bad in ("nope", "--output=x"):
        with pytest.raises(ValueError, match="no commit"):
            graphview.draw(repo, against=bad)


def test_a_file_that_does_not_parse_is_named(repo):
    (repo / "main.py").write_text("import (")
    assert "missing: main.py" in graphview.draw(repo, against="HEAD")["note"]


def test_lines_go_round_boxes_and_a_mutual_pair_is_two_lines():
    long = "a_much_longer_name.py"
    svg = graphview.svg({"a.py", long, "c.py"}, {"a.py": {long, "c.py"}, long: {"c.py"}, "c.py": set()})
    box, wide = map(float, re.search(r'<rect x="(\d+)" y="106" width="(\d+)"', svg).groups())
    start, bend = map(float, re.search(r'd="M(\d+) 54 C(\d+)[^>]*><title>a.py imports c.py', svg).groups())
    assert start + 0.75 * (bend - start) > box + wide and float(re.search(r'width="(\d+)"', svg)[1]) >= bend
    pair = graphview.svg({"a.py", "b.py"}, {"a.py": {"b.py"}, "b.py": set()}, {"a.py": {"b.py"}, "b.py": {"a.py"}})
    assert len(set(re.findall(r'<path class="(?:same|gone)" d="M(\d+)', pair))) == 2


def test_a_large_project_draws_only_what_changed(repo):
    for n in range(graphview.MANY + 1):
        (repo / f"m{n}.py").write_text("")
    assert graphview.draw(repo)["svg"] == "" and "too many" in graphview.draw(repo)["note"]
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "more"], check=True)
    assert graphview.draw(repo, against="HEAD")["note"] == "No file or import was added or removed."
    (repo / "m1.py").write_text("import m2\n")
    svg = graphview.draw(repo, against="HEAD")["svg"]
    assert svg.count("data-file") == 2 and paths(svg, "new") == 1
