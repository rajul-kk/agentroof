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
    lessons.add(shop, "speed", "Read the export in pages", "It took the page down at 80,000 rows. Wrong: `orders.all()`. Right: `orders.page(n)`.")
    monkeypatch.chdir(tmp_path)
    moved = shop.rename(tmp_path / "store")
    path = lessons.lists()["web-shop"]["path"]
    path.write_text(path.read_text(encoding="utf-8").replace(shop.as_posix(), moved.as_posix()), encoding="utf-8")
    assert lessons.name_of(moved) == "web-shop"      # a renamed folder keeps its list


def test_add_import_and_promote(shop, tmp_path):
    i = lessons.add(shop, "bugs", "Round money once", "A cent per order was lost. Wrong: `sum(round(x, 2))`. Right: `round(sum(x), 2)`.")
    assert i == "L2" and [e["id"] for e in lessons.entries(shop)] == ["L2", "L1"] and lessons.entries(shop)[0]["category"] == "bugs"
    with pytest.raises(SystemExit, match="L2 in web-shop says nearly the same"):
        lessons.add(shop, "bugs", "Round money only once", "A cent was lost. Wrong: `sum(round(x, 2))`. Right: `round(sum(x), 2)`.")
    with pytest.raises(SystemExit, match="category must be"):
        lessons.add(shop, "misc", "Something else entirely", "It has five words here.")
    assert "L2" not in [e["id"] for e in lessons.entries(tmp_path / "phone")]
    lessons.add(tmp_path / "phone", "machine", "Close the emulator", "A second one took its port. Wrong: `emulator`. Right: `emulator -port 5556`.")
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
    i = lessons.add(shop, "speed", "Page the order query", "It took the page down at 80,000 rows. Wrong: `orders.all()`. Right: `orders.page(n)`.")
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
    i = lessons.add(shop, "speed", "Stream a large export", "The export timed out. Wrong: `rows = list(orders)`. Right: `yield from orders`.")
    assert list(claim(shop)["asked"]) == [i] and "Stream a large export" in capsys.readouterr().out
    done = [str(shop / "tasks.json"), "done", "stream-order-export", "a"]
    for n in range(4):
        (shop / f"part{n}.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(SystemExit, match=f"changed 4 code files(.|\n)*answer stream-order-export {i}"):
        tg.main(done)
    answer = [str(shop / "tasks.json"), "answer", "stream-order-export", i]
    (shop / "part1.py").write_text("# yield from orders\nyield from orders\ny = list(rows)\n", encoding="utf-8")
    (shop / "old.py").write_text("x = 1\n", encoding="utf-8")
    git(shop, "add", "old.py")
    for bad, why in (("handled", "a line that exists"), ("part0.py:9", "a line that exists"), ("part0.py:1", "shares nothing with the right way"),
                     ("part1.py:1 yields rows", "not code this task wrote"), ("tasks.json:1", "not code"), ("n/a: no", "it does apply(.|\n)*part1.py")):
        with pytest.raises(SystemExit, match=why):
            tg.main([*answer, bad])
    tg.main([*answer, "part1.py:2"])
    assert tg.load(shop / "tasks.json")["stream-order-export"]["asked"][i] == "part1.py:2 `yield from orders`"
    check = [str(shop / "tasks.json"), "checked", "stream-order-export"]
    with pytest.raises(SystemExit, match=f"another agent(.|\n)*part1.py:2(.|\n)*checked stream-order-export <its name> {i}=ok"):
        tg.main(done)
    with pytest.raises(SystemExit, match="wrote none of it"):
        tg.main([*check, "a", f"{i}=ok"])
    tg.main([*check, "b", f"{i}=wrong: line 3 still builds a list"])
    with pytest.raises(SystemExit, match="sent back: line 3 still builds a list .b."):
        tg.main(done)
    tg.main([*answer, "part1.py:2 and the list on line 3 is short"])
    tg.main([*check, "b", f"{i}=ok"])
    tg.main(done)
    assert tg.load(shop / "tasks.json")["stream-order-export"]["status"] == "done"


def test_a_second_agent_gets_a_folder_of_its_own(shop, capsys, monkeypatch):
    path = str(shop / "tasks.json")
    for t in ("fix-login-page", "write-price-list"):
        tg.add(path, t, "a small job for the shop next door")
    claim(shop)
    tg.main([path, "claim", "fix-login-page", "a"])
    assert "folder of its own" not in capsys.readouterr().out      # one agent may hold two tasks in one folder
    tg.main([path, "claim", "write-price-list", "b"])
    mine = shop.parent / "web shop-write-price-list"
    assert mine.as_posix() in capsys.readouterr().out and tg.load(path)["write-price-list"]["claim"]["where"] == mine.as_posix()
    (shop / "other.py").write_text("x = 1\n", encoding="utf-8")
    (mine / "prices.py").write_text("y = 1\n", encoding="utf-8")
    task = tg.load(path)["write-price-list"]
    assert [f.name for f in lessons.changed(tg.work_folder(task), task)] == ["prices.py"]
    tg.main([path, "verify", "write-price-list", "git ls-files -o --error-unmatch prices.py"])
    tg.main([path, "done", "write-price-list", "b"])
    monkeypatch.setitem(stackconfig.CFG, "settings", {"own_folder": False})
    tg.add(path, "count-the-stock", "a small job for the shop next door")
    tg.main([path, "claim", "count-the-stock", "c"])
    assert "folder of its own" not in capsys.readouterr().out


def test_tasks_sharing_a_folder_each_answer_for_their_own_files(shop, monkeypatch):
    path = str(shop / "tasks.json")
    lessons.add(shop, "speed", "Stream a large export", "The export timed out. Wrong: `rows = list(orders)`. Right: `yield from orders`.")
    tg.add(path, "write-price-list", "a small job for the shop next door")
    (shop / "kept.py").write_text("a = 1\n", encoding="utf-8")
    git(shop, "add", "kept.py")
    git(shop, "commit", "-qm", "kept")
    (shop / "kept.py").write_text("a = 1\nb = 2\n", encoding="utf-8")
    (shop / "earlier.py").write_text("x = 1\n", encoding="utf-8")
    before = lessons.git(shop, "status", "--porcelain")
    claim(shop)
    assert lessons.git(shop, "status", "--porcelain").replace(" M tasks.json\n", "") == before.replace(" M tasks.json\n", "")

    def mine(t="stream-order-export"):
        return {f.name: ls for f, ls in lessons.changed(shop, tg.load(path)[t]).items() if f.suffix == ".py"}
    assert mine() == {}    # what lay there before the claim is another task's
    (shop / "kept.py").write_text("a = 1\nb = 2\nc = 3\n", encoding="utf-8")
    (shop / "earlier.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
    assert mine() == {"kept.py": ["c = 3"], "earlier.py": ["y = 2"]}
    for refused in ("write-price-list", "stream-order-export"):    # not running, and itself
        with pytest.raises(SystemExit, match="not another task running"):
            tg.main([path, "theirs", "stream-order-export", refused, "kept.py"])
    tg.main([path, "claim", "write-price-list", "a"])
    with pytest.raises(SystemExit, match="would not be asked about kept.py"):
        tg.main([path, "theirs", "stream-order-export", "write-price-list", "kept.py"])
    (shop / "prices.py").write_text("p = 1\n", encoding="utf-8")
    assert "prices.py" in mine() and "prices.py" in mine("write-price-list")
    def left_asked(t="stream-order-export"):
        doc = tg.load(path)
        return "\n".join(lessons.not_ready(shop, t, doc[t], shop, doc))
    for n in range(4):
        (shop / f"my {n}.py").write_text("x = 1\n", encoding="utf-8")
    assert "changed 7 code files" in left_asked()
    give = [path, "theirs", "stream-order-export", "write-price-list", "prices.py", *(f"my {n}.py" for n in range(4))]
    tg.main(give)
    assert left_asked() == "" and "changed 5 code files" in left_asked("write-price-list")
    with pytest.raises(SystemExit, match="left prices.py to"):
        tg.main([path, "theirs", "write-price-list", "stream-order-export", "prices.py"])
    (shop / "prices.py").write_text("p = 2\n", encoding="utf-8")
    (shop / "my 0.py").unlink()
    (shop / "my 1.py").unlink()
    assert "write-price-list" in left_asked("write-price-list")      # below the limit, but it took files over
    (shop / "my 2.py").write_text("x = 2\n", encoding="utf-8")
    (shop / "kept.py").write_text("a = 1\n", encoding="utf-8")
    (shop / "one.py").write_text("x = 1\n", encoding="utf-8")
    assert "changed 5 code files" in left_asked()                     # changed again since: back with both
    tg.main([*give[:4], "prices.py", "my 2.py", "my 3.py"])
    assert left_asked() == ""
    doc = tg.load(path)
    doc["write-price-list"]["claim"]["until"] = "2020-01-01T00:00:00+00:00"
    tg.save(path, doc)
    with pytest.raises(SystemExit, match="not another task running"):
        tg.main([*give[:4], "prices.py"])
    tg.main([path, "drop", "write-price-list", "a"])
    assert "changed 6 code files" in left_asked()


@pytest.mark.parametrize("setting", ["diff.noprefix=true", "core.safecrlf=true", "core.quotePath=true"])
def test_every_kind_of_new_code_file_is_counted(shop, setting):
    claim(shop)
    for k, v in (setting.split("="), ("core.autocrlf", "true")):
        git(shop, "config", k, v)
    (shop / ".gitattributes").write_text("odd.py -diff\n", encoding="utf-8")
    names = {"my page.py": b"x = 1\n", "mixed.py": b"x = 1\r\ny = 2\n", "wide.ps1": "$x = 1\n".encode("utf-16"), "odd.py": b"x = 1\n", "caf\u00e9.py": b"x = 1\n"}
    for name, data in names.items():
        (shop / name).write_bytes(data)
    found = lessons.changed(shop, tg.load(shop / "tasks.json")["stream-order-export"])
    assert set(names) <= {f.name for f in found} and found[(shop / "my page.py")] == ["x = 1"]


def test_changes_that_cannot_be_read_stop_done(shop):
    claim(shop)
    (shop / "one.py").write_text("x = 1\n", encoding="utf-8")
    git(shop, "config", "filter.broken.clean", "exit 1")
    git(shop, "config", "filter.broken.required", "true")
    (shop / ".gitattributes").write_text("*.py filter=broken\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="can't tell what"):
        tg.main([str(shop / "tasks.json"), "done", "stream-order-export", "a"])


def test_a_small_task_is_not_asked(shop):
    lessons.add(shop, "speed", "Stream a large export", "The export timed out. Wrong: `rows = list(orders)`. Right: `yield from orders`.")
    claim(shop)
    (shop / "one.py").write_text("x = 1\n", encoding="utf-8")
    tg.main([str(shop / "tasks.json"), "done", "stream-order-export", "a"])


def test_only_a_lint_marked_so_blocks_done_and_a_false_alarm_lifts_it(shop):
    check = "**Pattern:** `*.py` `eval\\(`; bad `eval(x)`; good `int(x)`"
    lessons.add(shop, "bugs", "Avoid eval on input", f"A coupon field ran code. {check}")
    claim(shop)
    (shop / "one.py").write_text("eval(x)\n", encoding="utf-8")
    task = tg.load(shop / "tasks.json")["stream-order-export"]
    assert lessons.not_ready(shop, "stream-order-export", task, shop, {}) == []
    path = lessons.lists()["web-shop"]["path"]
    path.write_text(path.read_text(encoding="utf-8").replace("ran code.", "ran code. Blocks done."), encoding="utf-8")
    assert "Avoid eval on input" in lessons.not_ready(shop, "stream-order-export", task, shop, {})[0]
    learn.false_alarm("L2", "the input is ours")
    assert lessons.not_ready(shop, "stream-order-export", task, shop, {}) == []


def test_a_lint_missed_here_ranks_higher_and_similar_tasks_are_shown(shop):
    for title in ("Stream the export rows", "Page the export query"):
        lessons.add(shop, "speed", title, "The order export timed out on large files. Wrong: `export.write(rows)`. Right: `export.stream(rows)`.")
    first, second = (e["id"] for e in lessons.rank(shop, [], "order export timing"))
    learn.finding("web-shop", "should", "built it in memory again", second, known={second})
    assert lessons.rank(shop, [], "order export timing")[0]["id"] == second != first
    tasks = {"a-b": {"what": "stream the invoice export for large files", "status": "done", "minutes": 40, "tries": 3},
             "c-d": {"what": "stream the order export for large files"}}
    assert lessons.alike(tasks, "c-d") == ["a-b (40 min, its check failed 2 time(s) first): stream the invoice export for large files"]
