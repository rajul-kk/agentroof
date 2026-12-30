"""A hypothesis survives only an attack round by another agent, with every attack closed on unchanged evidence."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "tools")]
import hypotheses as hy

ALL = [f"{k}=looked" for k in hy.KINDS]


@pytest.fixture
def run(tmp_path):
    f = str(tmp_path / "hypotheses.json")

    def go(*args):
        return hy.main(["--file", f, *args])
    go("new", "H1", "ann", "--claim", "x lowers y", "--predicts", "y falls 5%", "--wrong-if", "y falls under 2%")
    return go


def survives(run):
    return run("check", "H1") == 0


def test_survives_only_after_a_full_round_by_another_agent(run):
    assert not survives(run)
    with pytest.raises(SystemExit, match="did not propose"):
        run("round", "H1", "ann", *ALL)
    with pytest.raises(SystemExit, match="noise"):
        run("round", "H1", "bob", *[c for c in ALL if not c.startswith("noise")])
    run("round", "H1", "bob", *ALL)
    assert survives(run)


def test_an_attack_needs_evidence_and_someone_elses_ruling(run, tmp_path):
    run("attack", "H1", "bob", "noise", "two seeds", "--test", "ten seeds: the gap stays over 2%")
    run("round", "H1", "bob", *ALL)
    assert not survives(run)
    with pytest.raises(SystemExit, match="no answer yet"):
        run("rule", "H1", "1", "bob", "closed", "fine")
    with pytest.raises(SystemExit, match="not an answer"):
        run("answer", "H1", "1", "ann", "tested", "trust me")
    with pytest.raises(SystemExit, match="no evidence file"):
        run("answer", "H1", "1", "ann", "tested", "gap 4%", "--evidence", "seeds.csv")
    (tmp_path / "seeds.csv").write_text("4")
    run("answer", "H1", "1", "ann", "tested", "gap 4%", "--evidence", "seeds.csv")
    with pytest.raises(SystemExit, match="did not propose"):
        run("rule", "H1", "1", "ann", "closed", "fine")
    assert not survives(run)
    run("rule", "H1", "1", "bob", "closed", "ten seeds agree")
    assert survives(run)
    (tmp_path / "seeds.csv").write_text("1")
    assert not survives(run)


def test_a_conceded_attack_narrows_the_claim_and_needs_a_new_round(run, tmp_path):
    (tmp_path / "design.md").write_text("small cases")
    run("attack", "H1", "bob", "scope", "small cases only", "--test", "the largest case")
    run("round", "H1", "bob", *ALL)
    run("answer", "H1", "1", "ann", "conceded", "fails above 1 mm", "--evidence", "design.md")
    with pytest.raises(SystemExit, match="revises or drops"):
        run("rule", "H1", "1", "bob", "closed", "ok")
    with pytest.raises(SystemExit, match="nothing changed"):
        run("revise", "H1", "ann", "why")
    run("revise", "H1", "ann", "scope", "--claim", "x lowers y below 1 mm")
    run("rule", "H1", "1", "bob", "closed", "the claim now says so")
    assert not survives(run)
    run("round", "H1", "bob", *ALL)
    (tmp_path / "design.md").write_text("small cases, reworded")
    assert survives(run)


def test_three_rounds_with_an_open_attack_is_contested_and_a_dropped_one_is_final(run, capsys):
    run("attack", "H1", "bob", "rival", "z explains it", "--test", "hold z fixed")
    for _ in range(hy.ROUNDS):
        assert "contested" not in capsys.readouterr().out
        run("round", "H1", "bob", *ALL)
    assert "contested" in capsys.readouterr().out
    run("drop", "H1", "ann", "z explains it")
    assert not survives(run)
    with pytest.raises(SystemExit, match="was dropped"):
        run("round", "H1", "bob", *ALL)


def test_an_attack_first_raised_late_is_not_contested_yet(run, capsys):
    for _ in range(hy.ROUNDS):
        run("round", "H1", "bob", *ALL)
    run("attack", "H1", "bob", "prior", "a 2024 paper shows the opposite", "--test", "its table 2")
    assert "contested" not in capsys.readouterr().out


def test_the_brief_leaves_out_the_proposers_reasons(run, capsys):
    run("revise", "H1", "ann", "my private reasoning", "--claim", "x lowers y a little")
    capsys.readouterr()
    run("brief", "H1")
    out = capsys.readouterr().out
    assert "x lowers y a little" in out and "private" not in out and all(f"- {k}:" in out for k in hy.KINDS)
