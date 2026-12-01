import pytest

from whackiest_commit.collector import StagedChange
from whackiest_commit.config import DEFAULT_PREFIXES, Config
from whackiest_commit.messages import (
    EXAMPLES, describe_object, first_line, format_failure, humanize, prefix_help, suggest_message, validate_message,
)

PROBLEM_STATEMENT_EXAMPLES = [
    "whack: add google login",
    "unbreak: resolve API timeout issue",
    "brainwave: implement prediction pipeline",
    "polish: improve dashboard layout",
    "scribble: update installation guide",
]


def change(path, added="", status="M", removed=""):
    return StagedChange(path=path, status=status, lines_added=len(added.splitlines()), lines_removed=len(removed.splitlines()),
                        added_text=added, removed_text=removed)


# --------------------------------------------------------------------------- validator


@pytest.mark.parametrize("msg", PROBLEM_STATEMENT_EXAMPLES + ["checkpoint: add tests for auth", "tune: cache lookups", "experiment: try x"])
def test_validator_accepts_the_examples(msg):
    assert validate_message(msg).ok, validate_message(msg).errors


@pytest.mark.parametrize("category", sorted(DEFAULT_PREFIXES))
def test_the_help_examples_themselves_are_valid(category):
    assert EXAMPLES[category].startswith(category + ": ") and validate_message(EXAMPLES[category]).ok


@pytest.mark.parametrize(
    "msg, fragment",
    [
        ("update stuff", "nine prefixes"),
        ("Fix: bug", "nine prefixes"),
        ("whack: ", "write a description"),
        ("whack:", "write a description"),
        ("whack: add feature.", "period"),
        ("whack: " + "x" * 80, "limit is 72"),
        ("feat: add login", "nine prefixes"),
        ("Whack: add login", "lower case"),
        ("whack:add login", "write a description"),
        ("whack: ab", "at least 3"),
        ("whack: wip", "says nothing"),
        ("scribble: update", "says nothing"),
        ("unbreak: Fix.", "says nothing"),
        ("", "empty"),
        ("# only a comment\n", "empty"),
    ],
)
def test_validator_rejects(msg, fragment):
    v = validate_message(msg)
    assert not v.ok and any(fragment in e for e in v.errors), v.errors


def test_exactly_72_characters_is_allowed_and_73_is_not():
    ok = "whack: " + "a" * 65
    assert len(ok) == 72 and validate_message(ok).ok
    assert not validate_message(ok + "a").ok


def test_validator_checks_the_first_line_and_ignores_comments_and_body():
    msg = "# a comment first\n\nwhack: add export csv\n\nA long body. It can end with periods.\n"
    assert first_line(msg) == "whack: add export csv" and validate_message(msg).ok


def test_banned_word_is_only_banned_alone():
    assert validate_message("unbreak: fix login crash").ok
    assert not validate_message("unbreak: fix").ok


def test_validator_uses_configured_limits():
    cfg = Config(subject_max_len=20, description_min_len=6, banned_words=["junk"])
    assert not validate_message("whack: add google login", cfg).ok
    assert not validate_message("whack: abcde", cfg).ok
    assert not validate_message("whack: junk", cfg).ok
    assert validate_message("whack: add login", cfg).ok


def test_failure_output_lists_the_nine_prefixes_with_meanings_and_an_example():
    out = format_failure(validate_message("update stuff"))
    for prefix, meaning in DEFAULT_PREFIXES.items():
        assert prefix in out and meaning in out
    assert "whack: add google login" in out and "rejected" in out and "'update stuff'" in out
    assert prefix_help().count("\n") >= 9


# --------------------------------------------------------------------------- generation


@pytest.mark.parametrize("category", sorted(DEFAULT_PREFIXES))
def test_every_prefix_produces_a_message_that_passes_the_validator(category):
    for changes in (
        [change("backend/app/auth.py", "def login():\n    pass")],
        [change("a/b.py", "x"), change("a/c.py", "y")],
        [change("README.md", "# t", status="A")],
        [change("package-lock.json", "x")],
        [],
    ):
        msg = suggest_message(category, changes)
        assert msg.startswith(category + ": ") and validate_message(msg).ok, msg


def test_message_uses_the_new_public_symbol():
    assert suggest_message("whack", [change("backend/app/export.py", "def export_csv(pid):\n    pass", status="A")]) == "whack: add export csv"
    assert suggest_message("whack", [change("a.kt", "class AuthRoutes {}\nfun _hidden() {}")]) == "whack: add auth routes"


def test_message_falls_back_to_the_file_name():
    assert suggest_message("unbreak", [change("backend/app/score.py", "x = 2", removed="x = 1")]) == "unbreak: resolve score issue"
    assert suggest_message("scribble", [change("README.md", "# t")]) == "scribble: update readme"
    assert suggest_message("scribble", [change("docs/guide.rst", "t", status="A")]) == "scribble: add guide"
    assert suggest_message("checkpoint", [change("tests/test_auth.py", "assert 1", status="A")]) == "checkpoint: add tests for auth"
    assert suggest_message("checkpoint", [change("src/Button.test.tsx", "x")]) == "checkpoint: test button"
    assert suggest_message("blueprint", [change("backend/uv.lock", "x")]) == "blueprint: refactor dependencies"
    assert suggest_message("blueprint", [change("package-lock.json", "x")]) == "blueprint: refactor dependencies"


def test_message_uses_the_common_directory_for_several_files():
    files = [change("backend/app/sense/a.py", "x"), change("backend/app/sense/b.py", "y")]
    assert suggest_message("tune", files) == "tune: optimize sense"
    assert describe_object([change("x/one.py", "1"), change("y/one.py", "2")]) == "one"
    assert describe_object([]) == "project"


def test_all_new_files_use_the_add_verbs():
    assert suggest_message("polish", [change("ui/card.css", "a", status="A")]) == "polish: add card"
    assert suggest_message("polish", [change("ui/card.css", "a")]) == "polish: improve card"


def test_long_messages_are_cut_at_a_word_boundary_within_72_characters():
    long = change("a/" + "very_long_module_name_" * 6 + ".py", "x")
    msg = suggest_message("unbreak", [long])
    assert len(msg) <= 72 and validate_message(msg).ok


def test_humanize():
    assert humanize("export_csv") == "export csv"
    assert humanize("AuthRoutes") == "auth routes"
    assert humanize("get-user.v2") == "get user v2"


def test_tests_are_described_by_what_they_test_not_by_helpers():
    helper = "def make_repo(tmp):\n    return tmp\n\ndef test_split_works():\n    assert 1\n"
    assert suggest_message("checkpoint", [change("tests/test_split.py", helper, status="A")]) == "checkpoint: add tests for split"
    two = [change("tests/test_split.py", helper), change("tests/test_tui.py", "def test_a():\n    assert 1")]
    assert suggest_message("checkpoint", two) == "checkpoint: test split and tui"
    many = two + [change(f"tests/test_m{i}.py", "x") for i in range(3)]
    assert suggest_message("checkpoint", many) == "checkpoint: test split, tui and 3 more"
