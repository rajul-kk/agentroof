"""Tests for the dashboard server (dashboard.py) and the MCP server that shows the same page (mcp_server.py)."""
import json
import os
import sqlite3
import subprocess
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import ambitions
import cost
import dashboard
import dashboard_state
import dashboard_views
import eventlog
import flags
import learn
import loop
import mcp_server
import onboard
import pytest
import questions
import resume
import stackconfig
import taskgraph


@pytest.fixture
def graph(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    proj.mkdir()
    path = proj / "tasks.json"
    claim = {"agent": "x:1", "until": "2999-01-01T00:00:00+00:00", "attempt": "claim-token"}
    path.write_text(json.dumps({"tasks": {
        "a": {"what": "do </script><b>x</b>", "status": "todo", "owner": "student"},
        "b": {"what": "after a", "deps": ["a"], "status": "todo"},
        "c": {"what": "held", "status": "todo", "claim": claim},
        "d": {"what": "free", "status": "todo"},
        "e": {"what": "old", "status": "done"}}, "ambitions": {}}), encoding="utf-8")
    (proj / "handoff.md").write_text("Owner: pick option A\nBody line\n", encoding="utf-8")
    (proj / "context.md").write_text("- line 1\n- line 2\n", encoding="utf-8")
    cfg_path = tmp_path / ".devstack.json"
    cfg_path.write_text(json.dumps({
        "tasks": str(path), "modules": [], "orchestration": [],
        "resume_env": {"SECRET_TOKEN": "top-secret-value"}, "notify": ["/usr/bin/notify", "--token=super-secret"],
    }), encoding="utf-8")
    monkeypatch.setenv("DEVSTACK_CONFIG", str(cfg_path))
    for k, v in stackconfig.load(cfg_path).items():    # in place: modules hold `from stackconfig import CFG`
        monkeypatch.setitem(stackconfig.CFG, k, v)
    monkeypatch.setattr(resume, "graphs", lambda now=None: [path])
    monkeypatch.setattr(resume, "transcripts", lambda prefix="": [])
    monkeypatch.setattr(loop, "TASKS", str(path))
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "events.jsonl")
    monkeypatch.setattr(dashboard_state, "t3_threads", lambda: {"env": "E", "threads": {
        "1": {"id": "T1", "title": "holder"}, "zz": {"id": "T2", "title": "other"}}})
    monkeypatch.setattr(dashboard_state, "t3_runs", dict)
    return path


TOKEN = "test-token"


@contextmanager
def serving(graph):
    server = dashboard.Server(("127.0.0.1", 0), dashboard.make_handler(dashboard.State(str(graph), scan_code=False), TOKEN))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.fixture
def get(graph):
    with serving(graph) as port:
        def request(path, method="GET", headers=None, body=None):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers=headers or {},
                                         data=None if body is None else json.dumps(body).encode())
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, r.headers, r.read().decode("utf-8")
            except urllib.error.HTTPError as exc:
                return exc.code, exc.headers, exc.read().decode("utf-8")
        request.origin = f"http://127.0.0.1:{port}"
        yield request


def test_dashboard_snapshot_has_no_secrets_or_side_effects(graph, get):
    learn_before = learn.LOG.read_text(encoding="utf-8") if learn.LOG.exists() else None
    code, headers, raw = get("/api/snapshot")
    assert code == 200 and headers["X-Content-Type-Options"] == "nosniff" and "Content-Security-Policy" in headers
    assert not [s for s in ("top-secret-value", "super-secret", "claim-token") if s in raw]
    snap = json.loads(raw)
    project = next(p for p in snap["projects"] if p["path"] == graph.parent.resolve().as_posix())
    assert {k: t["state"] for k, t in project["tasks"].items()} == {
        "a": "you", "b": "waiting", "c": "running", "d": "ready", "e": "done"}
    assert "pick option A" in snap["inbox"]["decisions"][0]["text"]
    assert snap["t3"] == {"env": "E", "threads": {"1": {"id": "T1", "title": "holder"}}}
    assert snap["threads"] == [] and "t3_runs" not in snap
    assert project["stuck"] == []
    assert {"Question from proj: pick option A", "proj: a is waiting for you"} <= {
        a["text"] for a in snap["alerts"]}
    assert (learn.LOG.read_text(encoding="utf-8") if learn.LOG.exists() else None) == learn_before


def test_dashboard_shows_task_edits_at_once_and_unchanged_data_as_304(graph, get):
    tag = {"If-None-Match": get("/api/snapshot")[1]["ETag"]}
    assert get("/api/snapshot", headers=tag)[0] == 304
    graph.write_text(graph.read_text(encoding="utf-8").replace('"free"', '"renamed"'), encoding="utf-8")
    code, _, raw = get("/api/snapshot", headers=tag)
    assert code == 200 and "renamed" in raw


def test_dashboard_page_inlines_the_snapshot_safely(get):
    assert 'id="boot">null</script>' in get("/")[2] and f'content="{TOKEN}"' in get("/")[2]
    get("/api/snapshot")
    body = get("/")[2]
    assert r"do \u003c/script>" in body and "do </script>" not in body


def test_dashboard_refuses_requests_outside_its_read_only_local_boundary(graph, get):
    project = graph.parent.resolve().as_posix()
    assert json.loads(get(f"/api/notes?project={project}")[2])["log"] == ["- line 1", "- line 2"]
    assert get("/api/notes?project=../../etc")[0] == 400
    assert get("/api/notes")[0] == 400
    assert get("/api/snapshot", method="POST")[0] == 405
    assert get("/api/snapshot", headers={"Host": "evil.example:8765"})[0] == 403
    assert get("/nope")[0] == 404


def test_dashboard_manifest_names_an_icon_it_serves(get):
    manifest = json.loads(get("/manifest.webmanifest")[2])
    code, headers, _ = get(manifest["icons"][0]["src"])
    assert code == 200 and headers["Content-Type"] == manifest["icons"][0]["type"]


def test_dashboard_once_prints_one_json_snapshot(graph, capsys):
    assert dashboard.main(["--once", "--tasks", str(graph)]) == 0
    assert {"projects", "inbox", "ps", "machine"} <= set(json.loads(capsys.readouterr().out))


def test_dashboard_second_start_reuses_the_running_server(graph, capsys):
    with serving(graph) as port:
        assert dashboard.main(["--no-open", "--port", str(port)]) == 0
    assert "already running" in capsys.readouterr().out


def test_dashboard_app_server_stops_when_its_window_is_gone(graph, monkeypatch):
    monkeypatch.setattr(dashboard, "IDLE_CHECK_S", 0.01)
    server = dashboard.Server(("127.0.0.1", 0), dashboard.make_handler(None))
    threading.Thread(target=server.stop_when_idle, daemon=True).start()
    server.serve_forever()
    server.server_close()
    assert server.idle_checks == dashboard.IDLE_CHECKS


def test_dashboard_gives_a_goal_its_finish_line_and_its_ambition(graph):
    import taskgraph
    taskgraph.edit_doc(graph, ambitions.set_ambition, "a1", "high", "long term")
    taskgraph.set_goal(graph, "Goal: g. Done when: it is fast. Limits: none of it paid. Under: a1")
    taskgraph.edit_doc(graph, ambitions.serve, "d", "a2")
    taskgraph.approve(graph, "a2", "yes, go")
    seen = dashboard_views.project_view(graph.parent)["ambitions"]
    assert seen["a2"] == {"what": "g", "confidence": "medium", "state": "in-progress", "goals": ["d", "a2-ok", "a2-check"],
                             "done_when": "it is fast", "limits": "none of it paid", "under": "a1", "yes": "yes, go", "evidence": None}
    assert seen["a1"]["goals"] == seen["a2"]["goals"] and seen["a1"]["done_when"] is None


def test_dashboard_keeps_what_the_owner_put_off_apart_from_what_needs_them(graph):
    import taskgraph
    taskgraph.edit_doc(graph, questions.ask, "a", "choose", "Ship it on Monday or wait?", "Monday | Wait", "Monday: the tests are green")
    seen = dashboard_views.project_view(graph.parent)["tasks"]["a"]
    assert (seen["state"], seen["decision"]) == ("you", "Ship it on Monday or wait?")
    taskgraph.edit_doc(graph, questions.later, "a", "after the exams")
    seen = dashboard_views.project_view(graph.parent)["tasks"]["a"]
    assert (seen["state"], seen["later"]) == ("later", {"why": "after the exams", "until": None})


def test_sharing_gives_each_job_its_project_and_leaves_the_rest_to_programs(tmp_path):
    proj, inner = tmp_path / "proj", tmp_path / "proj" / "sub"
    events = [{"job": "fit", "event": "queued", "dir": str(inner)}, {"job": "old", "event": "queued"}]
    holders = [{"job": j, "pid": pid, "cls": "light", "ram_gb": 2.0} for j, pid in (("fit", 10), ("old", 20))]
    rows = [(10, 1, "python.exe", 0.1), (11, 10, "python.exe", 1.0), (12, 11, "git.exe", 0.4), (20, 1, "python.exe", 0.3),
            (30, 1, "python.exe", 0.6)]
    seen = dashboard_views.sharing(events, holders, [proj.as_posix(), tmp_path.as_posix()], rows)
    assert [(j["job"], j["project"], j["reserved_gb"], j["used_gb"]) for j in seen["jobs"]] == [
        ("fit", proj.as_posix(), 2.0, 1.5), ("old", "", 2.0, 0.3)]
    assert seen["programs"] == [{"name": "python", "count": 1, "gb": 0.6}]
    assert dashboard_views.sharing(events, holders, [], []) is None     # not "0 GB"


def test_folder_gb_adds_up_files_below_it(tmp_path):
    (tmp_path / "a").mkdir()
    with open(tmp_path / "a" / "big", "wb") as f:
        f.truncate(2 ** 30)
    assert dashboard_views.folder_gb(tmp_path) == 1.0 and dashboard_views.folder_gb(tmp_path / "none") == 0


def test_dashboard_malformed_tasks_is_an_error_on_that_project(tmp_path):
    (tmp_path / "tasks.json").write_text("{not json", encoding="utf-8")
    view = dashboard_views.project_view(tmp_path)
    assert "error" in view and view["tasks"] == {}


def test_questions_show_for_projects_without_tasks_or_not_opted_in(graph, monkeypatch):
    empty = graph.parent.with_name("empty") / "tasks.json"
    empty.parent.mkdir()
    empty.write_text('{"tasks": {}, "ambitions": {}}', encoding="utf-8")
    empty.with_name("handoff.md").write_text("Owner: which venue\n", encoding="utf-8")
    monkeypatch.setattr(resume, "graphs", lambda now=None: [graph, empty])
    state = dashboard.State(str(graph))
    for modules, opted in (([], []), (["orchestration-ext"], [str(empty.parent)])):
        monkeypatch.setitem(stackconfig.CFG, "modules", modules)
        monkeypatch.setitem(stackconfig.CFG, "orchestration", opted)
        asked = [d["text"] for d in state.snapshot(refresh=True)["inbox"]["decisions"]]
        assert any("which venue" in t for t in asked) and any("pick option A" in t for t in asked), modules


def test_mcp_server_shows_the_page_and_tells_the_model_little(graph):
    ask = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
           {"method": "notifications/initialized"},
           {"id": 2, "method": "tools/list"},
           {"id": 3, "method": "tools/call", "params": {"name": "devloop_dashboard", "arguments": {}}},
           {"id": 4, "method": "resources/read", "params": {"uri": mcp_server.URI}},
           {"id": 5, "method": "resources/read", "params": {"uri": "file:///etc/passwd"}},
           {"id": 6, "method": "tools/call", "params": {"name": "other"}}]
    out = []
    mcp_server.serve(dashboard.State(str(graph)), ["not json\n", "\n", *(json.dumps(m) + "\n" for m in ask)], out.append)
    assert out[0]["error"]["code"] == -32700
    got = {m["id"]: m for m in out[1:]}
    assert sorted(got) == [1, 2, 3, 4, 5, 6]
    assert got[1]["result"]["protocolVersion"] == "2025-11-25"
    assert got[2]["result"]["tools"][0]["_meta"]["ui"]["resourceUri"] == mcp_server.URI
    text = got[3]["result"]["content"][0]["text"]
    assert "proj: needs the user: a; running: c; ready: d" in text and len(text) < 500
    page = got[4]["result"]["contents"][0]
    assert page["mimeType"] == mcp_server.MIME and 'id="boot">{' in page["text"] and 'devloop-token" content=""' in page["text"]
    assert "error" in got[5] and "error" in got[6]


def post(get, path, body, **headers):
    """A POST as the served page sends it; keyword headers override."""
    sent = {"Content-Type": "application/json", "X-Devloop-Token": TOKEN, "Origin": get.origin,
            **{k.replace("_", "-"): v for k, v in headers.items()}}
    return get(path, "POST", {k: v for k, v in sent.items() if v is not None}, body)


def test_dashboard_answer_records_a_decision_and_clears_the_question(graph, get):
    project, ask = graph.parent.resolve().as_posix(), {"question": "pick option A", "answer": "A | because cheap"}
    for bad in ({"X_Devloop_Token": None}, {"X_Devloop_Token": "wrong"}, {"Origin": "http://evil.example"},
                {"Content_Type": "text/plain"}):
        assert post(get, "/api/answer", {"project": project, **ask}, **bad)[0] == 403
    assert not (graph.parent / "decisions.md").exists()
    assert post(get, "/api/answer", {"project": "../../etc", **ask})[0] == 400
    assert post(get, "/api/answer", {"project": project, "question": "pick option A", "answer": " "})[0] == 400
    code, _, raw = post(get, "/api/answer", {"project": project, **ask})
    assert code == 200 and json.loads(raw) == {"decision": "D1"}
    rows = (graph.parent / "decisions.md").read_text(encoding="utf-8").splitlines()
    assert rows[0] == "# Decisions" and rows[-1].startswith("| D1 |") and "A \\| because cheap" in rows[-1]
    assert (graph.parent / "handoff.md").read_text(encoding="utf-8") == "Body line\n"
    assert post(get, "/api/answer", {"project": project, **ask})[0] == 409
    assert json.loads(get("/api/snapshot")[2])["inbox"]["decisions"] == []
    assert get("/api/answer", "PUT")[0] == 405


def test_dashboard_answers_a_task_and_takes_a_new_ambition(graph, get):
    project = graph.parent.resolve().as_posix()
    taskgraph.edit_doc(graph, questions.ask, "d", "approve", "Run it again for 12 dollars?", "", "no: one run settles it")
    seen = json.loads(get("/api/snapshot")[2])
    proj = next(p for p in seen["projects"] if "d" in p["tasks"])
    assert proj["tasks"]["d"]["ask"] == {"kind": "approve", "options": [], "pick": "no", "why": "one run settles it"}
    assert seen["kinds"]["approve"] == "Approve" and any("a waits on the owner" in x for x in proj["upkeep"])
    assert post(get, "/api/decide", {"project": project, "task": "d", "answer": "no"})[0] == 200
    d = taskgraph.load(graph)["d"]
    assert (d["status"], d.get("owner"), d["answers"][0]["said"]) == ("todo", None, "no")
    assert post(get, "/api/decide", {"project": project, "task": "d", "answer": "no"})[0] == 409
    assert json.loads(post(get, "/api/ambition", {"project": project, "text": "make it feel instant"})[2]) == {"id": "a1"}
    assert post(get, "/api/ambition", {"project": project, "text": " "})[0] == 400
    taskgraph.set_goal(graph, "Goal: g. Done when: d.")
    taskgraph.edit_doc(graph, ambitions.serve, "d", "a2")
    assert post(get, "/api/decide", {"project": project, "task": "a2-ok", "answer": "not like this"})[0] == 400
    assert post(get, "/api/decide", {"project": project, "task": "a2-ok", "answer": "Yes"})[0] == 200
    assert taskgraph.load(graph)["a2-ok"]["status"] == "done"


def test_dashboard_draws_the_import_graph_on_request(graph, get):
    project = graph.parent.resolve().as_posix()
    subprocess.run(["git", "init", "-q", project], check=True)
    (graph.parent / "a.py").write_text("import b\n")
    (graph.parent / "b.py").write_text("")
    got = json.loads(get(f"/api/graph?project={project}&at=a.py&against=")[2])
    assert got["links"] == [{"from": "a.py", "to": "b.py", "kind": "same", "n": 1}] and got["places"] == ["a.py", "b.py"]
    assert get(f"/api/graph?project={project}&against=nope")[0] == 400 and get("/api/graph?project=/etc")[0] == 400
    assert ".graph rect" in get("/")[2]
    assert "script-src 'self'" in get("/")[1]["Content-Security-Policy"]
    for name in ("graph.js", "elk.bundled.js"):
        code, headers, body = get("/" + name)
        assert code == 200 and headers["Content-Type"].startswith("text/javascript") and "ELK" in body


def test_dashboard_quiet_switch_turns_every_alert_off_and_on(get):
    assert post(get, "/api/quiet", {"on": True})[0] == 200
    assert flags.get("quiet") and json.loads(get("/api/snapshot")[2])["quiet"] is True
    assert post(get, "/api/quiet", {"on": False})[0] == 200
    assert flags.get("quiet") is None and json.loads(get("/api/snapshot")[2])["quiet"] is False
    assert post(get, "/api/quiet", {"on": True}, X_Devloop_Token=None)[0] == 403 and flags.get("quiet") is None


def test_dashboard_trail_gathers_events_decisions_and_log_lines(graph, get):
    project = graph.parent.resolve().as_posix()
    (graph.parent / "decisions.md").write_text("| D1 | x | owner | do d first | | | - |\n| D2 | about dd |\n",
                                                encoding="utf-8")
    (graph.parent / "context.md").write_text("- started d\n- odd line\n", encoding="utf-8")
    eventlog.emit("taskgraph", "claimed", task="d", tasks=str(graph))
    eventlog.emit("D-run", "end", rc=0)
    eventlog.emit("dd", "end", rc=0)
    t = json.loads(get(f"/api/trail?project={project}&task=d")[2])
    assert [e["job"] for e in t["events"]] == ["taskgraph", "D-run"]
    assert t["decisions"] == ["| D1 | x | owner | do d first | | | - |"] and t["log"] == ["- started d"]
    assert get(f"/api/trail?project={project}&task=nope")[0] == 400


def test_answer_rows_stay_inside_the_decisions_table(graph):
    state, dec = dashboard.State(str(graph)), graph.parent / "decisions.md"
    project = graph.parent.resolve().as_posix()
    dec.write_text(questions.HEAD + "| D4 | x | y | z | w | v | - |\n\n## Notes\nkeep me\n", encoding="utf-8")
    assert state.answer(project, "pick option A", "B") == {"decision": "D5"}
    lines = dec.read_text(encoding="utf-8").splitlines()
    assert lines[4].startswith("| D4 |") and lines[5].startswith("| D5 |") and lines[-2:] == ["## Notes", "keep me"]
    dec.write_text("Some notes\n", encoding="utf-8")
    (graph.parent / "handoff.md").write_text("Owner: pick option A\n", encoding="utf-8")
    state.answer(project, "pick option A", "C")
    assert dec.read_text(encoding="utf-8").splitlines()[0] == "Some notes"
    assert dec.read_text(encoding="utf-8").splitlines()[-1].startswith("| D1 |")


def test_commits_match_the_task_id_as_a_whole_word(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)
    git("init", "-q")
    for msg in ("feat: a1 first", "feat: a10 other", "fix(a1): second"):
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", msg)
    assert sorted(c["subject"] for c in dashboard_views.commits(tmp_path, "a1")) == ["feat: a1 first", "fix(a1): second"]


def test_code_health_rescans_only_on_change_and_lists_untangle_passes(tmp_path, monkeypatch):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                       capture_output=True)
    git("init", "-q")
    (tmp_path / "a.py").write_text("import b\n")
    (tmp_path / "b.py").write_text("X = 1\n")
    git("add", ".")
    git("commit", "-qm", "init")
    real, scans = dashboard_views.codegraph.analyse_at, []
    monkeypatch.setattr(dashboard_views.codegraph, "analyse_at", lambda r, ref=None: scans.append(ref) or real(r, ref))
    monkeypatch.setattr(dashboard_views.receipts, "LOG", tmp_path / "receipts.jsonl")
    cache = {}
    first = dashboard_views.code_health(tmp_path, cache, [])
    assert [f["notes"] for f in first["look"]] == [["does not say what it is for"]] * 2
    assert first["now"]["files"] == 2 and first["now"]["edges"] == 1 and first["passes"] == []
    assert dashboard_views.code_health(tmp_path, cache, []) == first and scans == [None]
    (tmp_path / "b.py").write_text("import a\n")                    # a <-> b: a cycle at startup
    assert dashboard_views.code_health(tmp_path, cache, [])["now"]["eager_cycles"] == 1 and scans == [None, None]
    monkeypatch.setattr(dashboard_views.codegraph, "analyse_at", real)
    dashboard_views.receipts.record("untangle", tmp_path, ["b.py"], log=dashboard_views.receipts.LOG)
    slow = {"before": 1.0, "after": 0.5, "change": -0.5, "noise": 0.1}
    eventlog.emit("bench", "faster", name="load", repo=str(tmp_path.resolve()), against="HEAD", seconds=slow, peak_gb=None)
    [s] = dashboard_views.code_health(tmp_path, cache, eventlog.tail(0))["speed"]
    assert (s["name"], s["verdict"], s["seconds"]) == ("load", "faster", slow)
    [p] = dashboard_views.code_health(tmp_path, cache, [])["passes"]
    assert (p["before"]["eager_cycles"], p["after"]["eager_cycles"]) == (0, 1)
    assert "not a git repository" in dashboard_views.code_health(tmp_path / "missing", cache, [])["none"]
    subprocess.run(["git", "init", "-q", str(tmp_path / "fresh")], check=True)
    assert dashboard_views.code_health(tmp_path / "fresh", cache, [])["none"] == "This repository has no commit yet."


def test_a_project_shows_its_configured_name_and_the_repo_inside_it(tmp_path, monkeypatch):
    monkeypatch.setitem(stackconfig.CFG, "names", {tmp_path.as_posix(): "short name"})
    assert dashboard_views.project_view(tmp_path)["name"] == "short name"
    assert dashboard_views.repo_of(tmp_path) is None
    (tmp_path / "one/.git").mkdir(parents=True)
    assert dashboard_views.repo_of(tmp_path) == (tmp_path / "one").resolve()
    (tmp_path / "two/.git").mkdir(parents=True)
    assert dashboard_views.repo_of(tmp_path) is None                          # which one is a guess


def test_timeline_marks_failures_results_and_late_jobs():
    now = datetime(2026, 1, 2, 12, 0)
    events = [{"t": "2026-01-01T09:00:00", "job": "old", "event": "end", "rc": "1"},
              {"t": "2026-01-02T08:00:00", "job": "a", "event": "started"},
              {"t": "2026-01-02T09:00:00", "job": "a", "event": "end", "rc": "2"},
              {"t": "2026-01-02T09:30:00", "job": "g", "event": "recorded", "verdict": "PASS"},
              {"t": "2026-01-02T09:40:00", "job": "oom", "event": "failed", "reason": "oom"},
              {"t": "2026-01-02T09:50:00", "job": "done", "event": "end", "rc": "0"},
              {"t": "2026-01-02T07:59:00", "job": "dead", "event": "started"},
              {"t": "2026-01-02T10:10:00", "job": "handoffs", "event": "failed", "id": "h1"},
              {"t": "2026-01-02T10:00:00", "job": "taskgraph", "event": "done"}]
    holders = [{"job": "slow", "start": "2026-01-02T11:00:00", "expected_min": 60, "cls": "medium"},
               {"job": "quick", "start": "2026-01-02T11:30:00", "expected_min": 60, "cls": "light"},
               {"job": "dead", "start": "2026-01-02T08:00:00", "expected_min": 5, "cls": "light", "stale": "process gone"},
               {"job": "nopid", "start": "2026-01-02T09:00:00", "expected_min": 5, "cls": "light", "stale": "overdue"},
               {"job": "done", "start": "2026-01-02T09:00:00", "expected_min": 5, "cls": "light"}]
    runs = {r["job"]: r for r in dashboard_views.timeline(events, holders, now, {"medium": 1.5, "light": 0.1})}
    assert sorted(runs) == ["a", "done", "g", "nopid", "oom", "quick", "slow"] and runs["nopid"]["state"] == "overdue"
    assert runs["oom"]["state"] == "failed" and runs["done"]["state"] == "ok"
    assert runs["a"]["state"] == "failed" and runs["a"]["start"] == "2026-01-02T08:00:00"
    assert runs["g"]["state"] == "ok" and runs["g"]["verdict"] == "PASS"
    assert runs["slow"]["state"] == "running" and runs["slow"]["due"] == "2026-01-02T12:30:00"
    assert runs["quick"]["state"] == "running" and runs["quick"]["due"] == "2026-01-02T12:30:00"
    assert dashboard_views.timeline([], holders[:1], now + timedelta(hours=1))[0]["state"] == "overdue"


def test_dashboard_loop_change_previews_then_applies_exactly_what_it_showed(graph, get):
    cfg = stackconfig.config_path()
    before = cfg.read_bytes()
    ask = {"preset": "no-triage", "set": ["review=self"]}
    assert post(get, "/api/loop", ask, X_Devloop_Token=None)[0] == 403
    code, _, raw = post(get, "/api/loop", ask)
    shown = json.loads(raw)
    assert code == 200 and not shown["applied"] and '+    "preset": "no-triage"' in shown["diff"]
    assert "super-secret" not in raw and "top-secret-value" not in raw and cfg.read_bytes() == before
    assert post(get, "/api/loop", {**ask, "diff": "something else"})[0] == 409 and cfg.read_bytes() == before
    assert json.loads(post(get, "/api/loop", {**ask, "diff": shown["diff"]})[2])["applied"]
    assert json.loads(cfg.read_text(encoding="utf-8")) == {**json.loads(before), "loop": {"preset": "no-triage", "review": "self"}}
    event = eventlog.tail(0)[-1]
    assert event["job"] == "owner" and event["event"] == "loop" and event["source"] == "dashboard" and onboard.rollback_config(event["record"]) is not None
    assert cfg.read_bytes() == before
    assert post(get, "/api/loop", {**ask, "diff": shown["diff"]})[0] == 200
    snap = json.loads(get("/api/snapshot?refresh=1")[2])
    assert snap["config"]["loop"].startswith("no-triage with changes")
    assert snap["loop_form"]["preset"] == "no-triage" and snap["loop_form"]["steps"]["review"] == "self"
    assert json.loads(post(get, "/api/loop", ask)[2])["diff"] == ""
    assert post(get, "/api/loop", {**ask, "diff": shown["diff"]})[0] == 409
    full = {"preset": "full", "set": []}
    back = json.loads(post(get, "/api/loop", full)[2])["diff"]
    assert post(get, "/api/loop", {**full, "diff": back})[0] == 200 and "loop" not in json.loads(cfg.read_text(encoding="utf-8"))


def test_config_changed_since_it_was_read_is_not_overwritten(graph):
    cfg = stackconfig.config_path()
    before = cfg.read_bytes()
    with pytest.raises(LookupError):
        onboard.apply_config(cfg, {"loop": {"docs": False}}, expect={"tasks": "older"})
    assert cfg.read_bytes() == before


def test_settings_change_from_the_page_for_one_project(graph, get):
    cfg, where = stackconfig.config_path(), graph.parent.as_posix()
    ask = {"project": where, "set": ["priority=high", "small_code=on", "lessons=default"]}
    shown = json.loads(post(get, "/api/settings", ask)[2])
    assert '"priority": "high"' in shown["diff"] and not shown["applied"] and "super-secret" not in shown["diff"]
    assert json.loads(post(get, "/api/settings", {**ask, "diff": shown["diff"]})[2])["applied"]
    assert json.loads(cfg.read_text(encoding="utf-8"))["projects"] == {where: {"priority": "high", "small_code": True}}
    assert json.loads(get("/api/snapshot?refresh=1")[2])["settings_form"]["projects"] == {where: {"priority": "high", "small_code": True}}
    assert post(get, "/api/settings", {"project": "C:/elsewhere", "set": []})[0] == 400
    assert post(get, "/api/settings", {"project": "", "set": ["priority=now"]})[0] == 400


def test_loop_form_offers_the_full_loop_for_an_invalid_setting(graph):
    stackconfig.config_path().write_text('{"loop": {"preset": "no-triage", "docs": "maybe"}}', encoding="utf-8")
    form = dashboard_views.loop_form()
    assert form["preset"] == "full" and form["steps"] == stackconfig.LOOP_STEPS


@pytest.mark.parametrize("body", [{"preset": None, "set": []}, {"preset": "full", "set": "x"},
                                  {"preset": "full", "set": ["review=maybe"]}, {"preset": "full", "set": [5]}])
def test_dashboard_loop_change_refuses_bad_input(get, body):
    assert post(get, "/api/loop", body)[0] == 400


def test_upkeep_lists_loose_ends_in_the_records(tmp_path):
    claim = {"agent": "x:1", "until": "2000-01-01T00:00:00+00:00", "attempt": "t"}
    (tmp_path / "tasks.json").write_text(json.dumps({"tasks": {
        "a": {"what": "x", "status": "todo", "claim": claim}, "b": {"what": "y", "status": "running"}},
        "ambitions": {}}), encoding="utf-8")
    (tmp_path / "context.md").write_text("- x\n" * 20000, encoding="utf-8")
    out = dashboard_views.project_view(tmp_path)["upkeep"]
    assert len(out) == 3 and out[0].startswith("a") and "b is marked running but nobody holds it" in out[1]
    assert "context.md is " in out[2] and "(limit 60)" in out[2]


def test_t3_threads_reads_session_titles_and_tolerates_no_database(tmp_path):
    assert dashboard_views.t3_threads(tmp_path) == {}
    (tmp_path / "environment-id").write_text("env1\n", encoding="utf-8")
    con = sqlite3.connect(tmp_path / "statev2.sqlite")
    con.executescript("""
        CREATE TABLE orchestration_v2_projection_provider_threads (thread_id TEXT, payload_json TEXT);
        CREATE TABLE orchestration_v2_projection_threads (thread_id TEXT, title TEXT, deleted_at TEXT);
        INSERT INTO orchestration_v2_projection_provider_threads VALUES
          ('t1', '{"nativeThreadRef": {"nativeId": "abcdef1234"}}'), ('t2', '{"nativeThreadRef": {"nativeId": "gone9999"}}'),
          ('t3', '{}');
        INSERT INTO orchestration_v2_projection_threads VALUES ('t1', 'Live', NULL), ('t2', 'Gone', '2026'),
          ('t3', 'No id', NULL);
    """)
    con.commit()
    con.close()
    assert dashboard_views.t3_threads(tmp_path) == {"env": "env1", "threads": {"abcdef12": {"id": "t1", "title": "Live"}}}


def test_a_task_shows_its_review_its_pull_request_and_the_time_it_took(graph):
    taskgraph.edit_doc(graph, taskgraph.link, "c", "https://github.com/acme/shop/pull/7")
    start = datetime(2026, 1, 1, 9, tzinfo=timezone.utc)
    taskgraph.claim(graph, "d", "x:1", at=start)
    taskgraph.finish(graph, "d", "done", "x:1", at=start + timedelta(minutes=90))
    tasks = dashboard_views.project_view(graph.parent)["tasks"]
    assert tasks["c"]["review"] and tasks["c"]["prs"] == ["https://github.com/acme/shop/pull/7"]
    assert tasks["d"]["minutes"] == 90 and not tasks["d"]["review"] and tasks["a"]["minutes"] == 0
    for bad in ("javascript:alert(1)", "https://x.org/ y"):
        with pytest.raises(SystemExit):
            taskgraph.edit_doc(graph, taskgraph.link, "c", bad)


def test_a_task_sent_for_review_is_in_review_only_in_its_own_project(graph, monkeypatch):
    sent = {"state": "sent", "kind": "review", "task": "c", "graph": graph.resolve().as_posix()}
    monkeypatch.setattr(dashboard_views.handoffs, "load", lambda: {"r": sent})
    assert dashboard_views.project_view(graph.parent)["tasks"]["c"]["review"]
    sent["graph"] = "/another/tasks.json"
    assert not dashboard_views.project_view(graph.parent)["tasks"]["c"]["review"]


def test_a_time_total_leaves_out_the_hours_after_a_claim_ran_out():
    held = {"minutes": 10, "claim": {"at": "2026-01-01T09:00:00+00:00", "until": "2026-01-01T10:00:00+00:00"}}
    assert taskgraph.minutes(held, datetime(2026, 1, 1, 15, tzinfo=timezone.utc)) == 70
    assert taskgraph.minutes({"claim": {"until": "2026-01-01T10:00:00+00:00"}}, datetime(2026, 1, 1, tzinfo=timezone.utc)) == 0


def test_a_named_folder_is_listed_without_any_session_in_it(graph, tmp_path, monkeypatch):
    quiet = tmp_path / "quiet"
    quiet.mkdir()
    monkeypatch.setitem(stackconfig.CFG, "names", {quiet.as_posix(): "quiet"})
    found = dashboard_state.detection.detect(cfg=stackconfig.CFG, include_processes=False)["projects"]
    assert quiet.resolve().as_posix() in [p["path"] for p in found]


def test_a_projects_lessons_checks_and_gaps_reach_the_page(graph, monkeypatch, tmp_path):
    import lessons
    monkeypatch.setattr(lessons.memlint, "SHARED", tmp_path / "memory")
    monkeypatch.chdir(graph.parent)
    lint = lessons.add(graph.parent, "speed", "Stream a large export", "It timed out. Wrong: `rows = list(query)`. Right: `yield from query`.")
    taskgraph.add(graph, "stream-order-export", "stream the order export for large files")
    taskgraph.main([str(graph), "verify", "stream-order-export", "exit 1"])
    taskgraph.main([str(graph), "claim", "stream-order-export", "a"])
    with pytest.raises(SystemExit):
        taskgraph.finish(graph, "stream-order-export", "done", "a")
    task = dashboard_views.project_view(graph.parent)["tasks"]["stream-order-export"]
    assert task["verify"] == "exit 1" and task["failed_check"].startswith("exit code 1") and task["asked"] == {lint: None}
    state = dashboard.State(str(graph))
    monkeypatch.setattr(state, "listed", lambda p: graph.parent)
    learn.finding(lessons.name_of(graph.parent), "should", "in memory again", lint, known={lint})
    seen = state.notes("x")["lessons"]
    assert [(e["id"], e["category"], e["again"]) for e in seen["lints"]] == [(lint, "speed", True)] and seen["again"] == [{"found": 1, "known": 1}, {"found": 0, "known": 0}]
    subprocess.run(["git", "init", "-q", str(graph.parent)], check=True)
    assert "licence" in [g["id"] for g in state.ready("x", "product")["gaps"]]
    with pytest.raises(ValueError, match="kind is"):
        state.ready("x", "other")


def test_mcp_server_hands_requests_to_a_new_process_after_an_update(monkeypatch):
    ping, out = b'{"id": 1, "method": "ping"}\n', []
    monkeypatch.setattr(mcp_server, "newest", lambda: 0)
    assert list(mcp_server.fresh([ping], out.append, 0)) == [ping] and out == []
    monkeypatch.setattr(mcp_server, "newest", lambda: 1)
    assert list(mcp_server.fresh([ping, b"\n"], out.append, 0)) == [] and out == [{"jsonrpc": "2.0", "id": 1, "result": {}}]


def test_a_task_in_progress_says_whether_a_job_or_an_agent_moves_it(graph):
    def doing(jobs=(), idle=None):
        t = dashboard_views.project_view(graph.parent, jobs=jobs, idle=idle)["tasks"]
        return [(t[k].get("doing"), t[k].get("job")) for k in "cd"]
    sid = "0123abcd-1111-2222-3333-444455556666"
    doc = json.loads(graph.read_text(encoding="utf-8"))
    doc["tasks"]["c"]["claim"]["agent"] = sid
    graph.write_text(json.dumps(doc), encoding="utf-8")
    assert doing(idle={"0123abcd": 2}) == [("agent", ""), (None, None)]
    assert doing(idle={"0123abcd": 45})[0] == doing()[0] == ("quiet", "")
    events = [{"job": "fit", "event": "queued", "run": "r1", "dir": str(graph.parent / "src"), "agent": sid, "task": None},
              {"job": "old", "event": "queued", "run": "r0", "dir": str(graph.parent), "agent": sid}]
    waiting = dashboard_views.queued_jobs(events, [], [{"id": "r1"}])
    assert doing(waiting)[0] == ("queued", "fit")
    running = dashboard_views.queued_jobs(events, [{"id": "r1"}], [])
    assert [j["job"] for j in running] == ["fit"] and doing(running)[0] == ("job", "fit")
    taskgraph.claim(graph, "d", sid)    # two tasks held: only a job that names its task is anyone's
    assert doing(running, {"0123abcd": 0}) == [("agent", ""), ("agent", "")]
    running[0]["task"] = "d"
    assert doing(running, {"0123abcd": 0}) == [("agent", ""), ("job", "fit")]
    taskgraph.edit_doc(graph, lambda doc: doc["tasks"]["c"]["claim"].update(until="2001-01-01T00:00:00+00:00") or doc["tasks"]["c"].update(status="running"))
    assert doing(running)[0] == ("nobody", "")
    taskgraph.edit_doc(graph, taskgraph.link, "d", "https://github.com/acme/shop/pull/7")
    assert doing(running)[1] == (None, None)    # in review says enough


def test_t3_runs_reads_each_threads_last_run_and_tolerates_no_database(tmp_path):
    assert dashboard_views.t3_runs(tmp_path) == {}
    con = sqlite3.connect(tmp_path / "statev2.sqlite")
    con.executescript("""
        CREATE TABLE projection_projects (project_id TEXT, workspace_root TEXT);
        CREATE TABLE orchestration_v2_projection_threads (thread_id TEXT, project_id TEXT, title TEXT, deleted_at TEXT, archived_at TEXT, payload_json TEXT);
        CREATE TABLE orchestration_v2_projection_runs (thread_id TEXT, ordinal INT, status TEXT, requested_at TEXT, completed_at TEXT);
        CREATE TABLE orchestration_v2_projection_runtime_requests (thread_id TEXT, status TEXT);
        INSERT INTO projection_projects VALUES ('p', 'D:/shop');
        INSERT INTO orchestration_v2_projection_threads VALUES
          ('t1', 'p', 'Main', NULL, NULL, '{"modelSelection": {"model": "m"}}'),
          ('t2', 'p', 'Helper', NULL, NULL, '{"worktreePath": "D:/wt", "lineage": {"relationshipToParent": "subagent", "parentThreadId": "t1"}}'),
          ('t3', 'p', 'Fork', NULL, NULL, '{"lineage": {"relationshipToParent": "fork", "parentThreadId": "t1"}}'),
          ('t4', 'p', 'Old', NULL, '2026', '{}');
        INSERT INTO orchestration_v2_projection_runs VALUES ('t1', 1, 'failed', 'a', 'b'), ('t1', 2, 'running', 'c', NULL);
        INSERT INTO orchestration_v2_projection_runtime_requests VALUES ('t1', 'pending'), ('t3', 'resolved');
    """)
    con.commit()
    con.close()
    runs = dashboard_views.t3_runs(tmp_path)
    assert runs["t1"] == {"title": "Main", "model": "m", "cwd": "D:/shop", "parent": None, "status": "running", "started": "c", "ended": None, "asking": 1}
    assert [(k, r["parent"], r["cwd"], r["asking"]) for k, r in runs.items()][1:] == [("t2", "t1", "D:/wt", 0), ("t3", None, "D:/shop", 0)]


def test_threads_view_gives_each_thread_one_row_with_its_state_cost_and_tasks():
    now = datetime(2027, 1, 2, 12, 0).astimezone()
    ago = lambda m: (now - timedelta(minutes=m)).isoformat()
    def run(status, started=50, ended=40, asking=0, parent=None):
        return {"title": status, "model": "m", "cwd": "D:/x", "parent": parent, "status": status, "started": ago(started), "ended": ended and ago(ended), "asking": asking}
    later = (now - timedelta(minutes=5)).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    runs = {"ask": run("running", ended=None, asking=1), "work": run("running", ended=None), "fail": {**run("failed"), "ended": later}, "idle": run("completed"), "old": run("completed", 3000, 2999), "fail2": run("failed"),
            "held": run("completed", 3000, 2999), "back": run("failed", 3000, 2999), "help": run("completed", parent="work"), "deep": run("running", parent="help")}
    t3 = {"env": "E", "threads": {n * 2: {"id": i, "title": i} for n, i in (("aaaa", "work"), ("bbbb", "help"), ("cccc", "deep"), ("dddd", "idle"), ("eeee", "held"), ("ffff", "back"), ("abab", "fail2"))}}
    sessions = [{"sid8": "ffffffff", "cwd": "D:/back", "idle_min": 30}, {"sid8": "99999999", "cwd": "D:/cli", "idle_min": 0}, {"sid8": "dddddddd", "cwd": "D:/x", "idle_min": 40}, {"sid8": "abababab", "cwd": "D:/x", "idle_min": 37}]
    def task(agent, doing="agent", live=True):
        return {"claim": {"agent": agent, "live": live}, "doing": doing}
    projects = [{"path": "D:/shop", "tasks": {"sell": task("claude:eeeeeeee-1", "job"), "gone": task("claude:dddddddd", live=False), "free": {"claim": None}}}]
    events = [{"t": ago(m), "job": "stop-guard", "event": "stopped", "session": "dddddddd", "reason": r} for m, r in ((300, "an older turn"), (41, "needs a yes"))]
    rows = dashboard_views.threads_view(t3, runs, sessions, projects, {"aaaaaaaa": 1, "bbbbbbbb": 2, "cccccccc": 4, "12345678": 9}, events, now)
    assert [(r["id"] or r["title"], r["state"]) for r in rows] == [
        ("ask", "asking"), ("fail", "failed"), ("fail2", "failed"), ("99999999", "working"), ("work", "working"), ("held", "job"), ("back", "idle"), ("idle", "idle")]
    by = {r["id"] or r["title"]: r for r in rows}
    assert by["work"]["cost"] == 7 and "cost" not in by["idle"]
    assert by["held"]["tasks"] == [{"project": "D:/shop", "id": "sell"}] and "tasks" not in by["idle"]
    assert by["idle"]["said"] == "needs a yes" and by["back"]["cwd"] == "D:/back"


def test_last_day_counts_a_reply_once_with_helpers_and_leaves_out_older_ones(tmp_path):
    now = datetime(2027, 1, 2, 12, 0).astimezone()
    def write(name, *replies):
        f = tmp_path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("".join(json.dumps({"type": "assistant", "timestamp": (now - timedelta(hours=h)).isoformat(), "message": {
            "id": mid, "model": "opus-5-6", "usage": {"output_tokens": 50_000}}}) + "\n" for mid, h in replies), encoding="utf-8")
        os.utime(f, ((now - timedelta(hours=replies[-1][1])).timestamp(),) * 2)
        return f
    parent, fork, idle = write("aaaaaaaa-1.jsonl", ("m1", 30), ("m2", 3)), write("bbbbbbbb-1.jsonl", ("m2", 3), ("m3", 1)), write("cccccccc-1.jsonl", ("m4", 40))
    write("aaaaaaaa-1/subagents/agent-1.jsonl", ("s1", 4))
    assert cost.last_day([fork, parent, idle], {}, now) == {"aaaaaaaa": 2, "bbbbbbbb": 1}
