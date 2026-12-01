import pytest

from whackiest_commit.gitutil import git_dir
from whackiest_commit.hooks import (
    SKIP_ENV, check_skip, commit_msg_main, prepare_commit_msg_main, read_message_first_line,
)

CLEAN = {}  # an explicit empty environment


def test_normal_commit_is_not_skipped(repo):
    assert not check_skip(source="message", message="whack: add x", git_dir=git_dir(repo.path), env=CLEAN).skip


@pytest.mark.parametrize(
    "kwargs, reason",
    [
        ({"env": {SKIP_ENV: "1"}}, SKIP_ENV),
        ({"source": "merge"}, "merge"),
        ({"source": "squash"}, "squash"),
        ({"source": "commit"}, "amend"),
        ({"parent_cmdline": "git commit --amend --no-edit"}, "amend"),
        ({"message": "fixup! whack: add x"}, "fixup"),
        ({"message": 'Revert "whack: add x"'}, "revert"),
        ({"env": {"PRE_COMMIT_COMMIT_MSG_SOURCE": "merge"}}, "merge"),
    ],
)
def test_each_skip_condition(kwargs, reason):
    kwargs.setdefault("env", CLEAN)
    decision = check_skip(**kwargs)
    assert decision.skip and reason in decision.reason


def test_skip_env_must_be_exactly_1():
    assert not check_skip(env={SKIP_ENV: "0"}).skip
    assert not check_skip(env={SKIP_ENV: ""}).skip


def test_amend_flag_only_matches_as_a_whole_argument():
    assert not check_skip(env=CLEAN, parent_cmdline="git commit -m my--amend-note").skip


def _diverge(repo):
    """Two branches editing the same line, so merge/cherry-pick/rebase stop on a conflict."""
    repo.write("f.txt", "base\n")
    repo.stage("f.txt")
    repo.commit("base")
    repo.git("checkout", "-q", "-b", "other")
    repo.write("f.txt", "other\n")
    repo.stage("f.txt")
    repo.commit("other change")
    repo.git("checkout", "-q", "main")
    repo.write("f.txt", "main\n")
    repo.stage("f.txt")
    repo.commit("main change")


def test_merge_in_progress(repo):
    _diverge(repo)
    repo.git("merge", "other", check=False)
    d = check_skip(git_dir=git_dir(repo.path), env=CLEAN)
    assert d.skip and "merge" in d.reason


def test_cherry_pick_in_progress(repo):
    _diverge(repo)
    repo.git("cherry-pick", "other", check=False)
    d = check_skip(git_dir=git_dir(repo.path), env=CLEAN)
    assert d.skip and d.reason == "cherry-pick"


def test_rebase_in_progress(repo):
    _diverge(repo)
    repo.git("rebase", "other", check=False)
    d = check_skip(git_dir=git_dir(repo.path), env=CLEAN)
    assert d.skip and d.reason == "rebase"


def test_squash_merge_in_progress(repo):
    repo.write("f.txt", "base\n")
    repo.stage("f.txt")
    repo.commit("base")
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("g.txt", "g\n")
    repo.stage("g.txt")
    repo.commit("feature work")
    repo.git("checkout", "-q", "main")
    repo.git("merge", "--squash", "feature")
    d = check_skip(git_dir=git_dir(repo.path), env=CLEAN)
    assert d.skip and d.reason == "squash"


def test_read_message_first_line_ignores_comments_and_blank_lines(tmp_path):
    f = tmp_path / "COMMIT_EDITMSG"
    f.write_text("\n# Please enter the commit message\nwhack: add x\n\nbody\n")
    assert read_message_first_line(f) == "whack: add x"
    assert read_message_first_line(tmp_path / "missing") == ""


def test_hook_entry_points_run_and_succeed(repo, monkeypatch, tmp_path):
    monkeypatch.chdir(repo.path)
    msg = tmp_path / "COMMIT_EDITMSG"
    msg.write_text("fixup! whack: add x\n")
    assert prepare_commit_msg_main([str(msg), "message"]) == 0
    assert commit_msg_main([str(msg)]) == 0
