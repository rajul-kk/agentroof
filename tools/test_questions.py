"""Tests for questions to the owner, and for agents' own tasks and ambitions (questions.py, ambitions.py, taskgraph.py)."""
import json

import ambitions
import pytest
import questions
import stackconfig
import taskgraph as tg


@pytest.fixture
def tasks(tmp_path, monkeypatch):
    for k in ("CLAUDECODE", "T3CODE_THREAD_ID"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setitem(stackconfig.CFG, "agent_env_markers", ["TEST_AGENT"])
    path = tmp_path / "tasks.json"
    tg.add(path, "pick-a-chart", "choose how the results are drawn")
    return path


def run(path, *argv):
    tg.main([str(path), *argv])


@pytest.mark.parametrize("argv, why", [
    (("Which chart do we use?",), "say what you need"),
    (("choose", "Which", "chart", "do", "we", "use?"), "2 to 4 answers"),
    (("choose", "Which", "chart", "do", "we", "use?", "--options", "Bar | Line"), "recommend"),
    (("choose", "Which", "chart", "do", "we", "use?", "--options", "Bar | Line", "--pick", "Pie: it is very round"), "starting with one of Bar, Line"),
    (("approve", "May I delete the old runs?", "--pick", "yes"), "recommend"),
    (("approve", "Pay for the large run?", "--pick", "yes: nothing else settles it"), "as a number"),
    (("do", "Name?"), "4 to 30 words"),
])
def test_a_question_says_what_it_needs_and_what_is_recommended(tasks, argv, why):
    with pytest.raises(SystemExit, match=why):
        run(tasks, "ask", "pick-a-chart", *argv)
    assert "decision" not in tg.load(tasks)["pick-a-chart"]


def test_an_answer_hands_the_task_back_and_the_next_claim_shows_it(tasks, capsys):
    run(tasks, "add", "draw-the-results", "draw the results as decided", "--after", "pick-a-chart")
    run(tasks, "ask", "pick-a-chart", "choose", "Which chart do we use?", "--options", "Bar | Line", "--pick", "Line: it shows the trend")
    t = tg.load(tasks)["pick-a-chart"]
    assert questions.for_owner(t) and questions.kind(t) == "choose" and t["ask"]["pick"] == "Line"
    tasks.with_name("decisions.md").write_text(questions.HEAD, encoding="utf-8")
    run(tasks, "decide", "pick-a-chart", "Bar", "please")
    t = tg.load(tasks)["pick-a-chart"]
    assert not questions.for_owner(t) and t["status"] == "todo" and "ask" not in t
    assert "| D1 |" in (book := tasks.with_name("decisions.md").read_text(encoding="utf-8")) and "Bar please" in book
    tg.finish(tasks, "pick-a-chart", "done")
    run(tasks, "claim", "draw-the-results", "x:1")
    assert "and said on" in capsys.readouterr().out
    run(tasks, "add", "write-the-caption", "write the line under it")
    with pytest.raises(SystemExit, match="asks the owner nothing"):
        run(tasks, "decide", "write-the-caption", "yes")


def test_a_thing_the_owner_does_themselves_is_done_by_their_answer(tasks):
    tg.edit_doc(tasks, lambda doc: doc["tasks"]["pick-a-chart"].update(owner="owner"))
    run(tasks, "ask", "pick-a-chart", "do", "Sign the agreement on the project's page")
    run(tasks, "decide", "pick-a-chart", "signed")
    assert tg.load(tasks)["pick-a-chart"]["status"] == "done"


def test_a_task_is_added_with_its_ambition_order_and_check(tasks, capsys):
    run(tasks, "goal", "make the results easy to read")
    assert "needs no approval" in capsys.readouterr().out
    run(tasks, "add", "draw-the-results", "draw them as a chart", "--for", "a1", "--after", "pick-a-chart", "--check", "python -c pass")
    t = tg.load(tasks)["draw-the-results"]
    assert (t["what"], t["serves"], t["deps"], t["verify"]) == ("draw them as a chart", ["a1"], ["pick-a-chart"], "python -c pass")
    with pytest.raises(SystemExit, match="unknown dep"):
        run(tasks, "add", "write-the-caption", "write the line under it", "--after", "nope")
    with pytest.raises(SystemExit, match="cycle"):
        run(tasks, "after", "pick-a-chart", "draw-the-results")
    assert set(tg.load(tasks)) == {"pick-a-chart", "draw-the-results"} and tg.load(tasks)["pick-a-chart"]["deps"] == []
    run(tasks, "add", "write-the-caption", "write the line under it")
    assert "serves no ambition" in capsys.readouterr().out


def test_an_agent_adds_an_ambition_only_when_the_owner_wants_it(tasks, monkeypatch, capsys):
    monkeypatch.setenv("TEST_AGENT", "1")
    with pytest.raises(SystemExit, match="the owner's"):
        run(tasks, "ambition", "new", "medium", "win", "a", "prize")
    run(tasks, "ambition", "new", "medium", "win", "a", "prize", "--asked", "yes add that one")
    assert tg.load_doc(tasks)["ambitions"]["a1"]["asked"] == "yes add that one"
    monkeypatch.setitem(stackconfig.CFG, "settings", {"agent_ambitions": True})
    run(tasks, "ambition", "new", "low", "a second one")
    run(tasks, "ambition", "a1", "high")
    assert {a: v["confidence"] for a, v in tg.load_doc(tasks)["ambitions"].items()} == {"a1": "high", "a2": "low"}
    assert capsys.readouterr().out.split() == ["a1", "a2", "a1"]
    with pytest.raises(SystemExit, match="numbers it"):
        run(tasks, "ambition", "prize", "low", "a named one")


def test_an_ambition_closes_on_evidence_and_opens_again_with_a_new_task(tasks):
    run(tasks, "ambition", "new", "medium", "easy to read")
    with pytest.raises(SystemExit, match="no tasks"):
        run(tasks, "met", "a1", "everyone can read it now")
    run(tasks, "serve", "pick-a-chart", "a1")
    with pytest.raises(SystemExit, match="0 of its 1"):
        run(tasks, "met", "a1", "everyone can read it now")
    run(tasks, "done", "pick-a-chart")
    with pytest.raises(SystemExit, match="what shows it"):
        run(tasks, "met", "a1", "done")
    run(tasks, "met", "a1", "three people read it unaided")
    state = lambda: ambitions.view(tg.load_doc(tasks))["a1"]["state"]  # noqa: E731
    assert state() == "met"
    run(tasks, "add", "fix-the-legend", "make the legend larger again", "--for", "a1")
    assert state() == "in-progress"


def test_named_ambitions_get_the_next_numbers_and_their_old_names_still_work(tasks):
    doc = tg.load_doc(tasks)
    doc["ambitions"] = {"speed": {"what": "fast", "confidence": "high"}, "a2": {"what": "old", "confidence": "low"},
                        "goal1": {"what": "g", "done_when": "d", "confidence": "low", "under": "speed"}}
    doc["tasks"]["a7-wider-sweep"] = {"what": "named after a number", "deps": [], "status": "todo", "serves": ["speed"]}
    tasks.write_text(json.dumps(doc), encoding="utf-8")
    run(tasks, "number")
    doc = tg.load_doc(tasks)
    assert set(doc["ambitions"]) == {"a2", "a8", "goal1"} and doc["ambitions"]["a8"]["was"] == "speed"
    assert doc["ambitions"]["goal1"]["under"] == "a8" and doc["tasks"]["a7-wider-sweep"]["serves"] == ["a8"]
    run(tasks, "serve", "pick-a-chart", "speed")
    assert tg.load(tasks)["pick-a-chart"]["serves"] == ["a8"]


def test_a_question_asked_with_an_old_kind_still_shows_as_one_of_the_four(tasks):
    run(tasks, "ask", "pick-a-chart", "publish", "Put the chart on the public page?", "--pick", "yes: the numbers are checked")
    assert tg.load(tasks)["pick-a-chart"]["ask"]["kind"] == "approve"
    assert questions.kind({"ask": {"kind": "spend"}}) == "approve" and questions.kind({"ask": {"kind": "tell"}}) == "do" and len(questions.KINDS) == 4
