"""End to end with real git: hooks installed in a fixture repo, real `git commit`."""

import json
import os
import shutil
import subprocess
import sys

import pytest

from whackiest_commit.analysis import analyze_staged, cache_path, load_analysis, save_analysis
from whackiest_commit.gitutil import git_dir
from whackiest_commit.install import ForeignHookError, MARKER, hooks_dir, install_direct_hooks, uninstall_direct_hooks


@pytest.fixture
def hooked(make_repo, monkeypatch):
    r = make_repo()
    r.write("README.md", "# Project\n")
    r.write("backend/app/main.py", "def main():\n    return 1\n")
    r.stage("README.md", "backend")
    r.commit("whack: seed the project")
    install_direct_hooks(r.path)
    monkeypatch.setenv("GIT_EDITOR", "true")  # accept the prefilled message without a real editor
    return r


def last_message(repo):
    return repo.git("log", "-1", "--format=%B").strip()


def commits(repo):
    return int(repo.git("rev-list", "--count", "HEAD").strip())


def test_a_real_commit_gets_a_correctly_prefixed_message(hooked):
    hooked.write("tests/test_a.py", "def test_a():\n    assert 1 == 1\n")
    hooked.stage("tests/test_a.py")
    proc = hooked.run("commit")
    assert proc.returncode == 0, proc.stderr
    assert last_message(hooked) == "checkpoint: add tests for a"


@pytest.mark.parametrize(
    "path, content, prefix",
    [
        ("README.md", "# Project\n\nMore words here.\n", "scribble: update readme"),
        ("docs/guide.md", "# Guide\n", "scribble: add guide"),
        ("frontend/styles.css", "main { padding: 4px; }\n", "polish: add styles"),
        ("data_science/model.pt", b"\x80\x02weights\x00\xff", "brainwave: add model"),
        ("package-lock.json", '{"lockfileVersion": 3}\n', "blueprint: add dependencies"),
        ("experiments/idea.py", "print(1)\n", "experiment: try idea"),
    ],
)
def test_prefix_for_different_kinds_of_files(hooked, path, content, prefix):
    hooked.write(path, content)
    hooked.stage(path)
    assert hooked.run("commit").returncode == 0
    assert last_message(hooked) == prefix


def test_the_comment_block_is_shown_in_the_editor_but_not_committed(hooked, tmp_path, monkeypatch):
    seen = tmp_path / "seen.txt"
    editor = tmp_path / "editor.sh"
    editor.write_text(f'#!/bin/sh\ncp "$1" "{seen}"\n')
    editor.chmod(0o755)
    monkeypatch.setenv("GIT_EDITOR", str(editor))
    hooked.write("tests/test_a.py", "def test_a():\n    assert 1\n")
    hooked.stage("tests/test_a.py")
    assert hooked.run("commit").returncode == 0
    text = seen.read_text()
    assert text.startswith("checkpoint: add tests for a\n")
    assert "wHACKiest Commit" in text and "100.0%" in text and "tests/test_a.py -> checkpoint" in text
    assert "wHACKiest" not in last_message(hooked)


def test_a_bad_message_is_rejected_with_help_and_no_commit_is_created(hooked):
    before = commits(hooked)
    hooked.write("a.py", "x = 1\n")
    hooked.stage("a.py")
    proc = hooked.run("commit", "-m", "update stuff")
    assert proc.returncode != 0
    assert "rejected" in proc.stderr and "Valid prefixes:" in proc.stderr and "whack: add google login" in proc.stderr
    assert commits(hooked) == before
    assert hooked.staged_names() == ["a.py"]  # nothing lost


def test_a_good_message_given_with_dash_m_is_kept(hooked):
    hooked.write("a.py", "x = 1\n")
    hooked.stage("a.py")
    assert hooked.run("commit", "-m", "whack: add the thing").returncode == 0
    assert last_message(hooked) == "whack: add the thing"


def test_skip_env_bypasses_validation(hooked):
    hooked.write("a.py", "x = 1\n")
    hooked.stage("a.py")
    proc = subprocess.run(["git", "commit", "-m", "wip"], cwd=hooked.path, capture_output=True, text=True,
                          env={**os.environ, "WHACKIEST_SKIP": "1"})
    assert proc.returncode == 0 and last_message(hooked) == "wip"


def test_amend_skips_the_hooks(hooked):
    hooked.write("a.py", "x = 1\n")
    hooked.stage("a.py")
    assert hooked.run("commit", "-m", "whack: add a").returncode == 0
    proc = hooked.run("commit", "--amend", "-m", "not a valid message at all")
    assert proc.returncode == 0, proc.stderr
    assert last_message(hooked) == "not a valid message at all"
    assert hooked.run("commit", "--amend", "--no-edit").returncode == 0  # reused message, still no complaints


def test_merge_commit_skips_the_hooks(hooked):
    hooked.git("checkout", "-q", "-b", "other")
    hooked.write("o.txt", "o\n")
    hooked.stage("o.txt")
    hooked.commit("whack: add o")
    hooked.git("checkout", "-q", "main")
    hooked.write("m.txt", "m\n")
    hooked.stage("m.txt")
    hooked.commit("whack: add m")
    proc = hooked.run("merge", "--no-ff", "other", "-m", "Merge branch 'other'")
    assert proc.returncode == 0, proc.stderr
    assert last_message(hooked) == "Merge branch 'other'"


def test_revert_and_fixup_messages_pass(hooked):
    hooked.write("a.py", "x = 1\n")
    hooked.stage("a.py")
    hooked.commit("whack: add a")
    hooked.write("b.py", "y = 1\n")
    hooked.stage("b.py")
    assert hooked.run("commit", "-m", "fixup! whack: add a").returncode == 0
    assert hooked.run("revert", "--no-edit", "HEAD").returncode == 0


def test_pre_commit_writes_the_cache_and_prepare_commit_msg_consumes_it(hooked, tmp_path, monkeypatch):
    from whackiest_commit.hooks import prepare_commit_msg_main

    hooked.write("tests/test_a.py", "def test_a():\n    assert 1\n")
    hooked.stage("tests/test_a.py")
    proc = subprocess.run([sys.executable, "-m", "whackiest_commit.hooks", "pre-commit"], cwd=hooked.path,
                          capture_output=True, text=True)
    assert proc.returncode == 0 and "DOMINANT" in proc.stdout
    path = cache_path(hooked.path)
    assert path.is_file() and path.parent.name == "whackiest" and path.parent.parent == git_dir(hooked.path)
    data = json.loads(path.read_text())
    assert data["verdict"] == "DOMINANT" and data["groups"][0]["category"] == "checkpoint"
    # prepare-commit-msg must use the cache (not recompute): doctor the cached message and call it
    data["groups"][0]["message"] = "checkpoint: message that came from the cache"
    path.write_text(json.dumps(data))
    msg = tmp_path / "COMMIT_EDITMSG"
    msg.write_text("# git's own template\n")
    monkeypatch.chdir(hooked.path)
    assert prepare_commit_msg_main([str(msg)]) == 0
    text = msg.read_text()
    assert text.startswith("checkpoint: message that came from the cache\n") and "# git's own template" in text


def test_a_stale_cache_is_recomputed(hooked):
    hooked.write("tests/test_a.py", "def test_a():\n    assert 1\n")
    hooked.stage("tests/test_a.py")
    stale = analyze_staged(hooked.path)
    stale.groups[0].message = "checkpoint: stale cache entry"
    save_analysis(stale, hooked.path)
    hooked.write("README.md", "# Project\n\nchanged\n")
    hooked.stage("README.md")  # the index changed after the cache was written
    assert load_analysis(hooked.path) is None
    assert load_analysis(hooked.path, require_fresh=False) is not None
    assert hooked.run("commit").returncode == 0
    assert "stale" not in last_message(hooked)


def test_mixed_changes_print_the_groups_and_suggest_whack_split(hooked):
    hooked.write("backend/app/export.py", "".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(40)))
    hooked.write("tests/test_export.py", "".join(f"def test_{i}():\n    assert {i} == {i}\n" for i in range(30)))
    hooked.write("package-lock.json", "".join(f'"p{i}": 1,\n' for i in range(30)))
    hooked.stage("backend", "tests", "package-lock.json")
    proc = hooked.run("commit")
    assert proc.returncode == 0, proc.stderr
    output = proc.stdout + proc.stderr  # git sends hook output to stderr
    assert "MIXED" in output and "whack split" in output
    assert last_message(hooked).startswith("whack: add ")


def test_a_secret_is_flagged_in_the_comment_block(hooked, tmp_path, monkeypatch):
    seen = tmp_path / "seen.txt"
    editor = tmp_path / "editor.sh"
    editor.write_text(f'#!/bin/sh\ncp "$1" "{seen}"\n')
    editor.chmod(0o755)
    monkeypatch.setenv("GIT_EDITOR", str(editor))
    hooked.write("config.py", 'KEY = "' + "AKIA" + 'IOSFODNN7EXAMPLE"\n')
    hooked.stage("config.py")
    assert hooked.run("commit").returncode == 0
    text = seen.read_text()
    assert "WARNING: possible secrets in config.py" in text and ("AKIA" + "IOSFODNN7EXAMPLE") not in text


def test_a_broken_config_blocks_with_a_clear_message(hooked):
    hooked.write(".whackiest.yaml", "share_dominat: 1\n")
    hooked.write("a.py", "x = 1\n")
    hooked.stage("a.py")
    proc = hooked.run("commit", "-m", "whack: add a")
    assert proc.returncode != 0 and "did you mean 'share_dominant'" in proc.stderr


def test_empty_commit_is_left_to_git(hooked):
    proc = hooked.run("commit", "--allow-empty", "-m", "whack: nothing")
    assert proc.returncode == 0


# --------------------------------------------------------------------------- installing


def test_install_is_idempotent_and_never_overwrites_a_foreign_hook(make_repo):
    r = make_repo()
    paths = install_direct_hooks(r.path)
    assert [p.name for p in paths] == ["pre-commit", "prepare-commit-msg", "commit-msg"]
    assert all(MARKER in p.read_text() and os.access(p, os.X_OK) for p in paths)
    install_direct_hooks(r.path)  # again: fine
    (hooks_dir(r.path) / "pre-commit").write_text("#!/bin/sh\necho mine\n")
    with pytest.raises(ForeignHookError):
        install_direct_hooks(r.path)
    assert (hooks_dir(r.path) / "pre-commit").read_text().endswith("echo mine\n")
    assert len(uninstall_direct_hooks(r.path)) == 2  # only ours are removed


# --------------------------------------------------------------------------- the pre-commit framework


@pytest.mark.skipif(shutil.which("pre-commit") is None and not os.path.exists(os.path.join(os.path.dirname(sys.executable), "pre-commit")),
                    reason="pre-commit framework not installed")
def test_hooks_work_through_the_pre_commit_framework(make_repo, monkeypatch):
    framework = os.path.join(os.path.dirname(sys.executable), "pre-commit")
    r = make_repo()
    r.write("README.md", "# x\n")
    r.stage("README.md")
    r.commit("scribble: seed")
    py = sys.executable
    r.write(".pre-commit-config.yaml", f"""repos:
  - repo: local
    hooks:
      - id: whackiest-classify
        name: classify
        entry: {py} -m whackiest_commit.hooks pre-commit
        language: system
        stages: [pre-commit]
        pass_filenames: false
        always_run: true
        verbose: true
      - id: whackiest-prepare-msg
        name: prepare
        entry: {py} -m whackiest_commit.hooks prepare-commit-msg
        language: system
        stages: [prepare-commit-msg]
        always_run: true
      - id: whackiest-validate-msg
        name: validate
        entry: {py} -m whackiest_commit.hooks commit-msg
        language: system
        stages: [commit-msg]
        always_run: true
""")
    r.stage(".pre-commit-config.yaml")
    r.commit("blueprint: add pre-commit config")
    install = subprocess.run(
        [framework, "install", "--hook-type", "pre-commit", "--hook-type", "prepare-commit-msg", "--hook-type", "commit-msg"],
        cwd=r.path, capture_output=True, text=True)
    assert install.returncode == 0, install.stderr
    monkeypatch.setenv("GIT_EDITOR", "true")
    r.write("tests/test_a.py", "def test_a():\n    assert 1\n")
    r.stage("tests/test_a.py")
    ok = r.run("commit")
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert last_message(r) == "checkpoint: add tests for a"
    r.write("b.py", "x = 1\n")
    r.stage("b.py")
    bad = r.run("commit", "-m", "update stuff")
    assert bad.returncode != 0 and "Valid prefixes:" in bad.stdout + bad.stderr
    skipped = r.run("commit", "--amend", "-m", "anything goes on amend")
    assert skipped.returncode == 0, skipped.stdout + skipped.stderr
