import pytest

from whackiest_commit.collector import StagedChange, collect
from whackiest_commit.config import Config
from whackiest_commit.overrides import (
    OverrideContext, apply_overrides, commit_override, match_override, override_weight,
)


def ch(path, status="M", **kw):
    return StagedChange(path=path, status=status, **kw)


# path, expected category (None = needs scoring)
TABLE = [
    # H1 docs
    ("README.md", "scribble"), ("docs/guide.rst", "scribble"), ("CHANGELOG", "scribble"),
    ("LICENSE", "scribble"), ("CONTRIBUTING.md", "scribble"), ("README.txt", "scribble"),
    ("sub/notes.md", "scribble"), ("docs/conf.py", "scribble"), ("CLAUDE.md", "scribble"),
    # H2 tests
    ("tests/test_x.py", "checkpoint"), ("app.test.ts", "checkpoint"), ("conftest.py", "checkpoint"),
    ("Button.test.tsx", "checkpoint"), ("src/a.spec.js", "checkpoint"), ("pkg/x_test.go", "checkpoint"),
    ("android/core/ContractTest.kt", "checkpoint"), ("ios/Tests/APIClientTests.swift", "checkpoint"),
    ("backend/tests/synth.py", "checkpoint"), ("src/__tests__/a.js", "checkpoint"),
    # H3 experiments
    ("experiments/try.py", "experiment"), ("ml/prototype/a.py", "experiment"), ("poc/x.js", "experiment"),
    ("sandbox/a.rs", "experiment"), ("playground/x.ts", "experiment"), ("scratch/a.py", "experiment"),
    ("spike/a.go", "experiment"),
    # H4 locked
    ("package-lock.json", "blueprint"), ("web/yarn.lock", "blueprint"), ("pnpm-lock.yaml", "blueprint"),
    ("poetry.lock", "blueprint"), ("Pipfile.lock", "blueprint"), ("Cargo.lock", "blueprint"),
    ("go.sum", "blueprint"), ("Gemfile.lock", "blueprint"), ("composer.lock", "blueprint"),
    ("static/app.min.js", "blueprint"), ("app.js.map", "blueprint"), ("dist/bundle.js", "blueprint"),
    ("build/out.css", "blueprint"),
    # H6 model binaries
    ("model.pt", "brainwave"), ("w.pth", "brainwave"), ("m.h5", "brainwave"), ("m.onnx", "brainwave"),
    ("m.pkl", "brainwave"), ("m.safetensors", "brainwave"), ("models/xgb.ONNX", "brainwave"),
    # H8 visual assets
    ("logo.svg", "polish"), ("font.woff2", "polish"), ("a.png", "polish"), ("a.jpg", "polish"),
    ("a.jpeg", "polish"), ("a.gif", "polish"), ("a.webp", "polish"), ("favicon.ico", "polish"),
    ("a.bmp", "polish"), ("a.avif", "polish"), ("f.woff", "polish"), ("f.ttf", "polish"),
    ("f.otf", "polish"), ("f.eot", "polish"), ("intro.mp4", "polish"), ("intro.webm", "polish"),
    ("spinner.lottie", "polish"), ("spinner.lottie.json", "polish"),
    ("android/app/src/main/res/drawable-nodpi/rick.png", "polish"),
    # H9 frontend code by extension
    ("Button.tsx", "polish"), ("main.css", "polish"), ("index.html", "polish"), ("a.scss", "polish"),
    ("a.sass", "polish"), ("a.less", "polish"), ("a.styl", "polish"), ("a.htm", "polish"),
    ("A.vue", "polish"), ("A.svelte", "polish"), ("A.jsx", "polish"), ("A.astro", "polish"),
    ("a.hbs", "polish"), ("a.ejs", "polish"), ("a.pug", "polish"), ("page.jinja2", "polish"),
    ("backend/app/page.html", "polish"),
    # H9 js/ts only inside frontend directories
    ("frontend/utils.js", "polish"), ("client/a.ts", "polish"), ("web/a.js", "polish"),
    ("ui/a.ts", "polish"), ("public/a.js", "polish"), ("static/a.js", "polish"),
    ("assets/a.js", "polish"), ("templates/a.js", "polish"), ("components/a.ts", "polish"),
    ("pages/a.ts", "polish"), ("views/a.js", "polish"), ("styles/a.ts", "polish"),
    ("src/hooks/useThing.ts", "polish"), ("src/store/index.ts", "polish"),
    ("dashboard/frontend/src/api.ts", "polish"),
    ("backend/utils.js", None), ("utils.js", None), ("server/index.ts", None), ("src/hooks.ts", None),
    ("lib/store/index.ts", None), ("hooks/a.ts", None),
    # nothing applies
    ("backend/app/main.py", None), ("pyproject.toml", None), ("Dockerfile", None),
    (".github/workflows/ci.yml", None), ("ios/TremorTrack/Patient/HomeView.swift", None),
    ("data_science/train.py", None), ("latest.kt", None), ("licensed.py", None), ("readme_parser.py", None),
]


@pytest.mark.parametrize("path, expected", TABLE)
def test_override_table(path, expected):
    assert apply_overrides(ch(path)) == expected


def test_button_test_tsx_is_checkpoint_not_polish():
    assert apply_overrides(ch("Button.test.tsx")) == "checkpoint"


# --- locked weight (H4) ---------------------------------------------------------


@pytest.mark.parametrize("path", ["package-lock.json", "go.sum", "dist/a.js", "x.min.js"])
def test_locked_files_have_weight_2(path):
    c = ch(path, lines_added=5000)
    assert apply_overrides(c) == "blueprint"
    assert override_weight(c) == 2.0


def test_locked_weight_comes_from_config():
    ctx = OverrideContext(cfg=Config(locked_weight=3.5))
    assert override_weight(ch("yarn.lock"), ctx) == 3.5


def test_other_overrides_have_no_fixed_weight():
    for p in ("README.md", "model.pt", "logo.svg", "Button.tsx", "main.py"):
        assert override_weight(ch(p)) is None


# --- renames (H5) -------------------------------------------------------------------


def test_100_percent_rename_is_blueprint():
    c = ch("src/new_name.py", "R", old_path="src/old_name.py", similarity=100)
    m = match_override(c)
    assert (m.rule, m.category) == ("H5", "blueprint")


def test_60_percent_rename_needs_scoring():
    assert apply_overrides(ch("src/new.py", "R", old_path="src/old.py", similarity=60)) is None


def test_rename_threshold_is_configurable():
    c = ch("src/new.py", "R", old_path="src/old.py", similarity=70)
    assert apply_overrides(c) is None
    assert apply_overrides(c, OverrideContext(cfg=Config(rename_similarity_min=70))) == "blueprint"
    assert apply_overrides(ch("a.py", "R", old_path="b.py", similarity=90)) == "blueprint"
    assert apply_overrides(ch("a.py", "R", old_path="b.py", similarity=89)) is None


def test_renamed_visual_asset_is_a_blueprint_but_an_edited_one_is_polish():
    assert apply_overrides(ch("img/b.png", "R", old_path="img/a.png", similarity=100)) == "blueprint"
    assert apply_overrides(ch("img/b.png", "R", old_path="img/a.png", similarity=40)) == "polish"


# --- precedence conflicts -----------------------------------------------------------


@pytest.mark.parametrize(
    "path, status, kw, expected, rule",
    [
        ("Button.test.tsx", "M", {}, "checkpoint", "H2"),  # H2 before H9
        ("docs/logo.svg", "M", {}, "scribble", "H1"),  # H1 before H8
        ("docs/guide.test.md", "M", {}, "scribble", "H1"),  # H1 before H2
        ("tests/fixtures/model.pt", "M", {}, "checkpoint", "H2"),  # H2 before H6
        ("experiments/model.pt", "M", {}, "experiment", "H3"),  # H3 before H6
        ("experiments/notes.md", "M", {}, "scribble", "H1"),  # H1 before H3
        ("tests/experiments/a.py", "M", {}, "checkpoint", "H2"),  # H2 before H3
        ("dist/logo.png", "M", {}, "blueprint", "H4"),  # H4 before H8
        ("build/app.css", "M", {}, "blueprint", "H4"),  # H4 before H9
        ("docs/package-lock.json", "M", {}, "scribble", "H1"),  # H1 before H4
        ("frontend/yarn.lock", "M", {}, "blueprint", "H4"),
        ("components/Card.tsx", "R", {"old_path": "components/Box.tsx", "similarity": 100}, "blueprint", "H5"),  # H5 before H9
        ("models/big.pt", "R", {"old_path": "big.pt", "similarity": 100}, "blueprint", "H5"),  # H5 before H6
        ("docs/b.md", "R", {"old_path": "docs/a.md", "similarity": 100}, "scribble", "H1"),  # H1 before H5
        ("tests/test_b.py", "R", {"old_path": "tests/test_a.py", "similarity": 100}, "checkpoint", "H2"),
        ("src/components/a.test.js", "M", {}, "checkpoint", "H2"),  # H2 before H9 (directory rule)
    ],
)
def test_precedence(path, status, kw, expected, rule):
    m = match_override(ch(path, status, **kw))
    assert (m.category, m.rule) == (expected, rule)


# --- frontend_new_files_as -----------------------------------------------------------


def test_new_frontend_components_default_to_whack_after_tuning():
    assert apply_overrides(ch("src/Login.tsx", "A")) == "whack"  # Phase 11 default
    assert apply_overrides(ch("src/login.css", "A")) == "polish"  # stylesheets stay polish
    assert apply_overrides(ch("templates/page.html", "A")) == "polish"  # markup too


def test_new_frontend_files_can_be_polish():
    ctx = OverrideContext(cfg=Config(frontend_new_files_as="polish"))
    assert apply_overrides(ch("src/Login.tsx", "A"), ctx) == "polish"


def test_new_frontend_files_can_be_whack():
    ctx = OverrideContext(cfg=Config(frontend_new_files_as="whack"))
    assert apply_overrides(ch("src/Login.tsx", "A"), ctx) == "whack"
    assert apply_overrides(ch("src/Login.tsx", "M"), ctx) == "polish"  # edits stay polish
    assert apply_overrides(ch("src/Login.tsx", "D"), ctx) == "polish"
    assert apply_overrides(ch("logo.svg", "A"), ctx) == "polish"  # assets are not code
    assert apply_overrides(ch("main.css", "A"), ctx) == "polish"  # nor are stylesheets
    assert apply_overrides(ch("frontend/util.js", "A"), ctx) == "whack"  # scripts in frontend folders are
    assert apply_overrides(ch("Login.test.tsx", "A"), ctx) == "checkpoint"  # tests still win


def test_frontend_switch_through_yaml(repo):
    from whackiest_commit.config import load_config

    repo.write(".whackiest.yaml", "frontend_new_files_as: whack\n")
    repo.write("src/Login.tsx", "export const Login = () => null;\n")
    repo.stage("src/Login.tsx")
    ctx = OverrideContext.build(collect(repo.path), load_config(repo.path))
    assert apply_overrides(collect(repo.path)[0], ctx) == "whack"


# --- H7 secrets -----------------------------------------------------------------------

AWS = "AKIA" + "IOSFODNN7EXAMPLE"


def test_h7_flag_is_set_for_a_fake_aws_key(repo):
    repo.write("app.py", f'KEY = "{AWS}"\n')
    repo.write("clean.py", "x = 1\n")
    repo.stage("app.py", "clean.py")
    changes = collect(repo.path)
    ctx = OverrideContext.build(changes)
    assert ctx.h7 and list(ctx.secret_paths) == ["app.py"]
    assert ctx.secret_paths["app.py"] == ("AWS access key",)


def test_h7_flag_is_clear_for_clean_diffs(repo):
    repo.write("clean.py", "x = 1\n")
    repo.stage("clean.py")
    assert not OverrideContext.build(collect(repo.path)).h7


def test_h7_does_not_change_the_category():
    ctx = OverrideContext(secret_paths={"app.py": ("AWS access key",)})
    assert apply_overrides(ch("app.py"), ctx) is None
    assert apply_overrides(ch("Button.tsx"), ctx) == "polish"


# --- commit-level H1/H2 ------------------------------------------------------------------


def test_commit_override_all_docs():
    m = commit_override([ch("README.md"), ch("docs/a.rst"), ch("LICENSE")])
    assert (m.rule, m.category) == ("H1", "scribble")


def test_commit_override_all_tests():
    m = commit_override([ch("tests/test_a.py"), ch("conftest.py")])
    assert (m.rule, m.category) == ("H2", "checkpoint")


def test_commit_override_mixed_or_empty_is_none():
    assert commit_override([ch("README.md"), ch("main.py")]) is None
    assert commit_override([ch("README.md"), ch("tests/test_a.py")]) is None
    assert commit_override([]) is None


# --- against real git ----------------------------------------------------------------------

def _lines(tag, n=20):
    return [f"{tag} unique line {i:02d} with some padding text\n" for i in range(n)]


def test_real_renames_exact_and_heavily_edited(repo):
    exact, edited = _lines("alpha"), _lines("beta")
    repo.write("src/exact_old.py", "".join(exact))
    repo.write("src/edited_old.py", "".join(edited))
    repo.stage("src")
    repo.commit("c1")
    repo.git("mv", "src/exact_old.py", "src/exact_new.py")
    repo.git("mv", "src/edited_old.py", "src/edited_new.py")
    changed = [f"REWRITTEN {i:02d}\n" if i % 5 < 2 else ln for i, ln in enumerate(edited)]  # 40% rewritten
    repo.write("src/edited_new.py", "".join(changed))
    repo.stage("src")
    got = {c.path: c for c in collect(repo.path)}
    assert got["src/exact_new.py"].similarity == 100
    assert apply_overrides(got["src/exact_new.py"]) == "blueprint"
    assert 50 <= got["src/edited_new.py"].similarity < 90, got["src/edited_new.py"]
    assert apply_overrides(got["src/edited_new.py"]) is None


def test_web_app_fixture_end_to_end(web_app_repo):
    r = web_app_repo
    r.write("frontend/src/App.tsx", "export function App() {\n  return <main>Shop!</main>;\n}\n")
    r.write("frontend/src/styles.css", "main { margin: 1px; }\n")
    r.write("backend/app/auth.py", "def login(user, password):\n    return bool(user)\n")
    r.write("tests/test_auth.py", "def test_login():\n    assert True\n")
    r.write("README.md", "# Shop\n\nUpdated.\n")
    r.stage("frontend", "backend", "tests", "README.md")
    got = {c.path: apply_overrides(c) for c in collect(r.path)}
    assert got == {
        "frontend/src/App.tsx": "polish",
        "frontend/src/styles.css": "polish",
        "backend/app/auth.py": None,
        "tests/test_auth.py": "checkpoint",
        "README.md": "scribble",
    }


def test_ml_fixture_model_binary_is_brainwave(ml_repo):
    r = ml_repo
    r.write("data_science/model.pt", b"\x80\x02newer-weights\x00\xff")
    r.stage("data_science/model.pt")
    [c] = collect(r.path)
    assert c.is_binary and apply_overrides(c) == "brainwave"


def test_docs_fixture_is_one_clean_scribble_group(docs_repo):
    r = docs_repo
    r.write("README.md", "# Handbook\n\nMore.\n")
    r.write("docs/guide.rst", "Guide\n=====\n\nNew.\n")
    r.stage("README.md", "docs")
    changes = collect(r.path)
    assert commit_override(changes).category == "scribble"
    assert {apply_overrides(c) for c in changes} == {"scribble"}
