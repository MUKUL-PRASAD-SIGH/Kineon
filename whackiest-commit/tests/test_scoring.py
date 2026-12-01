import time

import pytest

from whackiest_commit.collector import StagedChange, collect
from whackiest_commit.config import Config, ConfigError, config_from_dict
from whackiest_commit.overrides import OverrideContext
from whackiest_commit.scoring import (
    CATEGORIES, ScoringContext, classify_file, comment_line_count, extract_symbols, score,
)


def d(path, added="", removed="", status="M", **kw):
    """A StagedChange built from small hand-written diff text (one line per row)."""
    a = [ln for ln in added.split("\n") if ln != ""]
    r = [ln for ln in removed.split("\n") if ln != ""]
    return StagedChange(
        path=path, status=status, lines_added=len(a), lines_removed=len(r),
        added_text="\n".join(a), removed_text="\n".join(r), **kw,
    )


def lines(prefix, n):
    return "\n".join(f"{prefix}{i} = {i}" for i in range(n))


# --------------------------------------------------------------------------- every category wins

SAMPLES = [
    # whack
    ("whack", d("backend/app/export.py", "import csv\n@app.get('/v1/export')\ndef export_csv(pid):\n    return build(pid)\nclass Exporter:\n    pass", status="A")),
    ("whack", d("ios/Sources/Streak.swift", "struct Streak {\n    func current() -> Int { 0 }\n}", status="A")),
    ("whack", d("backend/app/auth.py", "def register(email, password):\n    return create(email)\ndef login(email):\n    return find(email)", "")),
    # unbreak
    ("unbreak", d("backend/app/score.py", "    if window is not None and len(window) > 0:", "    if len(window) > 0:")),
    ("unbreak", d("app/store.py", "    try:\n        save(x)\n    except ValueError:\n        log('fix: crash on empty')", "    save(x)")),
    ("unbreak", d("web/api.kt", "    if (user == null) return\n    val n = items.size - 1", "    val n = items.size")),
    # tune
    ("tune", d("backend/app/baseline.py", "from functools import lru_cache\n@lru_cache(maxsize=256)\ndef median(key):  # cached, faster\n    return compute(key)", "def median(key):\n    return compute(key)")),
    ("tune", d("app/load.py", "    for chunk in batched(rows, 500):  # batch inserts for throughput\n        pool.map(insert, chunk)", "    for row in rows:\n        insert(row)")),
    ("tune", d("backend/app/bench_helpers.py", "# optimise: parallel and lazy evaluation\nresults = parallel_map(f, xs)", "results = [f(x) for x in xs]")),
    # polish
    ("polish", d("ios/TremorTrack/Patient/HomeView.swift", 'Text("Hi").font(.title).foregroundColor(.blue).padding(16)')),
    ("polish", d("android/app/src/main/res/values/colors.xml", '<color name="brand">#12AB34</color>')),
    ("polish", d("android/app/ui/GuardianScreen.kt", "Modifier.padding(16.dp).fillMaxWidth()")),
    # brainwave
    ("brainwave", d("backend/app/sense/train.py", "import torch\nmodel.fit(X_train, y_train)\nloss = criterion(out, y)")),
    ("brainwave", d("notebooks/kineon_training.ipynb", '"import xgboost", "accuracy = recall"')),
    ("brainwave", d("backend/app/features.py", "from sklearn.metrics import f1_score\nlabels = dataset.labels")),
    # blueprint
    ("blueprint", d("backend/Dockerfile", "FROM python:3.12\nRUN pip install uv")),
    ("blueprint", d("pyproject.toml", 'dependencies = ["httpx"]')),
    ("blueprint", d("ios/project.yml", "targets:\n  Watch:\n    type: application")),
    # scribble
    ("scribble", d("backend/app/calm.py", '# Calm Mode rules\n# explain why the threshold is 3\n"""Decide when to start."""', "# rules")),
    ("scribble", d("app/main.py", "    # usage example: see the guide\n    # note the typo fix", "    # usag")),
    ("scribble", d("src/lib.kt", "/** Returns the baseline.\n * @param id the patient\n * @return the median */", "// baseline")),
    # experiment
    ("experiment", d("scratch_ideas.py", "# TODO: not sure, trying this out\nprint(x)\n# def old(): pass")),
    ("experiment", d("wip_model.py", "# hack for now\nprint(df)\nbreakpoint()")),
    ("experiment", d("demo_try.py", "# quick and dirty prototype, just trying\nprint(1)")),
    # checkpoint
    ("checkpoint", d("backend/tests_support/fixtures/data.py", "def make():\n    return fake_window(seeded=True)")),
    ("checkpoint", d("app/mocks/client.py", "class FakeClient:\n    def get(self): return stub_response()")),
    ("checkpoint", d("src/check.py", "    assert value == 3\n    expect(x).toBe(1)\n    mock.patch('a')\n    import pytest")),
]


@pytest.mark.parametrize("expected, change", SAMPLES, ids=[f"{e}-{c.path}" for e, c in SAMPLES])
def test_clear_examples_win(expected, change):
    result = score(change)
    assert result.category == expected, (result.points, result.explain())
    assert result.points[expected] >= 5 and result.lead >= 2


def test_all_nine_categories_have_at_least_three_samples():
    from collections import Counter

    counts = Counter(e for e, _ in SAMPLES)
    assert set(counts) == set(CATEGORIES) and min(counts.values()) >= 3


def test_exact_points_for_a_polish_view():
    r = score(SAMPLES[9][1])
    assert r.points["polish"] == 10 + 2 + 2 + 2  # strong path + colour + spacing + typography
    assert [s.kind for s in r.signals if s.category == "polish"] == ["path", "keyword", "keyword", "keyword"]
    assert sum(r.points.values()) == r.points["polish"]


def test_exact_points_for_a_dockerfile():
    r = score(d("backend/Dockerfile", "FROM python:3.12\nRUN pip install uv"))
    assert r.points["blueprint"] == 10 + 2  # strong path + config/dependencies keyword


def test_exact_points_for_a_new_endpoint_file():
    r = score(SAMPLES[0][1])
    # keywords: new function, new class, route (+2 each); structure: new symbols (+4), new file (+4)
    assert r.points["whack"] == 2 + 2 + 2 + 4 + 4


# --------------------------------------------------------------------------- keyword rules


def test_keyword_cap_is_six_per_category():
    text = "\n".join(
        ["colour = 1", "padding = 2", "font = 3", "<div>", "animation = 4", "logo = 5", "accessibility = 6"]
        + ["colour padding font animation logo accessibility"] * 10  # ten more hits of the same words
    )
    r = score(d("notes/palette.dat", text))
    keywords = [s for s in r.signals if s.kind == "keyword" and s.category == "polish"]
    assert len(keywords) == 3 and sum(s.points for s in keywords) == 6  # scanning stops at the cap
    assert r.points["polish"] == 6


def test_repeating_one_keyword_counts_once():
    r = score(d("notes/x.dat", "\n".join(["cache the thing"] * 10)))
    assert r.points["tune"] == 2


def test_keywords_on_removed_lines_score_nothing():
    r = score(d("notes/x.dat", "plain = 1", "cache = 1\nfix the crash\nimport torch\nassert x"))
    assert [s for s in r.signals if s.kind == "keyword"] == []
    assert r.points["tune"] == r.points["brainwave"] == r.points["checkpoint"] == 0


def test_the_same_keyword_on_an_added_line_does_score():
    r = score(d("notes/x.dat", "cache = 1"))
    assert r.points["tune"] == 2


# --------------------------------------------------------------------------- uncertain


def test_four_points_is_uncertain():
    r = score(d("src/mod.py", lines("x", 8), lines("y", 8)))  # refactor shape only: +4
    assert r.points["blueprint"] == 4 and r.leader == "blueprint"
    assert r.category is None and r.uncertain


def test_five_points_is_enough():
    r = score(d("package.json", '"x": 1'))  # medium manifest path: +5
    assert r.points["blueprint"] == 5 and r.category == "blueprint"


def test_a_lead_of_one_is_uncertain():
    r = score(d("ui/mod.swift", lines("x", 8), lines("y", 8)))  # polish +5 (ui/), blueprint +4
    assert (r.points["polish"], r.points["blueprint"]) == (5, 4)
    assert r.lead == 1 and r.uncertain and r.leader == "polish"


def test_a_lead_of_two_is_enough():
    r = score(d("ui/mod.swift", lines("x", 8) + "\npadding = 1", lines("y", 8)))  # polish 5+2, blueprint 4
    assert (r.points["polish"], r.points["blueprint"]) == (7, 4)
    assert r.category == "polish"


def test_nothing_known_is_uncertain_with_zero_points():
    r = score(d("data/blob.dat", "abc"))
    assert r.uncertain and sum(r.points.values()) == 0


# --------------------------------------------------------------------------- ties and disambiguation


def test_equal_scores_are_ordered_by_the_tie_break_priority():
    r = score(d("ui/models/blob.dat", "abc"))  # polish +5 (ui/) and brainwave +5 (models/)
    assert r.points["polish"] == r.points["brainwave"] == 5
    assert r.ranking.index("brainwave") < r.ranking.index("polish")
    assert r.leader == "brainwave" and r.uncertain  # a tie is never a confident verdict


def test_the_priority_order_comes_from_config():
    cfg = Config(tie_break_order=["polish", "unbreak", "whack", "brainwave", "tune",
                                  "blueprint", "checkpoint", "experiment", "scribble"])
    r = score(d("ui/models/blob.dat", "abc"), ScoringContext(cfg=cfg))
    assert r.leader == "polish"


def test_full_priority_order_for_equal_scores():
    # every category given 5 points through the branch hint plus a medium path is too fiddly,
    # so check the sort directly with a context where all points are zero.
    r = score(d("data/blob.dat", "abc"))
    assert r.ranking == ["unbreak", "whack", "brainwave", "tune", "blueprint",
                         "polish", "checkpoint", "experiment", "scribble"]


def test_null_guard_plus_cache_resolves_to_unbreak():
    change = d(
        "backend/app/baseline.py",
        "    if user is None:\n"
        "        raise ValueError('no user')\n"
        "    cached = lru_cache(compute)\n"
        "    batch = list(chunks)",
        "    cached = compute",
    )
    r = score(change)
    assert (r.points["unbreak"], r.points["tune"]) == (6, 6)  # a dead heat...
    assert r.category == "unbreak" and r.resolved_by == "disambiguation"  # ...settled by the evidence


def test_new_capability_plus_speed_wording_resolves_to_whack():
    change = d("backend/app/stats.py", "def summary(pid):\n    return pid  # cache it, batch it, faster")
    r = score(change)
    assert (r.points["whack"], r.points["tune"]) == (6, 6)
    assert r.category == "whack" and r.resolved_by == "disambiguation"


def test_speed_only_evidence_resolves_to_tune():
    # path nudges unbreak (+5, no evidence tag); the diff itself only shows speed-up evidence
    r = score(d("hotfix_notes.dat", "cache = 1\nbatch = 2\nfaster = 3", "slow = 1"))
    assert (r.points["unbreak"], r.points["tune"]) == (7, 8)
    assert r.category == "tune" and r.resolved_by == "disambiguation"


def test_a_clear_lead_needs_no_disambiguation():
    r = score(SAMPLES[6][1])
    assert r.category == "tune" and r.resolved_by is None


def test_disambiguation_does_not_cross_into_other_categories():
    r = score(d("ui/hotfix.swift", "abc"))  # unbreak +5 (hotfix path) ties polish +5 (ui/)
    assert r.points["unbreak"] == r.points["polish"] == 5
    assert r.uncertain  # polish is outside whack/unbreak/tune, so evidence cannot decide


# --------------------------------------------------------------------------- structure


def test_comment_only_change_in_code_is_scribble():
    r = score(d("backend/app/score.py", "# explain the 3 Hz floor\n# see the guide", "# old note"))
    assert r.category == "scribble"
    assert any("comments" in s.label for s in r.signals)


def test_a_mostly_code_change_is_not_comment_only():
    r = score(d("backend/app/score.py", "# note\nx = 1\ny = 2\nz = 3"))
    assert not any("comments" in s.label for s in r.signals)


def test_refactor_shape_requires_balanced_sides():
    assert score(d("a/x.py", lines("n", 10), lines("o", 10))).points["blueprint"] == 4
    assert score(d("a/x.py", lines("n", 10), lines("o", 6))).points["blueprint"] == 0  # 40% apart
    assert score(d("a/x.py", lines("n", 10), lines("o", 7))).points["blueprint"] == 4  # within 30%


def test_refactor_shape_needs_a_minimum_size():
    assert score(d("a/x.py", lines("n", 3), lines("o", 3))).points["blueprint"] == 0


def test_new_public_symbols_break_the_refactor_shape():
    added = "def brand_new():\n    pass\n" + lines("n", 8)
    r = score(d("a/x.py", added, lines("o", 10)))
    assert r.points["blueprint"] == 0 and r.features["new_public_symbols"] == ["brand_new"]


def test_private_symbols_do_not_count_as_new_public():
    assert extract_symbols("def _helper():\n  pass\nprivate func secret() {}\nclass _Hidden:\n  pass") == set()
    assert extract_symbols("def run():\n  pass\nclass Thing:\n  pass\nfunc go() {}\nfun load() {}") == {"run", "Thing", "go", "load"}


def test_deleted_file_is_a_blueprint_signal():
    r = score(d("old/legacy.py", "", lines("o", 12), status="D"))
    assert r.points["blueprint"] == 4


def test_removing_code_without_adding_any():
    r = score(d("old/legacy.py", "", lines("o", 5)))
    assert r.points["blueprint"] == 2


def test_renamed_with_edits_gets_a_weak_blueprint_signal():
    r = score(d("b.py", "x = 1", "x = 2", status="R", old_path="a.py", similarity=70))
    assert r.points["blueprint"] == 2


def test_small_in_place_edit_leans_unbreak():
    r = score(d("a/x.py", "limit = 10", "limit = 100"))
    assert r.points["unbreak"] == 2


def test_binary_files_score_without_text():
    r = score(StagedChange(path="data_science/model.bin", status="M", is_binary=True))
    assert r.points["brainwave"] == 5 and r.category == "brainwave"


def test_comment_line_counting():
    assert comment_line_count(["# a", "x = 1", "// b", "  * c", "#include <x>", "#!/bin/sh"]) == 3
    assert comment_line_count(['"""', "docstring body", '"""', "code"]) == 3
    assert comment_line_count(['"""one line"""', "code"]) == 1


# --------------------------------------------------------------------------- branch and role hints


def test_branch_hint_adds_three_but_is_never_enough_alone():
    base = score(d("data/blob.dat", "abc"))
    for branch, cat in [("fix/login", "unbreak"), ("feature/qr", "whack"), ("experiment/x", "experiment"),
                        ("perf/cache", "tune"), ("docs/readme", "scribble")]:
        r = score(d("data/blob.dat", "abc"), ScoringContext(branch=branch))
        assert r.points[cat] == base.points[cat] + 3 and r.uncertain
        assert any(s.kind == "branch" for s in r.signals)


def test_branch_hint_can_tip_a_borderline_file():
    change = d("a/x.py", "limit = 10", "limit = 100")  # unbreak +2 from the small edit
    assert score(change).uncertain
    assert score(change, ScoringContext(branch="fix/limit")).category == "unbreak"  # 2 + 3


def test_unrelated_branch_names_give_no_hint():
    r = score(d("data/blob.dat", "abc"), ScoringContext(branch="split/main-20261201-1200"))
    assert sum(r.points.values()) == 0
    assert sum(score(d("data/blob.dat", "abc"), ScoringContext(branch="fixture-cleanup")).points.values()) == 0


def test_role_hint_adds_four():
    change = d("data_science/blob.dat", "abc")
    before = score(change)
    after = score(change, ScoringContext(roles={"data_science": "ml"}))
    assert after.points["brainwave"] == before.points["brainwave"] + 4
    assert any(s.kind == "role" for s in after.signals)


@pytest.mark.parametrize(
    "role, category",
    [("frontend", "polish"), ("ml", "brainwave"), ("tests", "checkpoint"), ("docs", "scribble"),
     ("infra", "blueprint"), ("experiments", "experiment")],
)
def test_every_role_maps_to_its_category(role, category):
    r = score(d("zone/blob.dat", "abc"), ScoringContext(roles={"zone": role}))
    assert r.points[category] == 4 and sum(r.points.values()) == 4


def test_backend_role_adds_nothing():
    r = score(d("api_zone/blob.dat", "abc"), ScoringContext(roles={"api_zone": "backend"}))
    assert sum(r.points.values()) == 0


def test_role_applies_to_nested_files_by_longest_prefix():
    ctx = ScoringContext(roles={"app": "backend", "app/ui": "frontend"})
    assert score(d("app/ui/deep/blob.dat", "abc"), ctx).points["polish"] >= 4
    assert sum(score(d("app/other/blob.dat", "abc"), ctx).points.values()) == 0


# --------------------------------------------------------------------------- config drives the points


def test_points_come_from_config():
    change = d("ios/TremorTrack/HomeView.swift", 'Text("a").padding(1)')
    default = score(change)
    cfg = Config(points_path_strong=20, points_keyword=3, points_keyword_cap=9)
    tuned = score(change, ScoringContext(cfg=cfg))
    assert default.points["polish"] == 10 + 2 + 2  # path + UI components + spacing
    assert tuned.points["polish"] == 20 + 3 + 3


def test_thresholds_come_from_config():
    change = d("package.json", '"x": 1')  # blueprint +5
    assert score(change).category == "blueprint"
    assert score(change, ScoringContext(cfg=Config(score_min=6))).uncertain
    close = d("ui/mod.swift", lines("x", 8) + "\npadding = 1", lines("y", 8))
    assert score(close).category == "polish"
    assert score(close, ScoringContext(cfg=Config(score_lead=4))).uncertain


def test_structural_points_come_from_config():
    r = score(d("a/x.py", lines("n", 8), lines("o", 8)), ScoringContext(cfg=Config(points_refactor=9)))
    assert r.points["blueprint"] == 9 and r.category == "blueprint"


def test_priority_lists_must_be_complete():
    with pytest.raises(ConfigError, match="each of the nine"):
        config_from_dict({"tie_break_order": ["whack", "unbreak"]})


# --------------------------------------------------------------------------- explanations


def test_explanations_name_the_signals_that_fired():
    r = score(SAMPLES[9][1], ScoringContext(branch="ui/home"))
    text = " | ".join(r.explain())
    assert "polish +10: UI view file" in text
    assert "polish +2: colour/theme" in text
    assert "polish +3: branch 'ui/home'" in text
    assert r.explain("whack") == []
    assert all(s.startswith("polish") for s in r.explain("polish"))


def test_explanation_for_a_refactor_mentions_the_shape():
    assert "refactor shape" in score(d("a/x.py", lines("n", 8), lines("o", 8))).explain()[0]


# --------------------------------------------------------------------------- glue and real git


def test_classify_file_prefers_overrides():
    v = classify_file(d("README.md", "x"))
    assert (v.category, v.source, v.rule) == ("scribble", "override", "H1")
    v = classify_file(d("package-lock.json", "x"))
    assert (v.category, v.rule, v.weight) == ("blueprint", "H4", 2.0)


def test_classify_file_falls_back_to_scoring():
    v = classify_file(d("backend/app/score.py", "    if x is not None and y > 0:", "    if y > 0:"))
    assert (v.category, v.source) == ("unbreak", "score") and v.score.points["unbreak"] >= 5


def test_classify_file_can_return_uncertain():
    v = classify_file(d("data/blob.dat", "abc"))
    assert v.category is None and v.source == "score"


def test_scoring_real_staged_changes(web_app_repo):
    r = web_app_repo
    r.write("backend/app/auth.py",
            "def login(user, password):\n    if user is not None and password:\n        return True\n    return False\n")
    r.write("backend/app/export.py", "def export(pid):\n    return pid\n\n\nclass Exporter:\n    pass\n")
    r.stage("backend")
    got = {c.path: classify_file(c, OverrideContext.build([c])).category for c in collect(r.path)}
    assert got["backend/app/export.py"] == "whack"
    assert got["backend/app/auth.py"] in ("unbreak", None)


def test_scoring_a_huge_diff_stays_fast():
    big = "\n".join(f"value_{i} = compute({i})  # padding" for i in range(60_000))
    start = time.perf_counter()
    r = score(d("big/file.py", big, status="A"))
    assert time.perf_counter() - start < 3.0
    assert r.points["whack"] >= 4
