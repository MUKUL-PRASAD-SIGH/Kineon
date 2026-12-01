"""Split flow against real local repositories, with a bare repository as `origin`."""

import os
import shutil
import subprocess
import sys
from datetime import datetime

import pexpect
import pytest

from whackiest_commit.analysis import analyze_staged
from whackiest_commit.config import Config
from whackiest_commit.install import install_direct_hooks
from whackiest_commit.split import SplitError, latest_backup, plan_messages, split, undo_split

SCORE_OLD = "".join(f"if v{i} < limit:\n    use(v{i})\n" for i in range(12))
SCORE_NEW = "".join(f"if v{i} <= limit:\n    use(v{i})\n" for i in range(12))  # a boundary fix


@pytest.fixture
def project(make_repo, tmp_path):
    """A repo with a bare `origin`, one pushed commit, and an existing file to modify."""
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    r = make_repo("work")
    r.write("backend/score.py", SCORE_OLD)
    r.write("backend/app.py", "def main():\n    return 1\n")
    r.write("README.md", "# Project\n")
    r.stage("backend", "README.md")
    r.commit("whack: seed the project")
    G(r, "remote", "add", "origin", str(origin))
    G(r, "push", "-q", "-u", "origin", "main")
    r.origin = origin
    return r


def G(repo, *args):
    """git output without the trailing newline."""
    return repo.git(*args).rstrip("\n")


CFG = Config(push_from_protected=True)  # the fixtures live on `main`, which is protected by default


def stage_worked_example(r):
    """A feature, a fix, tests, docs and a lockfile: five kinds of change."""
    r.write("src/export.py", "".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(150)))
    r.write("backend/score.py", SCORE_NEW)
    r.write("tests/test_export.py", "def test_a():\n    assert 1\n" * 6)
    r.write("docs/export.md", "# Export\n\nsix\nlines\nof\ndocs\n")
    r.write("package-lock.json", "".join(f'"p{i}": {i},\n' for i in range(60)))
    r.stage("src", "backend", "tests", "docs", "package-lock.json")


def state(r):
    return {
        "head": G(r, "rev-parse", "HEAD"), "branch": G(r, "branch", "--show-current"),
        "status": G(r, "status", "--porcelain=v1"), "diff": G(r, "diff"), "cached": G(r, "diff", "--cached"),
        "stash": G(r, "stash", "list"), "branches": G(r, "branch", "--list"),
    }


def files_of(r, rev):
    return sorted(G(r, "show", "--name-only", "--format=", rev).split())


def test_the_worked_example_becomes_five_commits_and_a_pushed_branch(project):
    stage_worked_example(project)
    analysis = analyze_staged(project.path)
    assert [g.category for g in analysis.groups] == ["blueprint", "whack", "unbreak", "checkpoint", "scribble"]
    result = split(analysis, CFG, project.path)
    assert [c.category for c in result.commits] == ["blueprint", "whack", "unbreak", "checkpoint", "scribble"]
    assert result.pushed and result.branch.startswith("split/main-")
    log = G(project, "log", "--format=%s", "-5").splitlines()
    assert [m.split(":")[0] for m in reversed(log)] == ["blueprint", "whack", "unbreak", "checkpoint", "scribble"]
    assert G(project, "branch", "--show-current") == result.branch  # after_split: stay
    assert G(project, "status", "--porcelain") == "" and G(project, "stash", "list") == ""
    assert "Split into 5 commits" in result.summary() and "pushed" in result.summary() and "cancelled" in result.summary()


def test_each_commit_contains_only_its_groups_files_and_a_valid_message(project):
    from whackiest_commit.messages import validate_message

    stage_worked_example(project)
    result = split(analyze_staged(project.path), CFG, project.path)
    by_cat = {c.category: c for c in result.commits}
    assert files_of(project, by_cat["blueprint"].sha) == ["package-lock.json"]
    assert files_of(project, by_cat["whack"].sha) == ["src/export.py"]
    assert files_of(project, by_cat["unbreak"].sha) == ["backend/score.py"]
    assert files_of(project, by_cat["checkpoint"].sha) == ["tests/test_export.py"]
    assert files_of(project, by_cat["scribble"].sha) == ["docs/export.md"]
    for c in result.commits:
        assert validate_message(G(project, "log", "-1", "--format=%s", c.sha)).ok


def test_the_push_lands_on_the_bare_remote_and_heads_match(project):
    stage_worked_example(project)
    result = split(analyze_staged(project.path), CFG, project.path)
    remote_head = subprocess.run(["git", "--git-dir", str(project.origin), "rev-parse", result.branch],
                                 capture_output=True, text=True).stdout.strip()
    assert remote_head == G(project, "rev-parse", "HEAD")
    assert G(project, "rev-parse", "--abbrev-ref", f"{result.branch}@{{upstream}}") == f"origin/{result.branch}"
    assert G(project, "rev-parse", "origin/main") == G(project, "rev-parse", "main")  # main itself is untouched


def test_unstaged_edits_survive_including_in_a_partially_staged_file(project):
    project.write("backend/app.py", "def main():\n    return 1\n\ndef staged_part():\n    return 2\n")
    project.write("src/export.py", "".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(150)))
    project.write("tests/test_export.py", "def test_a():\n    assert 1\n" * 12)
    project.stage("backend/app.py", "src", "tests")
    project.write("backend/app.py", "def main():\n    return 1\n\ndef staged_part():\n    return 2\n\n# unstaged tail\n")
    project.write("README.md", "# Project\n\nunstaged readme edit\n")
    project.write("notes.txt", "untracked notes\n")
    before_worktree = {p: (project.path / p).read_text() for p in ("backend/app.py", "README.md", "notes.txt")}
    analysis = analyze_staged(project.path)
    result = split(analysis, CFG, project.path)
    assert result.parked_restored
    assert {p: (project.path / p).read_text() for p in before_worktree} == before_worktree  # every byte is back
    committed = G(project, "show", f"{result.branch}:backend/app.py")
    assert "staged_part" in committed and "unstaged tail" not in committed  # only the staged part was committed
    status = G(project, "status", "--porcelain")
    assert " M backend/app.py" in status and " M README.md" in status and "?? notes.txt" in status
    assert G(project, "stash", "list") == ""


def test_push_failure_keeps_the_commits_and_prints_the_recovery_command(project):
    stage_worked_example(project)
    shutil.rmtree(project.origin)
    result = split(analyze_staged(project.path), CFG, project.path)
    assert not result.pushed and result.push_error
    assert len(result.commits) == 5 and G(project, "rev-list", "--count", f"main..{result.branch}") == "5"
    assert result.recover_command == f"git push -u origin {result.branch}"
    assert result.recover_command in result.summary() and "Push failed" in result.summary()


def test_no_remote_at_all(make_repo):
    r = make_repo()
    r.write("a.py", "def a():\n    return 1\n")
    r.stage("a.py")
    r.commit("whack: seed")
    stage_worked_example(r)
    result = split(analyze_staged(r.path), CFG, r.path)
    assert not result.pushed and result.push_error and result.recover_command.startswith("git push -u origin split/")


def test_no_push_flag(project):
    stage_worked_example(project)
    result = split(analyze_staged(project.path), CFG, project.path, push=False)
    assert not result.pushed and result.push_skipped == "--no-push"
    assert "To push later" in result.summary()
    assert subprocess.run(["git", "--git-dir", str(project.origin), "rev-parse", "--verify", result.branch],
                          capture_output=True).returncode != 0


def test_on_a_protected_branch_the_commits_are_made_but_nothing_is_pushed(project):
    stage_worked_example(project)  # the branch is main, which is protected by default
    result = split(analyze_staged(project.path), Config(), project.path)
    assert result.original_branch == "main"
    assert not result.pushed and "protected" in result.push_skipped and len(result.commits) == 5
    assert G(project, "rev-parse", "main") == result.original_head  # main was not moved


def test_push_from_protected_can_be_enabled(project):
    stage_worked_example(project)
    result = split(analyze_staged(project.path), CFG, project.path)
    assert result.pushed


def test_a_feature_branch_is_pushed_without_any_override(project):
    G(project, "checkout", "-q", "-b", "feature/export")
    stage_worked_example(project)
    result = split(analyze_staged(project.path), Config(), project.path)
    assert result.branch.startswith("split/feature-export-") and result.pushed


def test_renamed_and_deleted_files_land_in_the_right_groups(project):
    project.write("src/old_name.py", "".join(f"def g{i}(x):\n    return x * {i}\n" for i in range(40)))
    project.write("docs/gone.md", "# gone\n")
    project.stage("src", "docs")
    project.commit("whack: add more files")
    G(project, "push", "-q")
    G(project, "mv", "src/old_name.py", "src/new_name.py")
    G(project, "rm", "-q", "docs/gone.md")
    project.write("src/export.py", "".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(150)))
    project.write("tests/test_export.py", "def test_a():\n    assert 1\n" * 12)
    project.stage("src", "tests")
    analysis = analyze_staged(project.path)
    assert analysis.files["src/new_name.py"]["old_path"] == "src/old_name.py" and analysis.files["docs/gone.md"]["status"] == "D"
    result = split(analysis, CFG, project.path)
    renamed = [c for c in result.commits if "src/new_name.py" in c.files]
    deleted = [c for c in result.commits if "docs/gone.md" in c.files]
    assert len(renamed) == 1 and len(deleted) == 1
    show = G(project, "show", "--name-status", "--format=", "-M", renamed[0].sha)
    assert "R100" in show and "src/old_name.py" in show and "src/new_name.py" in show
    assert "D\tdocs/gone.md" in G(project, "show", "--name-status", "--format=", deleted[0].sha)
    assert G(project, "status", "--porcelain") == ""
    assert not (project.path / "src" / "old_name.py").exists() and not (project.path / "docs" / "gone.md").exists()


def test_two_splits_in_the_same_minute_get_distinct_branches(project):
    stage_worked_example(project)
    now = datetime(2026, 12, 1, 10, 30, 15)
    first = split(analyze_staged(project.path), CFG, project.path, push=False, now=now)
    G(project, "checkout", "-q", "main")
    stage_worked_example(project)
    project.write("src/export.py", "".join(f"def h{i}(x):\n    return x - {i}\n" for i in range(150)))
    project.stage("src")
    second = split(analyze_staged(project.path), CFG, project.path, push=False, now=now)
    assert first.branch == "split/main-20261201-1030" and second.branch == "split/main-20261201-1030-2"
    assert G(project, "branch", "--list", "split/*").count("split/") == 2


def test_detached_head_uses_a_safe_branch_name(project):
    G(project, "checkout", "-q", "--detach")
    stage_worked_example(project)
    result = split(analyze_staged(project.path), CFG, project.path, push=False)
    assert result.original_branch is None and result.branch.startswith("split/detached-")
    assert undo_split(project.path)
    assert G(project, "rev-parse", "--abbrev-ref", "HEAD") == "HEAD"  # back to detached


def test_a_single_kind_of_change_is_not_split(project):
    project.write("docs/a.md", "# a\n")
    project.stage("docs")
    with pytest.raises(SplitError, match="nothing to split"):
        split(analyze_staged(project.path), CFG, project.path)


def test_messages_are_validated_before_anything_is_touched(project):
    stage_worked_example(project)
    analysis = analyze_staged(project.path)
    before = state(project)
    with pytest.raises(SplitError, match="invalid message"):
        split(analysis, CFG, project.path, messages={"whack": "update stuff"})
    with pytest.raises(SplitError, match="invalid message"):
        split(analysis, CFG, project.path, messages={"whack": "unbreak: wrong prefix for this group"})
    assert state(project) == before
    assert plan_messages(analysis, Config(), {"whack": "whack: add the export module"})["whack"] == "whack: add the export module"
    custom = split(analysis, CFG, project.path, messages={"whack": "whack: add the export module"}, push=False)
    assert "whack: add the export module" in G(project, "log", "--format=%s")
    assert custom.commits[1].message == "whack: add the export module"


def test_after_split_return_goes_back_when_there_is_nothing_to_carry(project):
    stage_worked_example(project)
    result = split(analyze_staged(project.path), Config(after_split="return", push_from_protected=True), project.path)
    assert not result.stayed and G(project, "branch", "--show-current") == "main"
    assert G(project, "rev-parse", "main") == result.original_head


# --------------------------------------------------------------------------- undo


def test_undo_split_restores_the_exact_original_state(project):
    project.write("README.md", "# Project\n\nunstaged readme edit\n")  # unstaged work
    project.write("notes.txt", "untracked\n")
    stage_worked_example(project)
    project.write("src/export.py", project.path.joinpath("src/export.py").read_text() + "# unstaged tail\n")  # a NEW file edited after staging
    before = state(project)
    analysis = analyze_staged(project.path)
    result = split(analysis, CFG, project.path)
    assert state(project) != before
    report = undo_split(project.path)
    assert result.branch in report and "git push origin --delete" in report  # it had been pushed
    assert state(project) == before  # head, branch, status, diff, cached diff, stash and branch list
    assert (project.path / "notes.txt").read_text() == "untracked\n"
    assert latest_backup(project.path) is None  # nothing left to undo
    with pytest.raises(SplitError, match="no split to undo"):
        undo_split(project.path)


def test_undo_split_refuses_if_files_changed_since_unless_forced(project):
    stage_worked_example(project)
    before = state(project)
    split(analyze_staged(project.path), CFG, project.path, push=False)
    project.write("README.md", "# Project\n\nedited after the split\n")
    with pytest.raises(SplitError, match="changed since the split"):
        undo_split(project.path)
    undo_split(project.path, force=True)
    assert state(project)["cached"] == before["cached"] and state(project)["head"] == before["head"]


def test_undo_split_after_the_original_branch_moved(project):
    stage_worked_example(project)
    split(analyze_staged(project.path), Config(after_split="return"), project.path, push=False)
    project.write("late.txt", "late\n")
    project.stage("late.txt")
    project.commit("whack: add late file")
    with pytest.raises(SplitError, match="has moved"):
        undo_split(project.path)


def test_a_failure_halfway_rolls_everything_back(project, monkeypatch):
    stage_worked_example(project)
    before = state(project)
    analysis = analyze_staged(project.path)
    import whackiest_commit.split as sp

    real = sp._Git.__call__
    calls = {"commits": 0}

    def flaky(self, *args, **kw):
        if args[:1] == ("commit",):
            calls["commits"] += 1
            if calls["commits"] == 3:
                raise sp.GitError("simulated failure on the third commit")
        return real(self, *args, **kw)

    monkeypatch.setattr(sp._Git, "__call__", flaky)
    with pytest.raises(SplitError, match="rolled back"):
        split(analysis, CFG, project.path)
    monkeypatch.undo()
    assert state(project) == before
    assert G(project, "branch", "--list", "split/*") == ""


def test_nested_commits_do_not_run_our_hooks_again(project):
    install_direct_hooks(project.path)
    stage_worked_example(project)
    env_before = dict(os.environ)
    result = split(analyze_staged(project.path), CFG, project.path, push=False)
    assert len(result.commits) == 5  # would recurse forever (prepare-commit-msg ignores --no-verify) without the guard
    assert dict(os.environ) == env_before


# --------------------------------------------------------------------------- through a real `git commit`


@pytest.fixture
def hooked_project(project, monkeypatch, tmp_path):
    install_direct_hooks(project.path)
    G(project, "config", "core.editor", f"{sys.executable} -m whackiest_commit.tui")
    G(project, "config", "whackiest.fallbackEditor", "true")
    monkeypatch.setenv("WHACKIEST_REVIEW", "terminal")
    monkeypatch.setenv("TERM", "xterm")
    return project


def spawn_commit(repo, *args):
    return pexpect.spawn("git", ["commit", *args], cwd=str(repo.path), env=dict(os.environ), encoding="utf-8",
                         timeout=60, dimensions=(50, 140))


def test_pressing_s_in_a_real_git_commit_splits_pushes_and_cancels_the_commit(hooked_project):
    r = hooked_project
    stage_worked_example(r)
    child = spawn_commit(r)
    child.expect(r"\[s\]plit")
    child.send("s")
    child.expect(pexpect.EOF)
    child.close()
    assert child.exitstatus != 0  # the original commit was cancelled
    assert "Split into 5 commits on split/main-" in child.before
    assert G(r, "branch", "--show-current").startswith("split/main-")
    assert G(r, "rev-list", "--count", "main..HEAD") == "5"
    assert G(r, "status", "--porcelain") == "" and G(r, "stash", "list") == ""
    assert G(r, "rev-parse", "main") == G(r, "rev-parse", "origin/main")  # main untouched
    assert G(r, "log", "--format=%s", "-1").startswith("scribble: ")


def test_commit_dash_a_cannot_be_split_inline(hooked_project):
    r = hooked_project
    r.write("backend/score.py", SCORE_NEW)
    r.write("backend/app.py", "".join(f"def g{i}(x):\n    return x + {i}\n" for i in range(120)))
    r.write("README.md", "# Project\n\n" + "words and more words\n" * 30)
    r.stage("backend", "README.md")
    G(r, "commit", "-q", "-m", "whack: stage point", "--no-verify")
    r.write("backend/score.py", SCORE_OLD)
    r.write("backend/app.py", "def main():\n    return 1\n")
    r.write("README.md", "# Project\n")
    before = state(r)
    child = spawn_commit(r, "-a")
    child.expect(r"\[s\]plit")
    child.send("s")
    child.expect(pexpect.EOF)
    child.close()
    assert child.exitstatus != 0 and "temporary index" in child.before and "whack split" in child.before
    assert state(r) == before


def test_whack_split_cli_and_undo_cli(project):
    stage_worked_example(project)
    env = {**os.environ}
    cmd = [sys.executable, "-m", "whackiest_commit.cli"]
    dry = subprocess.run([*cmd, "split", "--dry-run"], cwd=project.path, capture_output=True, text=True, env=env)
    assert dry.returncode == 0 and "5 commits would be created" in dry.stdout and G(project, "branch", "--show-current") == "main"
    no_tty = subprocess.run([*cmd, "split"], cwd=project.path, capture_output=True, text=True, env=env, start_new_session=True)
    assert no_tty.returncode == 1 and "--yes" in no_tty.stderr
    before = state(project)
    done = subprocess.run([*cmd, "split", "--yes", "--no-push"], cwd=project.path, capture_output=True, text=True, env=env)
    assert done.returncode == 0 and "Split into 5 commits" in done.stdout, done.stderr
    undone = subprocess.run([*cmd, "undo-split"], cwd=project.path, capture_output=True, text=True, env=env)
    assert undone.returncode == 0 and "Restored" in undone.stdout
    assert state(project) == before
    again = subprocess.run([*cmd, "undo-split"], cwd=project.path, capture_output=True, text=True, env=env)
    assert again.returncode == 1 and "no split to undo" in again.stderr


def test_whack_split_with_a_single_kind_of_change(project):
    project.write("docs/a.md", "# a\n")
    project.stage("docs")
    out = subprocess.run([sys.executable, "-m", "whackiest_commit.cli", "split", "--yes"], cwd=project.path,
                         capture_output=True, text=True)
    assert out.returncode == 0 and "nothing to split" in out.stdout
