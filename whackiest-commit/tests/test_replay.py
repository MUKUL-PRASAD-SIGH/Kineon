import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

from whackiest_commit.collector import collect_commit
from whackiest_commit.config import Config
from whackiest_commit.replay import label_from_subject, load_labels, replay

EVAL = Path(__file__).resolve().parent.parent / "eval"


@pytest.mark.parametrize("subject, label", [
    ("whack: add login", "whack"), ("scribble: update readme", "scribble"), ("feat(ios): screens", "whack"),
    ("fix: crash", "unbreak"), ("docs(plan): tasks", "scribble"), ("test: cover x", "checkpoint"), ("perf: cache", "tune"),
    ("refactor!: split module", "blueprint"), ("chore: ignore bin", "blueprint"), ("style: tabs", "polish"),
    ("Add the thing", None), ("Merge pull request #1", None), ("random: words", None),
])
def test_label_from_subject(subject, label):
    assert label_from_subject(subject) == label


def test_load_labels_rejects_unknown_labels(tmp_path):
    f = tmp_path / "l.csv"
    f.write_text("commit,label\nabc,whack\n")
    assert load_labels(f) == {"abc": "whack"}
    f.write_text("commit,label\nabc,feature\n")
    with pytest.raises(ValueError, match="unknown label"):
        load_labels(f)


def history(make_repo):
    r = make_repo()
    r.write("README.md", "# Project\n\nA project.\n")
    r.stage("README.md")
    r.commit("scribble: add the readme")  # root commit
    r.write("src/export.py", "".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(30)))
    r.stage("src")
    r.commit("feat: add export")
    r.write("tests/test_export.py", "def test_a():\n    assert 1\n")
    r.stage("tests")
    r.commit("test: cover export")
    r.write("src/export.py", r.path.joinpath("src/export.py").read_text().replace("return x + 3\n", "return x + 4\n"))
    r.stage("src")
    r.commit("fix: off by one in f3")
    r.write("docs/guide.md", "# Guide\n")
    r.stage("docs")
    r.commit("docs: add a guide")
    r.write("app/routes.py", "@app.get('/x')\ndef x():\n    return 1\n")
    r.stage("app")
    r.commit("docs: misleading subject on a code change")  # the classifier must not read the subject
    r.write("notes.txt", "x\n")
    r.stage("notes.txt")
    r.commit("Just some notes")  # no recognisable prefix: unlabelled
    return r


def test_replay_reports_accuracy_confusion_misses_and_verdicts(make_repo):
    r = history(make_repo)
    report = replay(r.path, since=50)
    by_subject = {x.subject: x for x in report.results}
    assert len(report.results) == 7 and len(report.scored) == 6
    assert by_subject["scribble: add the readme"].predicted == "scribble"  # the root commit works
    assert by_subject["feat: add export"].predicted == "whack"
    assert by_subject["test: cover export"].predicted == "checkpoint"
    assert by_subject["docs: add a guide"].predicted == "scribble"
    misleading = by_subject["docs: misleading subject on a code change"]
    assert misleading.label == "scribble" and misleading.predicted == "whack" and not misleading.correct
    assert misleading.signals and "app/routes.py" in misleading.signals[0]
    assert by_subject["Just some notes"].label is None
    assert 0 < report.accuracy < 1
    matrix = report.confusion()
    assert matrix["scribble"]["whack"] >= 1 and sum(map(sum, (row.values() for row in matrix.values()))) == 6
    assert sum(report.verdict_counts().values()) == 7
    text = report.format()
    assert "Accuracy:" in text and "Confusion matrix" in text and "Misses" in text and "split rate" in text
    data = json.loads(json.dumps(report.to_dict()))
    assert data["labelled"] == 6 and data["misses"]


def test_replay_with_a_labels_file_replays_only_those_commits(make_repo, tmp_path):
    r = history(make_repo)
    revs = r.git("log", "--format=%H").split()
    labels = tmp_path / "labels.csv"
    with open(labels, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["commit", "label"])
        w.writerow([revs[0], "experiment"])  # the notes commit, labelled by hand
        w.writerow([revs[1], "whack"])  # the misleading-subject commit, labelled correctly by hand
        w.writerow(["0" * 40, "whack"])  # not in this repository: skipped
    report = replay(r.path, labels=load_labels(labels), only_labelled=True)
    assert len(report.results) == 2
    assert {x.label for x in report.results} == {"experiment", "whack"}
    assert [x for x in report.results if x.label == "whack"][0].correct


def test_collect_commit_matches_the_commit(make_repo):
    r = history(make_repo)
    first = r.git("rev-list", "--max-parents=0", "HEAD").strip()
    [c] = collect_commit(r.path, first)
    assert (c.path, c.status) == ("README.md", "A")
    fix = [c for c in collect_commit(r.path, "HEAD~3")]
    assert fix[0].path == "src/export.py" and fix[0].lines_added == 1 and fix[0].lines_removed == 1


def test_whack_replay_on_a_repository_with_50_commits(make_repo):
    r = make_repo()
    kinds = [("docs/p{}.md", "# p{}\n", "docs: page {}"), ("src/m{}.py", "def m{}():\n    return 1\n", "feat: module {}"),
             ("tests/test_{}.py", "def test_{}():\n    assert 1\n", "test: case {}")]
    for i in range(50):
        path, body, subject = kinds[i % 3]
        r.write(path.format(i), body.format(i, i))
        r.stage(path.format(i))
        r.commit(subject.format(i))
    out = subprocess.run([sys.executable, "-m", "whackiest_commit.cli", "replay", str(r.path), "--since", "50"],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "Replayed 50 commit(s); 50 with a label." in out.stdout and "Accuracy: 100.0%" in out.stdout
    js = subprocess.run([sys.executable, "-m", "whackiest_commit.cli", "replay", str(r.path), "--since", "10", "--json"],
                        capture_output=True, text=True)
    assert json.loads(js.stdout)["commits"] == 10
    nokey = subprocess.run([sys.executable, "-m", "whackiest_commit.cli", "replay", str(r.path), "--since", "3", "--llm"],
                           capture_output=True, text=True)
    assert nokey.returncode == 0 and "running rules only" in nokey.stderr


def test_replay_errors_are_reported(tmp_path):
    out = subprocess.run([sys.executable, "-m", "whackiest_commit.cli", "replay", str(tmp_path)], capture_output=True, text=True)
    assert out.returncode == 1 and "whack replay:" in out.stderr


# --------------------------------------------------------------------------- the labelled set and the regression guard


def test_the_labelled_set_has_at_least_40_commits_and_valid_labels():
    labels = load_labels(EVAL / "labels.csv")
    assert len(labels) >= 40
    assert all(len(h) == 40 for h in labels)


def test_accuracy_on_the_labelled_set_does_not_drop_below_the_baseline():
    repo = EVAL.parent.parent
    labels = load_labels(EVAL / "labels.csv")
    present = [h for h in labels if subprocess.run(["git", "cat-file", "-e", f"{h}^{{commit}}"], cwd=repo,
                                                  capture_output=True).returncode == 0]
    if len(present) < 40:
        pytest.skip("the labelled commits are not in this clone (shallow clone or a different repository)")
    baseline = json.loads((EVAL / "baseline.json").read_text())
    report = replay(repo, labels=labels, only_labelled=True, cfg=Config())
    floor = baseline["rules_only"]["correct"] / baseline["rules_only"]["labelled"]  # exact, not the rounded figure
    assert report.accuracy >= floor - 1e-9, report.format()
