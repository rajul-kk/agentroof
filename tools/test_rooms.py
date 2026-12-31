"""Rooms: no two folders share a port, a name or a temp folder, and one-of-a-kind things are taken in turn."""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
import rooms

SHOW = "import os,json; print(json.dumps({k: os.environ.get(k) for k in ('PORT','ROOM','TEMP','DATABASE_URL','COMPOSE_PROJECT_NAME')}))"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(rooms, "HOME", tmp_path / "rooms")
    monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)
    shop = tmp_path / "Web Shop"
    shop.mkdir()
    git = ["git", "-C", str(shop), "-c", "user.name=t", "-c", "user.email=t@t"]
    for args in (["init", "-qb", "main"], ["commit", "-q", "--allow-empty", "-m", "x"], ["worktree", "add", "-q", str(tmp_path / "side"), "-b", "side"]):
        subprocess.run([*git, *args], check=True, capture_output=True)
    return tmp_path


def shown(capfd, *before):
    assert rooms.main(["run", *before, sys.executable, "-c", SHOW]) == 0
    return json.loads(capfd.readouterr().out.splitlines()[-1])


def test_each_folder_and_worktree_gets_its_own_and_keeps_it(home, monkeypatch, capfd):
    monkeypatch.chdir(home / "Web Shop")
    rooms.main(["set", "DATABASE_URL=postgres://localhost/{name}"])
    main = shown(capfd)
    assert main == shown(capfd) and main["DATABASE_URL"] == "postgres://localhost/web_shop_1" and main["COMPOSE_PROJECT_NAME"] is None
    (home / "side" / "app").mkdir()
    monkeypatch.chdir(home / "side" / "app")
    side = shown(capfd)
    assert side["ROOM"] == side["COMPOSE_PROJECT_NAME"] == "web_shop_2" and side["DATABASE_URL"].endswith("web_shop_2")
    assert abs(int(side["PORT"]) - int(main["PORT"])) >= rooms.WIDTH and side["TEMP"] != main["TEMP"]


def test_a_number_is_never_given_twice_and_forget_deletes_nothing(home, monkeypatch, capfd):
    monkeypatch.chdir(home / "Web Shop")
    first = shown(capfd)
    rooms.main(["forget"])
    assert Path(first["TEMP"]).is_dir() and shown(capfd)["ROOM"] == "web_shop_2"


def test_a_block_with_a_taken_port_is_skipped_and_a_busy_port_is_named(home, monkeypatch):
    monkeypatch.chdir(home / "Web Shop")
    with socket.socket() as s:
        s.bind(("127.0.0.1", rooms.FIRST + rooms.WIDTH + 3))
        s.listen()
        mine = rooms.room(Path.cwd())[0]
        assert mine["number"] == 2
    with socket.socket() as s:
        s.bind(("127.0.0.1", mine["port"]))
        s.listen()
        with pytest.raises(SystemExit, match=f"port {mine['port']} .* is in use"):
            rooms.main(["run", sys.executable, "-c", "pass", "{port}"])
        assert rooms.main(["run", sys.executable, "-c", "pass"]) == 0      # a command that names no port is not stopped


def test_many_at_once_get_different_rooms(home):
    folders = [home / f"p{n}" for n in range(6)]
    [f.mkdir() for f in folders]
    env = os.environ | {"ROOMS_DIR": str(home / "rooms")}
    jobs = [subprocess.Popen([sys.executable, rooms.__file__, "env"], cwd=f, env=env, stdout=subprocess.PIPE, text=True) for f in folders]
    ports = [next(ln for ln in j.communicate()[0].splitlines() if ln.startswith("PORT=")) for j in jobs]
    assert len(set(ports)) == 6


def test_only_waits_its_turn(home, monkeypatch):
    monkeypatch.chdir(home / "Web Shop")
    env = os.environ | {"ROOMS_DIR": str(home / "rooms")}
    code = "import time,sys; open(sys.argv[1],'w').close(); time.sleep(1.5)"
    first = subprocess.Popen([sys.executable, rooms.__file__, "run", "--only", "gpu", sys.executable, "-c", code, str(home / "on")], env=env)
    while not (home / "on").exists():
        time.sleep(0.05)
    began = time.monotonic()
    second = subprocess.run([sys.executable, rooms.__file__, "run", "--only", "gpu", sys.executable, "-c", "pass"], env=env, capture_output=True, text=True)
    assert second.returncode == 0 and "waiting for gpu" in second.stderr and time.monotonic() - began > 0.7 and first.wait() == 0


def test_fixed_compose_ports_are_pointed_out(tmp_path):
    (tmp_path / "compose.yaml").write_text('services:\n  db:\n    ports:\n      - "5432:5432"\n  web:\n    ports:\n      - "${PORT}:80"\n', encoding="utf-8")
    assert rooms.fixed_ports(tmp_path) == ["compose.yaml: 5432"]
