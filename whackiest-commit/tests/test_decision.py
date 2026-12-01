import pytest

from whackiest_commit.collector import StagedChange, collect
from whackiest_commit.config import Config, ConfigError, config_from_dict, load_config
from whackiest_commit.decision import DOMINANT, MIXED, UNKNOWN, analyze, decide, file_weight
from whackiest_commit.scoring import FileVerdict


def ch(path, n, status="M"):
    """A change with n added lines."""
    return StagedChange(path=path, status=status, lines_added=n)


def v(category, weight=None):
    return FileVerdict(path="", category=category, source="override" if weight else "score", weight=weight)


def run(spec, cfg=None):
    """spec: [(path, category, lines)] or [(path, category, lines, locked_weight)]"""
    changes = [ch(p, n) for p, _c, n, *_ in spec]
    verdicts = [v(c, rest[0] if rest else None) for _p, c, _n, *rest in spec]
    return decide(changes, verdicts, cfg)


def pct(d):
    return {c: round(s * 100, 1) for c, s in d.shares.items()}


# the worked example: a feature, a fix, tests, docs and a lockfile
WORKED = [
    ("backend/app/export.py", "whack", 300),
    ("backend/app/score.py", "unbreak", 40),
    ("backend/tests/test_export.py", "checkpoint", 12),
    ("docs/export.md", "scribble", 6),
    ("backend/uv.lock", "blueprint", 5000, 2.0),
]


def test_worked_example_reproduces_to_one_decimal():
    d = run(WORKED)
    assert pct(d) == {"whack": 35.4, "unbreak": 24.4, "checkpoint": 18.0, "scribble": 14.6, "blueprint": 7.7}
    assert d.verdict == MIXED


def test_worked_example_has_five_groups_in_dependency_order():
    d = run(WORKED)
    assert [g.category for g in d.groups] == ["blueprint", "whack", "unbreak", "checkpoint", "scribble"]
    assert [g.files for g in d.groups] == [
        ["backend/uv.lock"], ["backend/app/export.py"], ["backend/app/score.py"],
        ["backend/tests/test_export.py"], ["docs/export.md"],
    ]


def test_worked_example_small_docs_group_survives_because_it_has_six_lines():
    # 14.6% is under the 15% line, but 6 lines is more than the 5-line noise limit
    assert run(WORKED).groups[-1].category == "scribble"
    shrunk = [WORKED[0], WORKED[1], WORKED[2], ("docs/export.md", "scribble", 5), WORKED[4]]
    d = run(shrunk)
    assert "scribble" not in [g.category for g in d.groups]
    assert d.groups[1].category == "whack" and d.groups[1].folded == ["docs/export.md"]


def test_worked_example_through_the_whole_pipeline(make_repo):
    r = make_repo()
    r.write("backend/app/main.py", "def keep():\n    pass\n")
    r.write("backend/uv.lock", "".join(f'name = "p{i}"\n' for i in range(60)))
    r.write("README.md", "# x\n")
    r.stage("backend", "README.md")
    r.commit("base")
    r.write("backend/app/export.py", "".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(150)))  # 300 lines
    r.write("backend/tests/test_export.py", "def test_a():\n    assert 1\n" * 6)
    r.write("docs/export.md", "# Export\n\nsix\nlines\nof\ndocs\n")
    r.write("backend/uv.lock", "".join(f'name = "q{i}"\n' for i in range(80)))
    r.stage("backend", "docs")
    d = analyze(collect(r.path))
    cats = [g.category for g in d.groups]
    assert d.verdict == MIXED
    assert cats == ["blueprint", "whack", "checkpoint", "scribble"]
    assert d.groups[0].files == ["backend/uv.lock"] and d.groups[0].weight == 2.0
    assert d.groups[1].files == ["backend/app/export.py"]


# --- the log formula -------------------------------------------------------------------


def test_big_file_plus_small_fix_proves_the_log_formula():
    d = run([("big.py", "whack", 1000), ("fix.py", "unbreak", 20)])
    assert pct(d) == {"whack": 67.0, "unbreak": 33.0}
    assert d.verdict == MIXED and len(d.groups) == 2


def test_weight_is_one_plus_log2_of_one_plus_lines():
    assert file_weight(ch("a", 0), v("whack"), Config()) == 1.0
    assert file_weight(ch("a", 7), v("whack"), Config()) == 4.0
    assert file_weight(ch("a", 1023), v("whack"), Config()) == 11.0


def test_changed_lines_include_removals():
    c = StagedChange(path="a", status="M", lines_added=3, lines_removed=4)
    assert file_weight(c, v("whack"), Config()) == 4.0


def test_sqrt_formula_is_available_for_tuning():
    assert file_weight(ch("a", 9), v("whack"), Config(weight_formula="sqrt")) == 4.0
    with pytest.raises(ConfigError):
        config_from_dict({"weight_formula": "cube"})


def test_points_never_enter_the_shares():
    # two files, same lines, different categories: equal shares regardless of how confident scoring was
    d = run([("a", "whack", 10), ("b", "unbreak", 10)])
    assert pct(d) == {"whack": 50.0, "unbreak": 50.0}


# --- locked files ---------------------------------------------------------------------------


def test_lockfile_with_5000_lines_still_weighs_two():
    d = run([("package-lock.json", "blueprint", 5000, 2.0)])
    assert d.totals["blueprint"] == 2.0
    d = run([("a.py", "whack", 7), ("package-lock.json", "blueprint", 5000, 2.0)])
    assert d.totals == {"whack": 4.0, "blueprint": 2.0}
    assert pct(d) == {"whack": 66.7, "blueprint": 33.3}


def test_locked_weight_through_the_real_override(make_repo):
    r = make_repo()
    r.write("package-lock.json", "".join(f'"p{i}": 1,\n' for i in range(5000)))
    r.write("app.py", "def run():\n    pass\n" * 4)
    r.stage("package-lock.json", "app.py")
    d = analyze(collect(r.path))
    assert d.totals["blueprint"] == 2.0 and d.lines["blueprint"] == 5000


# --- dominant, mixed, noise ----------------------------------------------------------------------


def test_one_category_at_75_percent_is_dominant():
    # weights 1+log2(1+n): 15 lines -> 5.0; 5 lines -> 3.58 ; 75% needs a clear majority
    d = run([("a.py", "whack", 255), ("b.py", "whack", 255), ("c.py", "unbreak", 15)])
    assert d.shares["whack"] > 0.75 and d.verdict == DOMINANT
    assert len(d.groups) == 1 and d.groups[0].category == "whack"
    assert d.groups[0].files == ["a.py", "b.py", "c.py"]  # everything is in the one commit
    assert d.groups[0].minor == {"unbreak": ["c.py"]}  # ...and the minor category is mentioned


def test_exactly_at_the_dominant_threshold_counts():
    d = run([("a", "whack", 7), ("b", "unbreak", 1)], Config(share_dominant=4 / 6))  # weights 4 and 2
    assert d.verdict == DOMINANT


def test_two_categories_over_fifteen_percent_is_mixed():
    d = run([("a", "whack", 60), ("b", "unbreak", 30)])
    assert d.verdict == MIXED and [g.category for g in d.groups] == ["whack", "unbreak"]


def test_three_line_minor_change_is_noise_and_folds_into_the_dominant_group():
    d = run([("a", "whack", 300), ("a2", "whack", 300), ("b", "unbreak", 200), ("c", "scribble", 3)])
    assert d.shares["scribble"] < 0.15 and d.shares["whack"] < 0.7  # the precondition: really noise, really mixed
    assert d.verdict == MIXED and [g.category for g in d.groups] == ["whack", "unbreak"]
    assert d.groups[0].files == ["a", "a2", "c"] and d.groups[0].folded == ["c"]


def test_noise_folds_into_the_largest_group_not_the_first_in_order():
    d = run([("a", "whack", 10), ("b", "unbreak", 300), ("b2", "unbreak", 30), ("c", "scribble", 2)])
    assert d.shares["scribble"] < 0.15 and d.shares["whack"] >= 0.15 and d.shares["unbreak"] < 0.7
    unbreak = next(g for g in d.groups if g.category == "unbreak")
    assert unbreak.files == ["b", "b2", "c"] and d.groups[0].files == ["a"]


def test_noise_that_leaves_one_group_is_a_single_dominant_commit():
    spec = [(f"w{i}", "whack", 300) for i in range(3)]
    spec += [(f"n_{c}", c, 5) for c in ("unbreak", "scribble", "checkpoint", "polish", "experiment")]
    d = run(spec)
    assert d.shares["whack"] < 0.7 and all(s < 0.15 for c, s in d.shares.items() if c != "whack")
    assert d.verdict == DOMINANT and len(d.groups) == 1
    assert len(d.groups[0].files) == 8 and len(d.groups[0].folded) == 5


def test_a_small_category_with_more_than_five_lines_is_not_noise():
    d = run([("a", "whack", 300), ("a2", "whack", 300), ("b", "unbreak", 200), ("c", "scribble", 6)])
    assert d.shares["scribble"] < 0.15
    assert [g.category for g in d.groups] == ["whack", "unbreak", "scribble"]


def test_a_big_share_is_never_noise_even_with_few_lines():
    d = run([("a", "whack", 5), ("b", "unbreak", 4)])  # each far over 15% with <= 5 lines
    assert d.verdict == MIXED and len(d.groups) == 2


def test_all_nine_categories_are_ordered_by_dependency():
    cats = ["scribble", "experiment", "polish", "checkpoint", "tune", "brainwave", "unbreak", "whack", "blueprint"]
    d = run([(f"f_{c}", c, 40) for c in cats])
    assert d.verdict == MIXED
    assert [g.category for g in d.groups] == [
        "blueprint", "whack", "unbreak", "brainwave", "tune", "polish", "experiment", "checkpoint", "scribble"
    ]


def test_shares_sum_to_one():
    d = run(WORKED)
    assert sum(d.shares.values()) == pytest.approx(1.0)
    assert sum(g.share for g in d.groups) == pytest.approx(1.0)


# --- unknown and uncertain files -----------------------------------------------------------------


def test_all_files_uncertain_is_unknown():
    d = run([("a", None, 10), ("b", None, 20)])
    assert d.verdict == UNKNOWN and d.groups == [] and d.unresolved == ["a", "b"]


def test_no_files_is_unknown():
    assert decide([], []).verdict == UNKNOWN


def test_uncertain_files_carry_no_share_and_join_a_group():
    d = run([("a", "whack", 60), ("b", "unbreak", 30), ("c", None, 500)])
    assert set(d.shares) == {"whack", "unbreak"} and sum(d.shares.values()) == pytest.approx(1.0)
    assert d.unresolved == ["c"]
    heaviest = d.groups[0]
    assert "c" in heaviest.files and heaviest.guessed == ["c"]


def test_uncertain_file_goes_to_the_group_of_its_best_guess():
    from whackiest_commit.scoring import score

    body = "".join(f"x{i} = {i}\n" for i in range(8))
    old = "".join(f"if flag_{i}: return {i * 31}\n" for i in range(8))
    uncertain = StagedChange(path="ui/mod.swift", status="M", lines_added=8, lines_removed=8,
                             added_text=body.strip(), removed_text=old.strip())
    s = score(uncertain)
    assert s.uncertain and s.leader == "polish"
    changes = [ch("a", 60), ch("b", 40), uncertain]
    verdicts = [v("whack"), v("unbreak"), FileVerdict("ui/mod.swift", None, "score", score=s)]
    d = decide(changes, verdicts)
    assert [g.category for g in d.groups] == ["whack", "unbreak"]  # no polish group exists...
    assert "ui/mod.swift" in d.groups[0].files  # ...so it joins the heaviest one
    verdicts[1] = v("polish")
    d = decide(changes, verdicts)
    polish = next(g for g in d.groups if g.category == "polish")
    assert polish.guessed == ["ui/mod.swift"]  # a polish group exists: the guess lands there


# --- config -------------------------------------------------------------------------------------------------


def test_changing_a_threshold_in_yaml_changes_the_verdict(repo):
    spec = [("big.py", "whack", 1000), ("fix.py", "unbreak", 20)]  # 67% / 33%
    assert run(spec, load_config(repo.path)).verdict == MIXED
    repo.write(".whackiest.yaml", "share_dominant: 0.6\n")
    assert run(spec, load_config(repo.path)).verdict == DOMINANT
    repo.write(".whackiest.yaml", "share_mixed: 0.4\nnoise_max_lines: 25\n")  # 33% < 40% and 20 lines <= 25: noise
    assert run(spec, load_config(repo.path)).verdict == DOMINANT


def test_noise_limit_comes_from_config():
    spec = [("a", "whack", 300), ("a2", "whack", 300), ("b", "unbreak", 200), ("c", "scribble", 8)]
    assert run(spec).shares["scribble"] < 0.15
    assert len(run(spec).groups) == 3
    assert len(run(spec, Config(noise_max_lines=10)).groups) == 2


def test_min_group_lines_folds_small_groups_into_a_neighbour():
    spec = [("a", "whack", 100), ("b", "unbreak", 60), ("c", "scribble", 12)]
    assert len(run(spec).groups) == 3
    d = run(spec, Config(min_group_lines=20))
    assert [g.category for g in d.groups] == ["whack", "unbreak"]
    assert "c" in d.groups[1].files and d.groups[1].folded == ["c"]  # the heavier neighbour: unbreak
    assert run(spec, Config(min_group_lines=1000)).verdict == DOMINANT  # everything merges into one


def test_group_order_comes_from_config():
    cfg = Config(group_order=["scribble", "checkpoint", "polish", "experiment", "tune",
                              "brainwave", "unbreak", "whack", "blueprint"])
    d = run([("a", "whack", 40), ("b", "scribble", 40)], cfg)
    assert [g.category for g in d.groups] == ["scribble", "whack"]


def test_breakdown_lists_shares_biggest_first():
    lines = run(WORKED).breakdown()
    assert lines[0].startswith("whack") and "35.4%" in lines[0]
    assert lines[-1].startswith("blueprint") and "7.7%" in lines[-1]


# --- end to end with real git ----------------------------------------------------------------------------------


def test_docs_only_commit_is_dominant_scribble(docs_repo):
    r = docs_repo
    r.write("README.md", "# Handbook\n\nMore.\n")
    r.write("docs/guide.rst", "Guide\n=====\n\nNew.\n")
    r.stage("README.md", "docs")
    d = analyze(collect(r.path))
    assert d.verdict == DOMINANT and d.groups[0].category == "scribble"
    assert d.groups[0].files == ["README.md", "docs/guide.rst"]


def test_web_app_feature_tests_and_docs(web_app_repo):
    r = web_app_repo
    r.write("backend/app/export.py", "".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(40)))
    r.write("tests/test_export.py", "".join(f"def test_{i}():\n    assert {i} == {i}\n" for i in range(30)))
    r.write("README.md", "# Shop\n\nNow with export.\n")
    r.stage("backend", "tests", "README.md")
    d = analyze(collect(r.path), branch="feature/export")
    assert d.verdict == MIXED
    assert [g.category for g in d.groups][:2] == ["whack", "checkpoint"]
    assert d.groups[0].files == ["backend/app/export.py"]


def test_secrets_flag_is_carried_into_the_decision(repo):
    repo.write("app.py", 'KEY = "' + "AKIA" + 'IOSFODNN7EXAMPLE"\n')
    repo.stage("app.py")
    assert analyze(collect(repo.path)).h7
