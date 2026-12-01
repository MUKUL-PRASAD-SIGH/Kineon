"""Scoring tests. Every exact-points assertion cites a row of docs/design.md."""

import time

import pytest

from whackiest_commit.collector import StagedChange, collect
from whackiest_commit.config import Config, ConfigError, config_from_dict
from whackiest_commit.overrides import OverrideContext
from whackiest_commit.repo_context import ImportIndex, current_branch
from whackiest_commit.scoring import (
    CATEGORIES, ScoringContext, boundary_changed, classify_file, comment_line_count, extract_symbols,
    imported_modules, near_identical_replacement, score,
)


def d(path, added="", removed="", status="M", **kw):
    """A StagedChange built from small hand-written diff text (one line per row)."""
    a = [ln for ln in added.split("\n") if ln != ""]
    r = [ln for ln in removed.split("\n") if ln != ""]
    return StagedChange(
        path=path, status=status, lines_added=len(a), lines_removed=len(r),
        added_text="\n".join(a), removed_text="\n".join(r), **kw,
    )


def rows(prefix, n):
    return "\n".join(f"{prefix}{i} = {i}" for i in range(n))


def fired(r, category, points, label=""):
    """Is there a signal `category +points: ...label...`?"""
    return any(s.category == category and s.points == points and label in s.label for s in r.signals)


def count(r, label):
    return sum(1 for s in r.signals if label in s.label)


def pts(r, category, kind):
    return sum(s.points for s in r.signals if s.category == category and s.kind == kind)


NEUTRAL = "data/blob.dat"  # a path that matches nothing


def other(n):
    """n lines that look nothing like rows(...), so replacing one with the other is not a near-identical edit."""
    return "\n".join(f"if flag_{i}: return {i * 31}" for i in range(n))

# =============================================================================== whack rows


@pytest.mark.parametrize("folder", ["src", "app", "lib", "routes", "api", "services", "controllers", "handlers", "pages", "components"])
def test_whack_new_file_under_a_source_directory_is_plus_5(folder):  # design: whack "+5 new file under src/ app/ ..."
    r = score(d(f"{folder}/thing.dat", "abc", status="A"))
    assert fired(r, "whack", 5, "new file under")


def test_whack_new_file_elsewhere_does_not_get_the_directory_points():
    assert not fired(score(d("misc/thing.dat", "abc", status="A")), "whack", 5, "new file under")
    assert not fired(score(d("src/thing.dat", "abc", status="M")), "whack", 5, "new file under")


@pytest.mark.parametrize("line", ["@app.route('/x')", "@router.get('/x')", "app.post('/x', h)", "urlpatterns = [path('x/', v)]"])
def test_whack_route_is_plus_4(line):  # design: whack "New route/endpoint ... +4"
    assert fired(score(d(NEUTRAL, line)), "whack", 4, "route")


def test_whack_symbols_are_plus_3_each_max_6():  # design: "New class, or new public function +3 each, max +6"
    one = score(d(NEUTRAL, "def alpha():\n    pass"))
    two = score(d(NEUTRAL, "def alpha():\n    pass\nclass Beta:\n    pass"))
    four = score(d(NEUTRAL, "def a1():\n  pass\ndef a2():\n  pass\ndef a3():\n  pass\nclass A4:\n  pass"))
    assert fired(one, "whack", 3, "new public symbols")
    assert fired(two, "whack", 6, "new public symbols")
    assert fired(four, "whack", 6, "new public symbols")  # capped


def test_whack_private_and_moved_symbols_do_not_count():
    assert not fired(score(d(NEUTRAL, "def _helper():\n    pass")), "whack", 3, "new public symbols")
    moved = score(d(NEUTRAL, "def alpha():\n    pass", "def alpha():\n    pass"))
    assert not fired(moved, "whack", 3, "new public symbols")  # same symbol removed and added


@pytest.mark.parametrize("line", ["parser.add_argument('--x')", "@click.command()", "app.command()('go')"])
def test_whack_cli_is_plus_4(line):  # design: "New CLI command or flag ... +4"
    assert fired(score(d(NEUTRAL, line)), "whack", 4, "CLI")


def test_whack_migration_creating_a_table_is_plus_5():  # design: "Migration that creates a table or column +5"
    r = score(d("app/migrations/0002_orders.py", "op.create_table('orders')", status="A"))
    assert fired(r, "whack", 5, "migration creates")
    assert fired(score(d("db/migrate/20260101_x.rb", "add_column :users, :age, :integer")), "whack", 5, "migration")
    assert not fired(score(d("app/models.py", "op.create_table('orders')")), "whack", 5, "migration")  # not a migration file


def test_whack_new_env_var_or_config_option_is_plus_2():  # design: "New environment variable or config option ... +2"
    assert fired(score(d(NEUTRAL, "KEY = os.environ['API_KEY']")), "whack", 2, "environment")
    assert fired(score(d(NEUTRAL, "const u = process.env.API_URL")), "whack", 2, "environment")
    assert not fired(score(d(NEUTRAL, "KEY = os.environ['X']", "KEY = os.environ['X']")), "whack", 2, "environment")


def test_whack_additions_outnumber_deletions_3_to_1_is_plus_3():  # design: "Additions outnumber deletions 3:1 and the file existed +3"
    assert fired(score(d(NEUTRAL, rows("a", 12), rows("b", 4))), "whack", 3, "3:1")
    assert not fired(score(d(NEUTRAL, rows("a", 11), rows("b", 4))), "whack", 3, "3:1")  # 2.75:1
    assert not fired(score(d(NEUTRAL, rows("a", 12), rows("b", 4), status="A")), "whack", 3, "3:1")  # a new file
    assert not fired(score(d(NEUTRAL, rows("a", 3))), "whack", 3, "3:1")  # too few lines to mean anything
    assert fired(score(d(NEUTRAL, rows("a", 6))), "whack", 3, "3:1")  # pure additions to an existing file


def test_whack_new_dependency_is_plus_2():  # design: "New dependency added that no existing file imported before +2"
    ctx = ScoringContext(module_known=lambda module, path: module in {"requests"})
    new = score(d(NEUTRAL, "import httpx\nimport requests\nimport os\nimport json"), ctx)
    assert fired(new, "whack", 2, "new dependency (httpx)")  # requests is known, os and json are stdlib
    assert not fired(score(d(NEUTRAL, "import requests"), ctx), "whack", 2, "new dependency")
    assert fired(score(d(NEUTRAL, "import { x } from 'left-pad'"), ctx), "whack", 2, "left-pad")
    assert not fired(score(d(NEUTRAL, "import httpx")), "whack", 2, "new dependency")  # no repo facts: signal off


def test_whack_branch_feature_is_plus_2():  # design: "...branch contains feature/, feat/ ..." (message text is not used)
    for branch in ("feature/login", "feat/qr-share"):
        r = score(d(NEUTRAL), ScoringContext(branch=branch))
        assert fired(r, "whack", 2, "branch")
    assert not fired(score(d(NEUTRAL), ScoringContext(branch="main")), "whack", 2, "branch")


# =============================================================================== unbreak rows


@pytest.mark.parametrize("branch", ["fix/login", "bugfix/crash", "hotfix/prod", "fix-login"])
def test_unbreak_fix_branch_is_plus_3(branch):  # design: unbreak "Branch starts with fix/, bugfix/, hotfix/ +3"
    assert fired(score(d(NEUTRAL), ScoringContext(branch=branch)), "unbreak", 3, "branch")
    assert not fired(score(d(NEUTRAL), ScoringContext(branch="prefix/x")), "unbreak", 3, "branch")


@pytest.mark.parametrize("text", ["fixes #123", "closes #45", "Resolves #9", "fixed #7"])
def test_unbreak_issue_reference_is_plus_4(text):  # design: "Diff references an issue ... +4"
    assert fired(score(d(NEUTRAL, f"# {text}")), "unbreak", 4, "issue")
    assert not fired(score(d(NEUTRAL, "# see #123")), "unbreak", 4, "issue")


def test_unbreak_small_diff_is_plus_3():  # design: "Small diff (< 30 lines), existing file, no new files or public symbols +3"
    assert fired(score(d(NEUTRAL, rows("a", 14), rows("b", 14))), "unbreak", 3, "small diff")  # 28 lines
    assert not fired(score(d(NEUTRAL, rows("a", 15), rows("b", 15))), "unbreak", 3, "small diff")  # 30 lines
    assert not fired(score(d(NEUTRAL, "x = 1", status="A")), "unbreak", 3, "small diff")  # a new file
    assert not fired(score(d(NEUTRAL, "def brand_new():\n  pass", "x")), "unbreak", 3, "small diff")  # new symbol
    other_new = ScoringContext(staged=[d("other.py", "x", status="A")])
    assert not fired(score(d(NEUTRAL, "x = 2", "x = 1"), other_new), "unbreak", 3, "small diff")  # a new file in the commit
    assert fired(score(d(NEUTRAL, "x = 2", "x = 1"), ScoringContext(staged=[d("o.py", "x")])), "unbreak", 3, "small diff")


@pytest.mark.parametrize(
    "added, removed",
    [("if x is None:\n    return", ""), ("v = user?.name", "v = user.name"),
     ("v = d.get('k')", "v = d['k']"), ("if isinstance(x, str):\n    pass", "")],
)
def test_unbreak_new_guard_clause_is_plus_3(added, removed):  # design: "New guard clause ... +3"
    assert fired(score(d(NEUTRAL, added, removed)), "unbreak", 3, "guard")


def test_unbreak_existing_guards_are_not_new():
    assert not fired(score(d(NEUTRAL, "if x is None:\n  pass", "if x is None:\n  pass")), "unbreak", 3, "guard")


def test_unbreak_new_or_widened_try_except_is_plus_3():  # design: "New or widened try/except, catch ... +3"
    assert fired(score(d(NEUTRAL, "try:\n    go()\nexcept ValueError:\n    pass")), "unbreak", 3, "error handling")
    widened = score(d(NEUTRAL, "except (ValueError, KeyError):", "except ValueError:"))
    assert not fired(widened, "unbreak", 3, "error handling")  # same count: the design's "widened" needs more handlers
    more = score(d(NEUTRAL, "try:\n  a()\nexcept A:\n  pass\nexcept B:\n  pass", "try:\n  a()\nexcept A:\n  pass"))
    assert fired(more, "unbreak", 3, "error handling")


@pytest.mark.parametrize(
    "removed, added",
    [("if n < 10:", "if n <= 10:"), ("for i in range(n):", "for i in range(n + 1):"),
     ("limit = 10", "limit = 100"), ("while i > 0:", "while i >= 0:"), ("x = a[n]", "x = a[n - 1]")],
)
def test_unbreak_changed_comparison_or_boundary_is_plus_3(removed, added):  # design: "Changed comparison or boundary ... +3"
    assert fired(score(d(NEUTRAL, added, removed)), "unbreak", 3, "comparison")
    assert boundary_changed([removed], [added])


def test_boundary_ignores_unrelated_lines():
    assert not boundary_changed(["x = 1"], ["y = compute(2)"])
    assert not boundary_changed(["if a < b:"], ["if a < b:"])


def test_unbreak_near_identical_replacement_is_plus_3():  # design: "Removed lines are replaced by near-identical lines +3"
    r = score(d(NEUTRAL, "total = compute_total(items, tax)", "total = compute_total(items)"))
    assert fired(r, "unbreak", 3, "near-identical")
    assert not fired(score(d(NEUTRAL, rows("a", 5))), "unbreak", 3, "near-identical")  # no removals
    assert near_identical_replacement(["abc def ghi"], ["abc def ghj"], 0.75)
    assert not near_identical_replacement(["abc def ghi"], ["abc def ghi"], 0.75)  # identical is not a modification
    assert not near_identical_replacement(["abc"], ["completely different"], 0.75)


@pytest.mark.parametrize("word", ["fix", "bug", "error", "exception", "crash", "timeout", "retry", "hotfix",
                                  "regression", "off-by-one", "patch", "workaround"])
def test_unbreak_keywords_are_plus_2_each(word):  # design: Step 4 keywords, "+2 per distinct hit"
    r = score(d(NEUTRAL, f"# {word}"))
    assert fired(r, "unbreak", 2, ""), r.explain()
    assert pts(r, "unbreak", "keyword") == 2


def test_unbreak_keywords_cap_at_6():  # design: "+2 each, max +6"
    r = score(d(NEUTRAL, "# fix bug error exception crash timeout retry regression workaround"))
    assert pts(r, "unbreak", "keyword") == 6


def test_unbreak_staged_regression_test_is_plus_2():  # design: "A test file is also staged and ... contains regression"
    tests = [d("tests/test_a.py", "def test_regression_for_crash():\n    with pytest.raises(ValueError):\n        go()")]
    r = score(d("src/app.dat", "x"), ScoringContext(staged=tests))
    assert fired(r, "unbreak", 2, "staged test")
    assert not fired(score(d("src/app.dat", "x"), ScoringContext(staged=[d("tests/test_a.py", "assert 1 == 1")])), "unbreak", 2, "staged test")
    assert not fired(score(d("tests/test_a.py", "x"), ScoringContext(staged=tests)), "unbreak", 2, "staged test")  # tests are not the fix


def test_unbreak_diff_under_10_lines_in_existing_file_is_plus_2():  # design: structural "unbreak +2 when under 10 lines and the file existed"
    assert fired(score(d(NEUTRAL, rows("a", 4), rows("b", 5))), "unbreak", 2, "under 10 lines")  # 9 lines
    assert not fired(score(d(NEUTRAL, rows("a", 5), rows("b", 5))), "unbreak", 2, "under 10 lines")  # 10 lines
    assert not fired(score(d(NEUTRAL, "x", status="A")), "unbreak", 2, "under 10 lines")


# =============================================================================== tune rows


@pytest.mark.parametrize("line", ["@lru_cache(maxsize=8)", "const v = useMemo(() => f(x), [x])", "x = memoize(f)", "r = redis.get(key)"])
def test_tune_caching_is_plus_4(line):  # design: tune "Caching added ... +4"
    assert fired(score(d(NEUTRAL, line)), "tune", 4, "caching")


@pytest.mark.parametrize("line", ["name = Column(String, index=True)", "CREATE INDEX ix ON t(a)", "qs.select_related('a')",
                                  "qs.prefetch_related('b')", "Model.objects.bulk_create(rows)", "SELECT * FROM t LIMIT 10"])
def test_tune_database_work_is_plus_5(line):  # design: "DB: index=True, CREATE INDEX, select_related ... +5"
    assert fired(score(d(NEUTRAL, line)), "tune", 5, "database")


@pytest.mark.parametrize("line", ["for chunk in chunked(rows, 50):", "page = paginate(qs)", "x = lazy(load)", "fn = debounce(save)", "p = Pool(4)"])
def test_tune_batching_is_plus_3(line):  # design: "Batching, pagination, chunk, lazy, debounce, throttle, pool +3"
    assert fired(score(d(NEUTRAL, line)), "tune", 3, "batching")


def test_tune_async_added_to_existing_code_is_plus_3():  # design: "async/await, Promise.all, parallel ... added to existing code +3"
    assert fired(score(d(NEUTRAL, "r = await Promise.all(jobs)", "r = jobs")), "tune", 3, "async")
    assert not fired(score(d(NEUTRAL, "r = await go()", status="A")), "tune", 3, "async")  # not existing code
    assert not fired(score(d(NEUTRAL, "r = await go()", "r = await go()")), "tune", 3, "async")


def test_tune_nested_loop_replaced_by_lookup_is_plus_4():  # design: "Nested loop replaced by dict/set lookup +4"
    removed = "for a in xs:\n    for b in ys:\n        if a == b:\n            out.append(a)"
    added = "seen = set(ys)\nout = [a for a in xs if a in seen]"
    assert fired(score(d(NEUTRAL, added, removed)), "tune", 4, "lookup")
    assert not fired(score(d(NEUTRAL, added, "for a in xs:\n    out.append(a)")), "tune", 4, "lookup")  # only one loop


def test_tune_perf_wording_is_plus_3():  # design: "Filename or text contains perf, benchmark, profil, optimiz, speed +3"
    assert fired(score(d(NEUTRAL, "# optimized the hot path")), "tune", 3, "perf")
    assert fired(score(d(NEUTRAL, "# profiling shows")), "tune", 3, "perf")


def test_tune_bundle_size_work_is_plus_3():  # design: "Bundle-size work: code-splitting, dynamic import, compression config +3"
    assert fired(score(d(NEUTRAL, "const Page = React.lazy(() => import('./Page'))")), "tune", 3, "bundle")
    assert fired(score(d(NEUTRAL, "app.use(compression())")), "tune", 3, "bundle")


def test_tune_behaviour_neutral_diff_is_plus_2():  # design: "Diff behaviour-neutral: similar added and deleted lines, no new public symbols +2"
    r = score(d(NEUTRAL, rows("n", 8), rows("o", 8)))
    assert fired(r, "tune", 2, "behaviour-neutral")
    assert not fired(score(d(NEUTRAL, rows("n", 8), rows("o", 8), status="A")), "tune", 2, "behaviour-neutral")
    assert not fired(score(d(NEUTRAL, "def fresh():\n  pass\n" + rows("n", 6), rows("o", 8))), "tune", 2, "behaviour-neutral")


def test_tune_migration_that_only_adds_an_index_is_plus_5():  # design: Step 4 tune "+5 migration that only adds an index"
    r = score(d("db/migrations/0003_idx.py", "op.create_index('ix', 'orders', ['a'])", status="A"))
    assert fired(r, "tune", 5, "adds an index")
    both = score(d("db/migrations/0003_x.py", "op.create_table('t')\nop.create_index('ix', 't', ['a'])", status="A"))
    assert not fired(both, "tune", 5, "adds an index")


# =============================================================================== Step 4 path signals

STRONG, MEDIUM = 10, 5
PATH_ROWS = [
    ("scribble", STRONG, ["notes.md", "guide.rst", "docs/x.dat", "README", "CHANGELOG.txt"]),
    ("checkpoint", STRONG, ["tests/a.dat", "test/a.dat", "__tests__/a.dat", "e2e/a.dat", "cypress/a.dat", "a_test.dat",
                            "test_a.dat", "a.test.dat", "a.spec.dat", "conftest.py"]),
    ("checkpoint", MEDIUM, ["pytest.ini", "jest.config.js", ".coveragerc", "fixtures/a.dat", "mocks/a.dat"]),
    ("polish", STRONG, ["a.css", "a.scss", "a.sass", "a.less"]),
    ("polish", MEDIUM, ["a.html", "a.svg", "styles/a.dat", "theme/a.dat", "tailwind.config.js", "components/ui/a.dat", "a.jsx", "a.tsx"]),
    ("brainwave", STRONG, ["a.ipynb", "models/a.dat", "ml/a.dat", "training/a.dat", "inference/a.dat", "datasets/a.dat", "embeddings/a.dat"]),
    ("experiment", STRONG, ["experiments/a.dat", "prototype/a.dat", "poc/a.dat", "sandbox/a.dat", "playground/a.dat", "scratch/a.dat", "spike/a.dat"]),
    ("experiment", MEDIUM, ["my_poc.dat", "prototype_a.dat", "experiment1.dat", "scratch_a.dat", "spike_a.dat"]),
    ("blueprint", STRONG, ["Dockerfile", "docker-compose.yml", "main.tf", ".github/workflows/ci.yml", "k8s/a.dat"]),
    ("blueprint", MEDIUM, ["config/a.dat", "settings.dat", "tsconfig.json", "Makefile"]),
    ("tune", STRONG, ["perf_notes.dat", "bench_benchmark.dat", "cache_layer.dat"]),
]


@pytest.mark.parametrize("category, points, paths", PATH_ROWS, ids=[f"{c}-{p}" for c, p, _ in PATH_ROWS])
def test_step4_path_signals(category, points, paths):  # design: Step 4 "Path and extension signals (+10 strong, +5 medium)"
    for path in paths:
        r = score(d(path, "abc"))
        assert pts(r, category, "path") == points, (path, r.explain())


def test_path_signals_count_once_per_category():
    r = score(d("tests/conftest.py", "abc"))  # a strong and a medium-looking match: only the strongest counts
    assert pts(r, "checkpoint", "path") == 10


def test_step4_ml_library_in_a_manifest_is_brainwave_plus_5():  # design: "+5 requirements*.txt or package.json gaining an ML library"
    for path, line in [("requirements.txt", "torch==2.3"), ("package.json", '"openai": "^4"'), ("requirements-dev.txt", "scikit-learn")]:
        r = score(d(path, line))
        assert fired(r, "brainwave", 5, "ML library") and not fired(r, "blueprint", 5), path
    plain = score(d("requirements.txt", "httpx==0.27"))
    assert pts(plain, "brainwave", "path") == 0 and plain.category == "blueprint"  # extension: dependency change


def test_step4_experiment_branch_is_plus_3():  # design: "+3 branch name starts with experiment/"
    assert fired(score(d(NEUTRAL), ScoringContext(branch="experiment/x")), "experiment", 3, "branch")
    assert not fired(score(d(NEUTRAL), ScoringContext(branch="my-experiment/x")), "experiment", 3, "branch")


def test_step4_blueprint_rename_with_edits_is_plus_4():  # design: "+4 file is a rename with edits"
    r = score(d("b.py", "x = 1", "x = 2", status="R", old_path="a.py", similarity=70))
    assert fired(r, "blueprint", 4, "renamed with edits")
    assert not fired(score(d("b.py", status="R", old_path="a.py", similarity=100)), "blueprint", 4)


# =============================================================================== Step 4 keywords

KEYWORD_ROWS = {
    "whack": ["feature", "implement", "add", "login", "signup", "@app.route('/x')", "def newthing(x):"],
    "polish": ["className", "style={x}", "padding", "margin", "flex", "grid", "responsive", "@media", "theme",
               "animation", "transition", "aria-label", "a11y", "tooltip", "hover"],
    "brainwave": ["import torch", "import tensorflow", "import keras", "from sklearn import x", "import transformers",
                  "import xgboost", "import lightgbm", "import openai", "import anthropic", "import langchain",
                  "m.fit(x)", "m.predict(x)", "train", "epoch", "embedding", "inference", "prompt", "fine_tune", "dataset"],
    "tune": ["cache", "memoize", "lru_cache", "index=True", "batch", "async def", "parallel", "lazy", "vectorize",
             "pool", "debounce", "optimize", "benchmark", "profiling"],
    "blueprint": ["refactor", "extract", "abstract", "interface", "moved", "rename", "restructure", "module",
                  "dependency injection"],
    "checkpoint": ["assert x", "expect(x)", "describe(x)", "it(x)", "@pytest.fixture", "unittest", "mock", "fixture"],
    "experiment": ["experiment", "prototype", "poc", "wip", "hack", "try this", "TODO: test"],
    "scribble": ['"""docstring"""'],
}


@pytest.mark.parametrize("category", sorted(KEYWORD_ROWS))
def test_step4_every_keyword_is_a_plus_2_hit(category):  # design: Step 4 keyword table
    for word in KEYWORD_ROWS[category]:
        r = score(d(NEUTRAL, word))
        assert pts(r, category, "keyword") >= 2, (category, word, r.explain())


def test_keyword_cap_is_six_per_category():  # design: "capped at +6 per category"
    text = "\n".join(KEYWORD_ROWS["polish"])
    r = score(d(NEUTRAL, text))
    assert pts(r, "polish", "keyword") == 6
    assert len([s for s in r.signals if s.category == "polish" and s.kind == "keyword"]) == 3


def test_repeating_one_keyword_counts_once():  # design: "+2 per distinct hit"
    assert pts(score(d(NEUTRAL, "\n".join(["padding"] * 10))), "polish", "keyword") == 2


def test_keywords_on_removed_lines_score_nothing():  # design: "looked up in added lines only"
    r = score(d(NEUTRAL, "plain = 1", "padding\nflex\nimport torch\nassert x\nfix bug"))
    assert [s for s in r.signals if s.kind == "keyword"] == []


def test_keywords_match_whole_words_only():
    r = score(d(NEUTRAL, "prefix = 1\naddress = 2\ndebugger_name = 3\ncachet = 4"))
    assert [s for s in r.signals if s.kind == "keyword"] == []


# =============================================================================== Step 4 structural


def test_structural_refactor_shape_is_blueprint_plus_4():  # design: "blueprint +4 when added and deleted lines are within 30%..."
    assert fired(score(d(NEUTRAL, rows("n", 10), rows("o", 7))), "blueprint", 4, "refactor shape")  # 30% apart
    assert not fired(score(d(NEUTRAL, rows("n", 10), rows("o", 6))), "blueprint", 4, "refactor shape")  # 40%
    added = "def brand_new():\n    pass\n" + rows("n", 8)
    assert not fired(score(d(NEUTRAL, added, rows("o", 10))), "blueprint", 4, "refactor shape")  # new public symbol
    assert not fired(score(d(NEUTRAL, rows("n", 3), rows("o", 3))), "blueprint", 4, "refactor shape")  # too small (our floor)


def test_structural_new_file_with_nothing_deleted_is_whack_plus_4():  # design: "whack +4 when a new file is created and nothing is deleted"
    assert fired(score(d(NEUTRAL, "x = 1", status="A")), "whack", 4, "new file, nothing deleted")
    assert not fired(score(d(NEUTRAL, "x = 1", "y", status="M")), "whack", 4, "new file")


def test_structural_comment_only_change_is_scribble_plus_5():  # design: "+5 diff contains only comment or docstring lines"
    r = score(d("backend/score.py", "# explain the floor\n# see the guide", "# old note"))
    assert fired(r, "scribble", 5, "comments")
    assert not fired(score(d("backend/score.py", "# note\nx = 1")), "scribble", 5, "comments")
    assert comment_line_count(["# a", "x = 1", "// b", "  * c", "#include <x>", "#!/bin/sh"]) == 3
    assert comment_line_count(['"""', "docstring body", '"""', "code"]) == 3


def test_structural_removed_code_and_deleted_files():
    assert fired(score(d(NEUTRAL, "", rows("o", 12), status="D")), "blueprint", 4, "deleted")


# =============================================================================== no double firing


def test_rows_listed_twice_in_the_design_fire_once():
    ctx = ScoringContext(branch="fix/login", staged=[])
    r = score(d("src/app.dat", rows("a", 14), rows("b", 14)), ctx)
    assert count(r, "branch 'fix/login'") == 1  # unbreak branch is in both design tables
    assert count(r, "small diff") == 1
    new = score(d("src/new.dat", rows("a", 20), status="A"))
    assert count(new, "new file under") == 1 and count(new, "new file, nothing deleted") == 1
    grown = score(d("src/app.dat", rows("a", 12), rows("b", 4)))
    assert count(grown, "3:1") == 1
    mig = score(d("db/migrations/0001_x.py", "op.create_table('t')", status="A"))
    assert count(mig, "migration creates") == 1 and count(mig, "adds an index") == 0


def test_signals_of_different_kinds_stack_on_purpose():
    r = score(d(NEUTRAL, "@lru_cache(maxsize=8)"))
    assert fired(r, "tune", 4, "caching") and fired(r, "tune", 2, "lru_cache")  # rule + keyword
    n = score(d("src/new.py", "def thing():\n    pass", status="A"))
    assert fired(n, "whack", 5, "new file under") and fired(n, "whack", 4, "new file, nothing deleted")


def test_commit_message_text_is_not_a_signal():
    r = score(d(NEUTRAL), ScoringContext(branch="main"))
    assert sum(r.points.values()) == 0
    assert not hasattr(ScoringContext(), "message")


def test_only_the_three_designed_branch_hints_exist():
    for branch in ["docs/readme", "test/x", "ui/x", "ml/x", "perf/x", "refactor/x", "chore/x", "split/main-1"]:
        assert sum(score(d(NEUTRAL), ScoringContext(branch=branch)).points.values()) == 0, branch


# =============================================================================== verdicts


SAMPLES = [
    ("whack", d("src/export.py", "import csv\n@app.get('/v1/export')\ndef export_csv(pid):\n    return build(pid)\nclass Exporter:\n    pass", status="A")),
    ("whack", d("app/routes/auth.py", "@router.post('/login')\ndef login(body):\n    return ok()\n\n@router.post('/signup')\ndef signup(body):\n    return ok()", status="A")),
    ("whack", d("lib/cli.py", "parser.add_argument('--out')\ndef run():\n    pass\nclass Runner:\n    pass", rows("x", 1))),
    ("unbreak", d("backend/score.py", "    if window is not None and len(window) > 0:", "    if len(window) > 0:")),
    ("unbreak", d("app/store.py", "    try:\n        save(x)\n    except ValueError:\n        log('fix crash')", "    save(x)")),
    ("unbreak", d("web/api.kt", "    if (user == null) return\n    val n = items.size - 1", "    val n = items.size")),
    ("tune", d("backend/baseline.py", "from functools import lru_cache\n@lru_cache(maxsize=256)\ndef median(key):  # cached, optimized\n    return compute(key)", "def median(key):\n    return compute(key)")),
    ("tune", d("app/load.py", "    for chunk in batched(rows, 500):  # batch inserts, optimized\n        pool.map(insert, chunk)", "    for row in rows:\n        insert(row)")),
    ("tune", d("db/schema.py", "name = Column(String, index=True)\nCREATE INDEX ix ON t(a)")),
    ("polish", d("ui/Home.css", "main { padding: 8px; }")),
    ("polish", d("ios/App/HomeView.swift", 'Text("Hi").padding(16)')),
    ("polish", d("android/app/src/main/res/values/colors.xml", '<color name="brand">#12AB34</color>')),
    ("brainwave", d("training/train.py", "import torch\nmodel.fit(X_train, y_train)")),
    ("brainwave", d("notebooks/kineon.ipynb", '"import xgboost", "accuracy"')),
    ("brainwave", d("requirements.txt", "torch==2.3\ntransformers")),
    ("blueprint", d("Dockerfile", "FROM python:3.12\nRUN pip install uv")),
    ("blueprint", d(".github/workflows/ci.yml", "on: push")),
    ("blueprint", d("pyproject.toml", 'dependencies = ["httpx"]')),
    ("scribble", d("backend/calm.py", "# Calm Mode rules\n# explain why the threshold is 3", "# rules")),
    ("scribble", d("README.md", "# Title")),
    ("scribble", d("src/lib.kt", "/** Returns the baseline.\n * the median */", "// baseline")),
    ("experiment", d("experiments/try.py", "x = 1")),
    ("experiment", d("scratch/ideas.py", "print(x)")),
    ("experiment", d("poc_search.py", "# hack, wip: try this\nprint(1)")),
    ("checkpoint", d("tests/test_a.py", "def test_a():\n    assert 1")),
    ("checkpoint", d("src/a.spec.ts", "describe('a', () => { it('b', () => expect(1).toBe(1)) })")),
    ("checkpoint", d("backend/conftest.py", "import pytest\n@pytest.fixture\ndef client():\n    return mock")),
]


@pytest.mark.parametrize("expected, change", SAMPLES, ids=[f"{e}-{c.path}" for e, c in SAMPLES])
def test_clear_examples_win(expected, change):
    r = score(change)
    assert r.category == expected, (r.points, r.explain())
    assert r.points[expected] >= 5 and r.lead >= 2


def test_all_nine_categories_have_at_least_three_samples():
    from collections import Counter

    counts = Counter(e for e, _ in SAMPLES)
    assert set(counts) == set(CATEGORIES) and min(counts.values()) >= 3


def test_four_points_is_uncertain():
    r = score(d(NEUTRAL, rows("n", 8), other(8)))  # blueprint 4 (refactor shape), unbreak 3, tune 2
    assert r.points["blueprint"] == 4 and r.uncertain and r.leader == "blueprint"


def test_five_points_is_enough():
    r = score(d("Makefile", "all:"))  # design: blueprint "+5 ... Makefile"; a one-line edit adds unbreak 5 too
    assert r.points["blueprint"] == 5
    r = score(StagedChange(path="Makefile", status="M"))  # no text: path signal only
    assert r.points["blueprint"] == 5 and r.category == "blueprint"


def test_a_lead_of_one_is_uncertain():
    r = score(d("a.html", rows("n", 8), other(8)))  # polish 5 (html); blueprint 4 (refactor shape)
    assert (r.points["polish"], r.points["blueprint"]) == (5, 4)
    assert r.lead == 1 and r.uncertain and r.leader == "polish"


def test_a_lead_of_two_is_enough():
    r = score(d("a.html", rows("n", 8) + "\npadding = 1", other(8)))  # polish 5+2=7, blueprint 4
    assert r.category == "polish" and r.lead >= 2


def test_nothing_known_is_uncertain_with_zero_points():
    r = score(d(NEUTRAL))
    assert r.uncertain and sum(r.points.values()) == 0


def test_a_one_point_gap_is_not_a_tie():
    r = score(d("styles/a.dat"), ScoringContext(roles={"styles": "ml"}))  # polish 5 vs brainwave 4
    assert (r.points["polish"], r.points["brainwave"]) == (5, 4) and r.leader == "polish" and r.uncertain


def test_exact_ties_follow_the_priority_order_and_are_uncertain():
    cfg = Config(points_role_hint=5)
    r = score(d("styles/a.dat"), ScoringContext(cfg=cfg, roles={"styles": "ml"}))  # polish 5 == brainwave 5
    assert r.points["polish"] == r.points["brainwave"] == 5
    assert r.ranking.index("brainwave") < r.ranking.index("polish")
    assert r.leader == "brainwave" and r.uncertain
    flipped = Config(points_role_hint=5, tie_break_order=["polish", "unbreak", "whack", "brainwave", "tune",
                                                         "blueprint", "checkpoint", "experiment", "scribble"])
    assert score(d("styles/a.dat"), ScoringContext(cfg=flipped, roles={"styles": "ml"})).leader == "polish"


def test_full_priority_order_for_equal_scores():
    r = score(d(NEUTRAL, ""))
    assert r.ranking == ["unbreak", "whack", "brainwave", "tune", "blueprint",
                         "polish", "checkpoint", "experiment", "scribble"]


def test_null_guard_plus_cache_resolves_to_unbreak():  # roadmap: "a null-guard plus a cache in one diff resolves to unbreak"
    r = score(d("backend/x.dat", "if user is None:\n    return None\nstore = lru_cache(compute)"))
    assert (r.points["unbreak"], r.points["tune"]) == (5, 6)  # tune is one point ahead...
    assert r.category == "unbreak" and r.resolved_by == "disambiguation"  # ...but repair evidence outranks speed


def test_new_capability_plus_speed_resolves_to_whack():
    r = score(d("misc/a.dat", "def summary(pid):\n    return pid  # cached"))
    assert (r.points["whack"], r.points["tune"]) == (5, 4)
    assert r.category == "whack" and r.resolved_by == "disambiguation"


def test_speed_only_evidence_resolves_to_tune():
    # unbreak (branch +3, small diff +3) and whack (3:1 additions) have no *evidence* tags here; tune does
    r = score(d("x.dat", "x = lru_cache(f)\n" + rows("a", 9), other(1)), ScoringContext(branch="fix/x"))
    assert (r.points["whack"], r.points["unbreak"], r.points["tune"]) == (3, 6, 6)
    assert r.category == "tune" and r.resolved_by == "disambiguation"


def test_a_clear_lead_needs_no_disambiguation():
    r = score(SAMPLES[6][1])
    assert r.category == "tune" and r.resolved_by is None


def test_disambiguation_does_not_cross_into_other_categories():
    boosted = Config(signal_points={**Config().signal_points, "unbreak.branch": 5})
    r = score(d("styles/a.dat"), ScoringContext(cfg=boosted, branch="fix/x"))  # unbreak 5 == polish 5
    assert r.points["unbreak"] == r.points["polish"] == 5
    assert r.uncertain  # polish is outside whack/unbreak/tune, so evidence cannot decide


# =============================================================================== hints, config


def test_role_hint_adds_four_and_backend_adds_nothing():  # roadmap Phase 3/9: role hints +4, backend none
    change = d("data_science/blob.dat")
    before, after = score(change), score(change, ScoringContext(roles={"data_science": "ml"}))
    assert after.points["brainwave"] == before.points["brainwave"] + 4 and any(s.kind == "role" for s in after.signals)
    assert sum(score(change, ScoringContext(roles={"data_science": "backend"})).points.values()) == 0


@pytest.mark.parametrize("role, category", [("frontend", "polish"), ("ml", "brainwave"), ("tests", "checkpoint"),
                                            ("docs", "scribble"), ("infra", "blueprint"), ("experiments", "experiment")])
def test_every_role_maps_to_its_category(role, category):
    r = score(d("zone/blob.dat"), ScoringContext(roles={"zone": role}))
    assert r.points[category] == 4 and sum(r.points.values()) == 4


def test_role_applies_to_nested_files_by_longest_prefix():
    ctx = ScoringContext(roles={"app": "backend", "app/zone": "frontend"})
    assert score(d("app/zone/deep/blob.dat"), ctx).points["polish"] == 4
    assert sum(score(d("app/other/blob.dat"), ctx).points.values()) == 0


def test_signal_points_come_from_config():
    change = d(NEUTRAL, "@lru_cache(maxsize=8)")
    assert fired(score(change), "tune", 4, "caching")
    cfg = config_from_dict({"signal_points": {"tune.cache": 9}, "points_keyword": 3})
    r = score(change, ScoringContext(cfg=cfg))
    assert fired(r, "tune", 9, "caching") and fired(r, "tune", 3, "lru_cache")
    with pytest.raises(ConfigError, match="unknown signal"):
        config_from_dict({"signal_points": {"tune.nope": 1}})
    with pytest.raises(ConfigError):
        config_from_dict({"signal_points": {"tune.cache": "lots"}})


def test_thresholds_come_from_config():
    change = d("Makefile", "all:")
    assert score(change).category == "blueprint"
    assert score(change, ScoringContext(cfg=Config(score_min=6))).uncertain
    close = d("a.html", rows("n", 8) + "\npadding = 1", other(8))
    assert score(close).category == "polish"
    assert score(close, ScoringContext(cfg=Config(score_lead=4))).uncertain


def test_path_points_come_from_config():
    r = score(d("a.css", "x"), ScoringContext(cfg=Config(points_path_strong=20)))
    assert r.points["polish"] == 20


def test_priority_lists_must_be_complete():
    with pytest.raises(ConfigError, match="each of the nine"):
        config_from_dict({"tie_break_order": ["whack", "unbreak"]})


# =============================================================================== explanations


def test_explanations_name_the_signals_that_fired():
    r = score(d("src/a.css", "padding: 1px"), ScoringContext(branch="experiment/x"))
    text = " | ".join(r.explain())
    assert "polish +10: stylesheet" in text and "polish +2: padding" in text and "experiment +3: branch 'experiment/x'" in text
    assert r.explain("whack") == [] and all(s.startswith("polish") for s in r.explain("polish"))


# =============================================================================== helpers, glue, git


def test_helpers():
    assert extract_symbols("def _h():\n  pass\nprivate func s() {}\nclass _H:\n  pass") == set()
    assert extract_symbols("def run():\n  pass\nclass Thing:\n  pass\nfunc go() {}\nfun load() {}") == {"run", "Thing", "go", "load"}
    assert imported_modules("import os, sys\nfrom a.b import c\nimport x as y\nconst z = require('zed')\n"
                            "import q from 'qq'\nimport '@scope/pkg/sub'\nfrom . import rel\nimport r from './local'") \
        == {"os", "sys", "a", "x", "zed", "qq", "@scope/pkg"}


def test_classify_file_prefers_overrides():
    v = classify_file(d("README.md", "x"))
    assert (v.category, v.source, v.rule) == ("scribble", "override", "H1")
    v = classify_file(d("package-lock.json", "x"))
    assert (v.category, v.rule, v.weight) == ("blueprint", "H4", 2.0)


def test_classify_file_falls_back_to_scoring_or_uncertain():
    v = classify_file(d("backend/score.py", "    if x is not None and y > 0:", "    if y > 0:"))
    assert (v.category, v.source) == ("unbreak", "score")
    assert classify_file(d(NEUTRAL)).category is None


def test_import_index_uses_git_grep_at_head(make_repo):
    r = make_repo()
    r.write("a.py", "import requests\nimport os\n")
    r.write("web/x.js", "import axios from 'axios'\nconst z = require('zed')\n")
    r.write("b.py", "from numpy.linalg import norm\n")
    r.stage("a.py", "web", "b.py")
    r.commit("base")
    idx = ImportIndex(r.path)
    assert idx("requests", "other.py") and idx("axios", "other.js") and idx("zed", "other.js") and idx("numpy", "other.py")
    assert not idx("httpx", "other.py")
    assert not idx("requests", "a.py")  # the importing file itself does not count
    assert idx("requests", "a.py") is False  # cached
    assert not idx("req", "other.py")  # no partial-name matches


def test_import_index_without_commits_knows_everything(repo):
    assert ImportIndex(repo.path)("anything", "a.py") is True


def test_new_dependency_end_to_end(make_repo):
    r = make_repo()
    r.write("a.py", "import requests\n")
    r.stage("a.py")
    r.commit("base")
    r.write("c.py", "import requests\nimport httpx\n")
    r.stage("c.py")
    [c] = collect(r.path)
    res = score(c, ScoringContext(module_known=ImportIndex(r.path)))
    assert fired(res, "whack", 2, "new dependency (httpx)")


def test_current_branch(repo):
    assert current_branch(repo.path) == "main"  # an unborn branch still has a name
    repo.write("a", "1")
    repo.stage("a")
    repo.commit("c1")
    assert current_branch(repo.path) == "main"
    repo.git("checkout", "-q", "--detach")
    assert current_branch(repo.path) is None


def test_scoring_real_staged_changes(web_app_repo):
    r = web_app_repo
    r.write("backend/app/auth.py", "def login(user, password):\n    if user is not None and password:\n        return True\n    return False\n")
    r.write("backend/app/export.py", "def export(pid):\n    return pid\n\n\nclass Exporter:\n    pass\n")
    r.stage("backend")
    changes = collect(r.path)
    got = {c.path: classify_file(c, OverrideContext.build([c]), ScoringContext(staged=changes)).category for c in changes}
    assert got["backend/app/export.py"] == "whack"


def test_scoring_a_huge_diff_stays_fast():
    big = "\n".join(f"value_{i} = compute({i})  # padding" for i in range(60_000))
    start = time.perf_counter()
    r = score(d("big/file.py", big, status="A"))
    assert time.perf_counter() - start < 3.0
    assert r.points["whack"] >= 4


def test_binary_files_score_without_text():
    r = score(StagedChange(path="models/blob.bin", status="M", is_binary=True))
    assert r.points["brainwave"] == 10 and r.category == "brainwave"
