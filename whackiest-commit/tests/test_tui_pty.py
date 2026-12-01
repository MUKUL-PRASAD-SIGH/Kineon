"""Integration: run a real `git commit` inside a pseudo-terminal and press real keys."""

import os
import stat
import sys

import pexpect
import pytest

from whackiest_commit.install import install_direct_hooks


@pytest.fixture
def term_repo(make_repo, monkeypatch, tmp_path):
    r = make_repo()
    r.write("README.md", "# Project\n")
    r.write("backend/app/main.py", "def main():\n    return 1\n")
    r.stage("README.md", "backend")
    r.commit("whack: seed the project")
    install_direct_hooks(r.path)
    r.git("config", "core.editor", f"{sys.executable} -m whackiest_commit.tui")
    opened = tmp_path / "fallback-opened"
    editor = tmp_path / "fallback.sh"
    editor.write_text(f'#!/bin/sh\ntouch "{opened}"\n')
    editor.chmod(editor.stat().st_mode | stat.S_IEXEC)
    r.git("config", "whackiest.fallbackEditor", str(editor))
    monkeypatch.setenv("WHACKIEST_REVIEW", "terminal")
    monkeypatch.setenv("TERM", "xterm")
    r.fallback_marker = opened
    return r


def spawn(repo, *args):
    child = pexpect.spawn("git", ["commit", *args], cwd=str(repo.path), env=dict(os.environ), encoding="utf-8",
                          timeout=30, dimensions=(40, 120))
    return child


def finish(child):
    child.expect(pexpect.EOF)
    child.close()
    return child.exitstatus


def message(repo):
    return repo.git("log", "-1", "--format=%B").strip()


def snapshot(repo):
    return (repo.git("rev-parse", "HEAD"), repo.git("status", "--porcelain=v1"), repo.git("diff", "--cached"),
            repo.git("stash", "list"), repo.git("branch", "--list"))


def stage_test_file(repo):
    repo.write("tests/test_a.py", "def test_a():\n    assert 1 == 1\n")
    repo.stage("tests/test_a.py")


def test_enter_accepts_and_the_editor_is_skipped(term_repo):
    stage_test_file(term_repo)
    child = spawn(term_repo)
    child.expect("Suggested commit message")
    child.expect(r"\[Enter\] accept")
    child.send("\r")
    assert finish(child) == 0
    assert message(term_repo) == "checkpoint: add tests for a"
    assert not term_repo.fallback_marker.exists()  # whack-editor did nothing: already approved


def test_edit_the_message_with_real_keystrokes(term_repo):
    stage_test_file(term_repo)
    child = spawn(term_repo)
    child.expect(r"\[Enter\] accept")
    child.send("e")
    child.expect("message> ")
    child.send("\x01\x0b")  # Ctrl+A, Ctrl+K: clear the pre-filled line
    child.send("whack: add café login ☕")
    child.send("\r")
    child.expect(r"\[Enter\] accept")
    child.send("\r")
    assert finish(child) == 0
    assert message(term_repo) == "whack: add café login ☕"


def test_backspace_arrows_and_paste_in_the_edit_line(term_repo):
    stage_test_file(term_repo)
    child = spawn(term_repo)
    child.expect(r"\[Enter\] accept")
    child.send("e")
    child.expect("message> ")
    child.send("\x7f\x7f")  # backspace twice: "...tests for a" -> "...tests for"
    child.send("\x1b[D\x1b[D\x1b[D")  # left three characters
    child.send("\x7f")  # delete one before the cursor
    child.send("\x1b[F")  # End
    child.send(" \x1b[200~pasted, text\x1b[201~")  # bracketed paste
    child.send("\r")
    child.expect(r"\[Enter\] accept")
    child.send("\r")
    assert finish(child) == 0
    assert message(term_repo) == "checkpoint: add testsfor pasted, text"


def test_prefix_key_changes_the_prefix(term_repo):
    stage_test_file(term_repo)
    child = spawn(term_repo)
    child.expect(r"\[Enter\] accept")
    child.send("p")
    child.expect("Pick a prefix")
    child.send("3")  # polish
    child.expect(r"\[Enter\] accept")
    child.send("\r")
    assert finish(child) == 0
    assert message(term_repo) == "polish: add tests for a"


@pytest.mark.parametrize("keys", ["q", "\x03"])
def test_quit_and_ctrl_c_abort_and_change_nothing(term_repo, keys):
    stage_test_file(term_repo)
    before = snapshot(term_repo)
    child = spawn(term_repo)
    child.expect(r"\[Enter\] accept")
    child.send(keys)
    assert finish(child) != 0
    assert snapshot(term_repo) == before
    assert term_repo.git("log", "--oneline").count("\n") == 1  # still just the seed commit


def test_ctrl_c_inside_the_edit_line_aborts_too(term_repo):
    stage_test_file(term_repo)
    before = snapshot(term_repo)
    child = spawn(term_repo)
    child.expect(r"\[Enter\] accept")
    child.send("e")
    child.expect("message> ")
    child.send("\x03")
    assert finish(child) != 0
    assert snapshot(term_repo) == before


def test_unknown_keys_are_ignored(term_repo):
    stage_test_file(term_repo)
    child = spawn(term_repo)
    child.expect(r"\[Enter\] accept")
    child.send("zx9 ")
    child.send("\r")
    assert finish(child) == 0
    assert message(term_repo) == "checkpoint: add tests for a"


def mixed(repo):
    repo.write("src/export.py", "".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(150)))
    repo.write("tests/test_export.py", "".join(f"def test_{i}():\n    assert {i} == {i}\n" for i in range(50)))
    repo.stage("src", "tests")


def test_mixed_menu_one_commit(term_repo):
    mixed(term_repo)
    child = spawn(term_repo)
    child.expect(r"\[s\]plit")
    child.send("o")
    child.expect(r"\[Enter\] accept")
    child.send("\r")
    assert finish(child) == 0
    assert message(term_repo).startswith("whack: add ")
    assert len(term_repo.git("show", "--name-only", "--format=", "HEAD").split()) == 2  # both files in one commit


def test_mixed_menu_abort_changes_nothing(term_repo):
    mixed(term_repo)
    before = snapshot(term_repo)
    child = spawn(term_repo)
    child.expect(r"\[s\]plit")
    child.send("a")
    assert finish(child) != 0
    assert snapshot(term_repo) == before


def test_the_editor_runs_when_the_message_was_not_approved_in_the_terminal(term_repo, monkeypatch):
    monkeypatch.setenv("WHACKIEST_REVIEW", "off")  # no terminal review, so nothing was approved
    stage_test_file(term_repo)
    child = spawn(term_repo)
    assert finish(child) == 0
    assert term_repo.fallback_marker.exists()  # whack-editor handed over to the stored editor
    assert message(term_repo) == "checkpoint: add tests for a"


def test_no_tty_aborts_with_the_instruction(term_repo):
    stage_test_file(term_repo)
    before = snapshot(term_repo)
    proc = term_repo.run("commit")  # a new session: no controlling terminal, like an IDE commit button
    assert proc.returncode != 0
    assert "Run `git commit` from a terminal, or set WHACKIEST_SKIP=1" in proc.stderr
    assert snapshot(term_repo) == before


def test_no_tty_is_fine_when_a_message_is_given(term_repo):
    stage_test_file(term_repo)
    proc = term_repo.run("commit", "-m", "checkpoint: add the a test")
    assert proc.returncode == 0, proc.stderr  # nothing to review: IDE buttons that pass a message keep working


def test_skip_env_avoids_the_prompt(term_repo, monkeypatch):
    monkeypatch.setenv("WHACKIEST_SKIP", "1")
    stage_test_file(term_repo)
    proc = term_repo.run("commit", "-m", "anything")
    assert proc.returncode == 0
