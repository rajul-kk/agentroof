"""Ready: a bare project shows its gaps, a complete one shows none, and no secret is ever printed."""
import subprocess

import pytest
import ready

KEY = "ghp_" + "a1B2" * 9


@pytest.fixture
def repo(tmp_path):
    def make(name, **files):
        r = tmp_path / name
        for f, text in files.items():
            p = r / f.replace("__", "/")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", "-C", str(r), *args], check=True, capture_output=True)
        return r
    return make


def ids(r, kind):
    return [g["id"] for g in ready.gaps(r, kind)]


def test_a_bare_project_shows_its_gaps_most_urgent_first(repo, capsys):
    r = repo("bare", **{"app.py": f'KEY = "{KEY}"\nDATA = "C:/Users/anna/data"\n', "package.json": "{}", "requirements.txt": "flask\n"})
    assert ids(r, "product") == ["secrets", "licence", "one_computer", "start", "pinned", "tests", "ci", "versions"]
    assert {"reproduce", "data", "cite"} <= set(ids(r, "research")) and "versions" not in ids(r, "research")
    assert ready.main(["product", str(r)]) == 1
    out = capsys.readouterr().out
    assert KEY not in out and "app.py:1" in out and "app.py:2" in out and "8 of 11 checks" in out


def test_a_complete_project_shows_none(repo):
    r = repo("full", **{"LICENSE": "MIT License", "README.md": "# App\n```\npip install app\n```\n", "tests__test_app.py": "def test(): pass\n",
                        "requirements.txt": "flask==3.0\n# note\n-r other.txt\n", "CHANGELOG.md": "# 1.0", ".env.example": "KEY=",
                        "docs.md": "put it in /home/user/app or C:/Users/you\n",
                        ".github__workflows__t.yml": "os: [ubuntu-latest, windows-latest]"})
    subprocess.run(["git", "-C", str(r), "tag", "v1"], check=True)
    assert ids(r, "product") == []


def test_split_and_merge_say_what_ties_or_clashes(repo, monkeypatch, capsys):
    r = repo("shop", **{"core.py": "X = 1\n", "app.py": "import billing.pay\n", "billing__pay.py": "from core import X\n", "LICENSE": "MIT License"})
    monkeypatch.chdir(r)
    ready.main(["split", "billing"])
    out = capsys.readouterr().out
    assert "billing seems to use the rest, in: billing/pay.py" in out and "The rest seems to use billing, in: app.py" in out
    ready.main(["merge", str(repo("tools", **{"core.py": "Y = 1\n", "LICENSE": "Apache License 2"}))])
    out = capsys.readouterr().out
    assert "Both have: LICENSE, core.py" in out and "Licences differ" in out
    r = repo("till", **{"api__db.py": 'os.environ["DATABASE_URL"]\nq = "SELECT id FROM orders"\nopen("data/rates.json")\n', "web__app.ts": 'process.env.DATABASE_URL\nfetch("http://localhost:8000")\n',
                        "jobs__run.py": 'x("INSERT INTO orders VALUES (1)")\nopen("rates.json")\n', "api__test_db.py": 'os.environ["ONLY_TESTS"]\n', "web__x.ts": "process.env.ONLY_TESTS\n"})
    monkeypatch.chdir(r)
    ready.main(["split", "api"])
    out = capsys.readouterr().out
    assert "same setting: DATABASE_URL (api/db.py:1 and web/app.ts:1)" in out and "same database table: orders (api/db.py:2 and jobs/run.py:1)" in out
    assert "same data file: rates.json" in out and "ONLY_TESTS" not in out and "same port" not in out
    with pytest.raises(SystemExit, match="not a git repository"):
        ready.gaps(r.parent, "product")
