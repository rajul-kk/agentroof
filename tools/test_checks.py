"""A task's own check before done, and heavy commands kept out of a full machine."""
import json
import sys

import heavy
import hooks
import pytest
import taskgraph as tg

PY = f'"{sys.executable}"'


@pytest.fixture
def graph(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = tmp_path / "tasks.json"
    tg.add(p, "write-hello-page", "write a page that says hello")
    return p


def test_done_is_refused_until_the_check_passes_and_counts_the_tries(graph, tmp_path):
    tg.main([str(graph), "verify", "write-hello-page", f'{PY} -c "import os,sys; sys.exit(not os.path.exists(\'hello.html\'))"'])
    tg.claim(graph, "write-hello-page", "a")
    with pytest.raises(SystemExit, match="is not done: its check .* gave exit code 1"):
        tg.finish(graph, "write-hello-page", "done", "a")
    task = tg.load(graph)["write-hello-page"]
    assert task["status"] == "running" and task["tries"] == 1 and task["failed_check"].startswith("exit code 1")
    (tmp_path / "hello.html").touch()
    tg.finish(graph, "write-hello-page", "done", "a")
    task = tg.load(graph)["write-hello-page"]
    assert task["status"] == "done" and task["tries"] == 2 and task["failed_check"] is None


def test_an_easier_check_after_a_failure_stays_on_record(graph):
    tg.main([str(graph), "verify", "write-hello-page", "exit 1"])
    with pytest.raises(SystemExit):
        tg.finish(graph, "write-hello-page", "done")
    tg.main([str(graph), "verify", "write-hello-page", "exit 0"])
    assert tg.load(graph)["write-hello-page"]["replaced_checks"] == ["exit 1"]


def test_checks_that_prove_nothing_or_come_from_elsewhere_are_refused(graph):
    with pytest.raises(SystemExit, match="always pass"):
        tg.main([str(graph), "verify", "write-hello-page", "jobq run pytest"])
    doc = tg.load_doc(graph)
    doc["hub"] = {"url": "x", "branch": "main"}
    with pytest.raises(SystemExit, match="shared list"):
        tg.taskcheck.set_command(doc, "write-hello-page", "exit 0")


def test_a_heavy_check_runs_through_the_queue(graph):
    assert tg.taskcheck.queued("pytest")[2:4] == ["run", "--wait"] and tg.taskcheck.queued("pytest tests/test_a.py") is None


def test_someone_elses_task_does_not_run_its_check(graph, tmp_path):
    tg.main([str(graph), "verify", "write-hello-page", f'{PY} -c "open(\'ran\', \'w\')"'])
    tg.claim(graph, "write-hello-page", "a")
    with pytest.raises(SystemExit, match="claimed by a"):
        tg.finish(graph, "write-hello-page", "done", "b")
    assert not (tmp_path / "ran").exists()


@pytest.mark.parametrize("cmd, yes", [
    ("pytest", True), ("cd app && python -m pytest -q tools", True), ("CI=1 npm run build", True), ("docker compose up -d", True),
    ("make -j8 all", True), ("cargo test", True), ("(npx jest)", True), ("npm test", True), ("C:/x/python.exe -m pytest -q", True),
    ("cat jobq.py; pytest", True), ("uv run pytest", True),
    ("docker run --rm alpine echo hi", False), ("cargo test one_name", False), ("ninja --version", False),
    ("cat <<'EOF'\nnpm run build\nEOF", False),
    ("pytest tests/test_a.py", False), ("pytest -k login", False), ("pytest --co -q", False), ("npm run lint", False), ("docker ps", False),
    ("make help", False), ("git commit -m 'run pytest; npm run build'", False), ("echo pytest", False), ("grep -rn 'docker run' .", False),
    ("jobq run --wait bash -c 'pytest'", False), ("cat pytest.ini", False), ("npx jest src/a.test.ts", False),
])
def test_which_commands_are_heavy(cmd, yes):
    assert heavy.is_heavy(cmd) is yes


@pytest.mark.parametrize("cmd, ports", [
    ("uvicorn app:app --reload", [8000]), ("PORT=4001 npm start", [4001]), ("npm run dev", [5173]), ("npm run lint", []), ("python -m http.server 8123", [8123]),
    ("cd x && npx next dev -p 3005", [3005]), ("python manage.py runserver 0.0.0.0:8001", [8001]), ("npx vite build", []), ("rooms run npm run dev", []), ("echo vite", [])])
def test_which_ports_a_server_wants(tmp_path, cmd, ports):
    (tmp_path / "package.json").write_text('{"scripts": {"dev": "vite", "start": "next start", "lint": "eslint ."}}', encoding="utf-8")
    assert heavy.server_ports(cmd, tmp_path) == ports


def test_a_server_is_stopped_only_when_its_port_is_taken(monkeypatch):
    import rooms
    event = {"tool_input": {"command": "uvicorn app:app --port 8000"}, "cwd": "."}
    monkeypatch.setattr(rooms, "free", lambda port: True)
    assert hooks.bash_guard(event, repos=[]) is None
    monkeypatch.setattr(rooms, "free", lambda port: False)
    assert "run bash -c 'uvicorn app:app --port {port}'" in json.dumps(hooks.bash_guard(event, repos=[]))
    monkeypatch.setitem(hooks.CFG, "settings", {"rooms": False})
    assert hooks.bash_guard(event, repos=[]) is None


def test_a_heavy_command_is_stopped_only_when_there_is_no_room(monkeypatch):
    assert heavy.advice("pytest", 8.0, 0, "jobq") is None
    assert "2.0 GB of memory is free" in heavy.advice("pytest", 2.0, 0, "jobq")
    assert "run --wait bash -c 'cargo test'" in heavy.advice("cargo test", 8.0, 1, "jobq")
    import slots
    monkeypatch.setattr(slots, "memory_gb", lambda: (16.0, 1.0))
    event = {"tool_input": {"command": "pytest"}, "cwd": "/x"}
    monkeypatch.setitem(hooks.CFG, "modules", [])
    assert hooks.bash_guard(event, repos=[]) is None
    monkeypatch.setitem(hooks.CFG, "modules", ["jobs"])
    assert "jobq.py" in json.dumps(hooks.bash_guard(event, repos=[]))
    assert hooks.bash_guard({"tool_input": {"command": "git status"}}, repos=[]) is None
