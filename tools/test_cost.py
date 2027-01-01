"""Tests for what a task cost in tokens (cost.py) and where it is kept (taskgraph.py)."""
import json
from datetime import datetime, timedelta, timezone

import cost
import eventlog
import pytest
import stackconfig
import taskgraph

SID = "0123abcd-1111-2222-3333-444455556666"
START = datetime(2026, 1, 1, 9, tzinfo=timezone.utc)
MILLION = {"output_tokens": 1_000_000}    # $20 on Opus 5.6


def reply(mid, minute, usage=MILLION, model="claude-opus-5-6"):
    when = (START + timedelta(minutes=minute)).isoformat().replace("+00:00", ".000Z")
    return json.dumps({"type": "assistant", "timestamp": when, "message": {"id": mid, "model": model, "usage": usage}}) + "\n"


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setitem(stackconfig.CFG, "account_dirs", [str(tmp_path)])
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "events.jsonl")
    f = tmp_path / "projects" / "p" / f"{SID}.jsonl"
    f.parent.mkdir(parents=True)
    return f


def test_a_reply_is_priced_by_its_model_its_cache_and_its_speed():
    usage = {"input_tokens": 1e6, "cache_creation_input_tokens": 2e6, "cache_read_input_tokens": 1e6, "output_tokens": 1e6,
             "cache_creation": {"ephemeral_1h_input_tokens": 1e6, "ephemeral_5m_input_tokens": 1e6}}
    assert cost.dollars("claude-opus-5-6", usage) == pytest.approx(4 + 5 + 8 + .2 + 20)
    assert cost.dollars("claude-opus-5-6", {**usage, "speed": "fast"}) == pytest.approx(2 * 37.2)
    assert cost.dollars("claude-opus-4-8", usage) == pytest.approx(5 + 6.25 + 10 + .5 + 25)
    assert cost.dollars("claude-haiku-5-5", {"input_tokens": 1e5}) == pytest.approx(.01)
    assert cost.dollars("claude-haiku-5-5", {"input_tokens": 2e5}) == pytest.approx(.1)
    assert cost.dollars("<synthetic>", usage) == 0


def test_a_task_keeps_what_its_claims_cost_and_shares_it_with_tasks_held_meanwhile(session, tmp_path):
    graph = tmp_path / "tasks.json"
    graph.write_text(json.dumps({"tasks": {"a": {"what": "x"}, "b": {"what": "y"}}}), encoding="utf-8")
    where, log = graph.resolve().as_posix(), []

    def event(name, tid, minute):
        log.append({"t": (START + timedelta(minutes=minute)).astimezone().replace(tzinfo=None).isoformat(), "job": "taskgraph", "event": name,
                    "task": tid, "agent": SID, "tasks": where, "until": (START + timedelta(hours=9)).isoformat()})
    event("claimed", "a", 0), event("claimed", "b", 20), event("done", "b", 40)
    eventlog.LOG.write_text("".join(json.dumps(e) + "\n" for e in log), encoding="utf-8")
    session.write_text(reply("early", -5) + reply("m1", 10, {"output_tokens": 5}) + reply("m1", 10) + reply("m2", 30) + reply("late", 90), encoding="utf-8")
    helper = session.with_suffix("") / "subagents" / "agent-1.jsonl"
    helper.parent.mkdir(parents=True)
    helper.write_text(reply("m3", 50), encoding="utf-8")
    taskgraph.claim(graph, "a", SID, at=START)
    taskgraph.finish(graph, "a", "todo", SID, at=START + timedelta(hours=1))
    assert taskgraph.load(graph)["a"]["cost"] == 20 + 10 + 20
    taskgraph.claim(graph, "a", SID, at=START + timedelta(hours=1))
    taskgraph.finish(graph, "a", "done", SID, at=START + timedelta(hours=2))
    assert taskgraph.load(graph)["a"]["cost"] == 70


def test_a_growing_transcript_is_read_on_from_where_it_stopped(session):
    cache = {}
    session.write_text(reply("m1", 1) + reply("m2", 2)[:40], encoding="utf-8")
    assert set(cost.replies(session, cache)) == {"m1"}
    session.write_text(reply("m1", 1) + reply("m2", 2) + "{broken \"usage\" \"assistant\"\n", encoding="utf-8")
    assert set(cost.replies(session, cache)) == {"m1", "m2"}


def test_an_agent_without_a_transcript_costs_nothing_known(session):
    until = (START + timedelta(hours=1)).isoformat()
    for agent in (SID, "codex:7", "*"):
        assert cost.spent("g", "a", {"agent": agent, "at": START.isoformat(), "until": until}) is None


def test_a_claim_that_ran_out_shares_nothing_after_its_end():
    t = START.astimezone().replace(tzinfo=None)
    log = [{"t": t.isoformat(), "job": "taskgraph", "event": "claimed", "task": "a", "agent": "x", "tasks": "g", "until": (START + timedelta(hours=1)).isoformat()},
           {"t": (t + timedelta(hours=5)).isoformat(), "job": "taskgraph", "event": "claimed", "task": "a", "agent": "y", "tasks": "g"}]
    assert cost.held("x", log) == [(START, START + timedelta(hours=1), "g", "a")]
