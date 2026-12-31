"""Lints per project: whose list a folder uses, imports, checks written in a lint, and what a complex task must answer."""
import subprocess

import autolint
import learn
import lessons
import memlint
import pytest
import stackconfig
import taskgraph as tg

COMMON = "# Lints: common\n\n## bugs\n\n- **L1 Name the encoding.** Every open names its encoding, or Windows guesses.\n"


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


@pytest.fixture
def shop(tmp_path, monkeypatch):
    """A repo with a task list, beside a second project, both reading lints from a private memory folder."""
    monkeypatch.setattr(memlint, "SHARED", tmp_path / "memory")
    (tmp_path / "memory" / "lints").mkdir(parents=True)
    (tmp_path / "memory" / "lints" / "common.md").write_text(COMMON, encoding="utf-8")
    repo = tmp_path / "web shop"
    (tmp_path / "phone").mkdir()
    repo.mkdir()
    git(repo, "init", "-qb", "main")
    (repo / ".gitignore").write_text("tasks.json*\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "start")
    tg.add(repo / "tasks.json", "stream-order-export", "stream the order export so that large files stop timing out")
    monkeypatch.chdir(repo)
    return repo


def test_a_worktree_and_a_repo_inside_a_project_use_the_projects_list(shop, tmp_path, monkeypatch):
    git(shop, "worktree", "add", "-q", str(tmp_path / "side"), "-b", "side")
    (shop / "inner" / ".git").mkdir(parents=True)
    for where in (shop, tmp_path / "side", shop / "inner"):
        assert stackconfig.same(stackconfig.project_folder(where), shop) and lessons.name_of(where) == "web-shop"
        assert stackconfig.same(tg.project_tasks(where), shop / "tasks.json")
    lessons.add(shop, "speed", "Read the export in pages", "One `orders.all()` took the page down at 80,000 rows.")
    monkeypatch.chdir(tmp_path)
    moved = shop.rename(tmp_path / "store")
    path = lessons.lists()["web-shop"]["path"]
    path.write_text(path.read_text(encoding="utf-8").replace(shop.as_posix(), moved.as_posix()), encoding="utf-8")
    assert lessons.name_of(moved) == "web-shop"      # a renamed folder keeps its list


def test_add_import_and_promote(shop, tmp_path):
    i = lessons.add(shop, "bugs", "Round money once", "Rounding with `round(line, 2)` and the sum again lost a cent per order.")
    assert i == "L2" and [e["id"] for e in lessons.entries(shop)] == ["L2", "L1"] and lessons.entries(shop)[0]["category"] == "bugs"
    with pytest.raises(SystemExit, match="L2 in web-shop says nearly the same"):
        lessons.add(shop, "bugs", "Round money only once", "Rounding with `round(line, 2)` and the sum lost a cent.")
    with pytest.raises(SystemExit, match="category must be"):
        lessons.add(shop, "misc", "Something else entirely", "It has five words here.")
    assert "L2" not in [e["id"] for e in lessons.entries(tmp_path / "phone")]
    lessons.add(tmp_path / "phone", "machine", "Close the emulator", "A second `emulator -port 5554` took the port of the first one.")
    lessons.set_import(shop, "phone")
    assert [e["id"] for e in lessons.entries(shop)] == ["L2", "L1", "L3"]
    with pytest.raises(SystemExit, match="no other project"):
        lessons.set_import(shop, "nowhere")
    lessons.set_import(shop, "phone", on=False)
    lessons.promote("L2")
    assert [(e["id"], e["project"]) for e in lessons.entries(tmp_path / "phone")] == [("L3", "phone"), ("L1", "common"), ("L2", "common")]
    assert memlint.repeated_ids(memlint.SHARED) == []


def test_a_lint_can_carry_its_own_check(shop):
    body = "It leaked once. **Pattern:** `*.py` `print\\(.*token`; bad `print(token)`; good `print(name)`"
    i = lessons.add(shop, "bugs", "Never print a token", body)
    f = shop / "app.py"
    f.write_text("print(token)\nprint(name)\n", encoding="utf-8")
    assert [x[0] for x in autolint.check_edit(f, "print(token)")] == [i] and autolint.check_edit(f, "print(name)") == []
    assert next(e for e in lessons.entries(shop) if e["id"] == i)["how"] == "its own pattern"
    with pytest.raises(SystemExit, match="must match its bad example"):
        lessons.add(shop, "bugs", "Another rule here", "It has a check. **Pattern:** `*.py` `abc`; bad `x`; good `y`")


def test_a_new_lint_names_the_code_it_is_about(shop):
    for vague in ("Always think about data quality before you use it.", "Settings such as `limit` should be handled with care."):
        with pytest.raises(SystemExit, match="too general to act on"):
            lessons.add(shop, "architecture", "Handle data with care", vague)


def test_findings_count_under_every_name_a_project_goes_by(shop):
    i = lessons.add(shop, "speed", "Page the order query", "One `orders.all()` took the page down at 80,000 rows.")
    path = lessons.lists()["web-shop"]["path"]
    path.write_text(path.read_text(encoding="utf-8").replace("Imports:", "Imports:\nAlso: shop, web"), encoding="utf-8")
    for repo in ("shop", (shop / "src").as_posix()):
        learn.finding(repo, "should", "read all orders", i, known={i})
    learn.finding("shop", "should", "something new", "new")
    learn.finding("phone", "should", "read all orders", i, known={i})
    seen = lessons.view(shop)
    assert seen["again"] == [{"found": 3, "known": 2}, {"found": 0, "known": 0}] and seen["lints"][0]["again"]


def claim(shop):
    tg.main([str(shop / "tasks.json"), "claim", "stream-order-export", "a"])
    return tg.load(shop / "tasks.json")["stream-order-export"]


def test_a_complex_task_answers_the_lints_it_was_shown(shop, capsys):
    i = lessons.add(shop, "speed", "Stream a large export", "Building `rows = list(orders)` for the export in memory timed out.")
    assert list(claim(shop)["asked"]) == [i] and "Stream a large export" in capsys.readouterr().out
    done = [str(shop / "tasks.json"), "done", "stream-order-export", "a"]
    for n in range(4):
        (shop / f"part{n}.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(SystemExit, match=f"changed 4 code files(.|\n)*answer stream-order-export {i}"):
        tg.main(done)
    for bad in ("handled", "part0.py:9", "n/a: no"):
        with pytest.raises(SystemExit):
            tg.main([str(shop / "tasks.json"), "answer", "stream-order-export", i, bad])
    tg.main([str(shop / "tasks.json"), "answer", "stream-order-export", i, "part0.py:1 yields rows"])
    tg.main(done)
    assert tg.load(shop / "tasks.json")["stream-order-export"]["status"] == "done"


def test_a_small_task_is_not_asked(shop):
    lessons.add(shop, "speed", "Stream a large export", "Building `rows = list(orders)` for the export in memory timed out.")
    claim(shop)
    (shop / "one.py").write_text("x = 1\n", encoding="utf-8")
    tg.main([str(shop / "tasks.json"), "done", "stream-order-export", "a"])


def test_only_a_lint_marked_so_blocks_done_and_a_false_alarm_lifts_it(shop):
    check = "**Pattern:** `*.py` `eval\\(`; bad `eval(x)`; good `int(x)`"
    lessons.add(shop, "bugs", "Avoid eval on input", f"A coupon field ran code. {check}")
    claim(shop)
    (shop / "one.py").write_text("eval(x)\n", encoding="utf-8")
    task = tg.load(shop / "tasks.json")["stream-order-export"]
    assert lessons.not_ready(shop, "stream-order-export", task, shop) == []
    path = lessons.lists()["web-shop"]["path"]
    path.write_text(path.read_text(encoding="utf-8").replace("ran code.", "ran code. Blocks done."), encoding="utf-8")
    assert "Avoid eval on input" in lessons.not_ready(shop, "stream-order-export", task, shop)[0]
    learn.false_alarm("L2", "the input is ours")
    assert lessons.not_ready(shop, "stream-order-export", task, shop) == []


def test_a_lint_missed_here_ranks_higher_and_similar_tasks_are_shown(shop):
    for title in ("Stream the export rows", "Page the export query"):
        lessons.add(shop, "speed", title, "The order export timed out in `export.write(rows)` on large files.")
    first, second = (e["id"] for e in lessons.rank(shop, [], "order export timing"))
    learn.finding("web-shop", "should", "built it in memory again", second, known={second})
    assert lessons.rank(shop, [], "order export timing")[0]["id"] == second != first
    tasks = {"a-b": {"what": "stream the invoice export for large files", "status": "done", "minutes": 40, "tries": 3},
             "c-d": {"what": "stream the order export for large files"}}
    assert lessons.alike(tasks, "c-d") == ["a-b (40 min, its check failed 2 time(s) first): stream the invoice export for large files"]
