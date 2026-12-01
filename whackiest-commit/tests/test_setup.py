"""setup.sh, install/uninstall and doctor, against real repositories with scripted answers."""

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from fixture_repos import WEB_APP
from whackiest_commit.config import Config, load_config
from whackiest_commit.doctor import FAIL, OK, WARN, run_doctor
from whackiest_commit.install import (
    install_repo, restore_editor, set_editor,
)
from whackiest_commit.llm import BASE_URL_ENV
from whackiest_commit.templates import PRE_COMMIT_CONFIG, WHACKIEST_YAML

SETUP = Path(__file__).resolve().parent.parent / "setup.sh"
BIN = Path(sys.executable).parent
KEY = "AIzaFakeKeyForTests-0123456789abcdefghijk"


@pytest.fixture
def clone(make_repo, tmp_path, monkeypatch):
    """A fresh clone of a fixture repo, as a teammate would have it."""
    origin = make_repo("origin")
    origin.seed(WEB_APP)
    path = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(origin.path), str(path)], check=True, capture_output=True)
    from conftest import Repo

    r = Repo(path)
    r.git("config", "user.name", "Test User")
    r.git("config", "user.email", "test@example.com")
    r.git("config", "commit.gpgsign", "false")
    monkeypatch.setenv("PATH", f"{BIN}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("WHACKIEST_PYTHON", sys.executable)
    monkeypatch.setenv("WHACKIEST_SKIP_INSTALL", "1")
    monkeypatch.setenv("EDITOR", "true")  # becomes the stored fallback editor
    monkeypatch.delenv("VISUAL", raising=False)
    return r


def run_setup(repo, stdin="\n", extra_env=None):
    env = {**os.environ, **(extra_env or {})}
    return subprocess.run(["bash", str(SETUP)], cwd=repo.path, input=stdin, capture_output=True, text=True, env=env,
                          start_new_session=True, timeout=120)


def key_file():
    return Path.home() / ".config" / "whackiest" / "env"


def hooks_dir(repo):
    return repo.path / ".git" / "hooks"


def commit_a_test(repo, name="tests/test_x.py"):
    repo.write(name, "def test_x():\n    assert 1\n")
    repo.stage(name)
    proc = repo.run("commit")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return repo.git("log", "-1", "--format=%s").strip()


# --------------------------------------------------------------------------- setup.sh


def test_setup_installs_the_three_hooks_and_commits_then_work(clone):
    proc = run_setup(clone)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for stage in ("pre-commit", "prepare-commit-msg", "commit-msg"):
        assert (hooks_dir(clone) / stage).is_file(), stage
    assert (clone.path / ".pre-commit-config.yaml").read_text() == PRE_COMMIT_CONFIG
    assert (clone.path / ".whackiest.yaml").read_text() == WHACKIEST_YAML
    assert "whack-editor" in clone.git("config", "--local", "core.editor") or "whackiest_commit.tui" in clone.git("config", "--local", "core.editor")
    assert clone.git("config", "--local", "whackiest.fallbackEditor").strip() == "true"
    assert "Done." in proc.stdout and "doctor" not in proc.stderr
    assert commit_a_test(clone) == "checkpoint: add tests for x"


def test_running_setup_twice_changes_nothing_harmful(clone):
    run_setup(clone)
    config_before = (clone.path / ".pre-commit-config.yaml").read_text()
    hook_before = (hooks_dir(clone) / "commit-msg").read_text()
    second = run_setup(clone)
    assert second.returncode == 0, second.stderr
    assert (clone.path / ".pre-commit-config.yaml").read_text() == config_before
    assert (hooks_dir(clone) / "commit-msg").read_text() == hook_before
    assert config_before.count("id: whackiest-classify") == 1 and (clone.path / ".pre-commit-config.yaml").read_text().count("repo: local") == 1
    assert clone.git("config", "--local", "whackiest.fallbackEditor").strip() == "true"  # not overwritten with the shim itself
    assert commit_a_test(clone).startswith("checkpoint:")


def test_skipping_the_key_creates_no_file_and_the_hooks_run_rules_only(clone):
    proc = run_setup(clone, "\n")
    assert proc.returncode == 0 and "rules only" in proc.stdout
    assert not key_file().exists()
    assert commit_a_test(clone).startswith("checkpoint:")


def test_a_valid_key_is_verified_and_stored_with_mode_600(clone, fake_server):
    proc = run_setup(clone, KEY + "\n", {BASE_URL_ENV: fake_server.url})
    assert proc.returncode == 0, proc.stderr
    assert "Key verified" in proc.stdout
    assert key_file().read_text() == f"GEMINI_API_KEY={KEY}\n"
    assert stat.S_IMODE(key_file().stat().st_mode) == 0o600  # exactly 600
    assert stat.S_IMODE(key_file().parent.stat().st_mode) & 0o077 == 0  # the directory is private too
    assert fake_server.calls and fake_server.calls[0]["key"] == KEY and fake_server.calls[0]["path"].startswith("/v1beta/models/")


def test_the_key_never_appears_in_output_the_repo_or_git_config(clone, fake_server):
    proc = run_setup(clone, KEY + "\n", {BASE_URL_ENV: fake_server.url})
    commit_a_test(clone)
    assert KEY not in proc.stdout and KEY not in proc.stderr
    tracked = clone.git("grep", "-I", "-l", KEY, check=False)
    assert tracked == ""  # no tracked file
    for path in clone.path.rglob("*"):
        if path.is_file() and ".venv" not in path.parts:
            try:
                assert KEY not in path.read_text(errors="ignore"), path
            except OSError:
                pass


def test_an_invalid_key_is_not_saved_and_setup_continues(clone, fake_server):
    fake_server.status = 403
    proc = run_setup(clone, KEY + "\n", {BASE_URL_ENV: fake_server.url})
    assert proc.returncode == 0, proc.stderr
    assert "rejected" in proc.stdout and not key_file().exists()
    assert (hooks_dir(clone) / "commit-msg").is_file()  # the rest of the setup still happened


def test_a_key_that_is_ok_but_with_an_unknown_model_is_saved_with_a_warning(clone, fake_server):
    fake_server.status = 404
    proc = run_setup(clone, KEY + "\n", {BASE_URL_ENV: fake_server.url})
    assert "llm_model" in proc.stdout and key_file().read_text() == f"GEMINI_API_KEY={KEY}\n"


def test_when_google_cannot_be_reached_the_developer_decides(clone):
    dead = {BASE_URL_ENV: "http://127.0.0.1:9"}
    no = run_setup(clone, KEY + "\nn\n", dead)
    assert "Could not verify" in no.stdout and not key_file().exists()
    run_setup(clone, KEY + "\ny\n", dead)
    assert key_file().exists() and stat.S_IMODE(key_file().stat().st_mode) == 0o600


def test_an_existing_key_can_be_kept_or_replaced(clone, fake_server):
    env = {BASE_URL_ENV: fake_server.url}
    run_setup(clone, KEY + "\n", env)
    kept = run_setup(clone, "n\n", env)
    assert "Keeping the stored key" in kept.stdout and key_file().read_text() == f"GEMINI_API_KEY={KEY}\n"
    run_setup(clone, "y\nAIzaSecondKey-0123456789abcdefghijklmnop\n", env)
    assert "SecondKey" in key_file().read_text() and stat.S_IMODE(key_file().stat().st_mode) == 0o600


def test_setup_outside_a_repository_explains(tmp_path):
    proc = subprocess.run(["bash", str(SETUP)], cwd=tmp_path, capture_output=True, text=True, input="\n",
                          env={**os.environ, "WHACKIEST_PYTHON": sys.executable, "WHACKIEST_SKIP_INSTALL": "1"})
    assert proc.returncode != 0 and "inside the git repository" in proc.stderr


def test_setup_without_a_usable_python_explains(clone, monkeypatch):
    monkeypatch.setenv("WHACKIEST_PYTHON", "/nonexistent/python")
    proc = run_setup(clone)
    assert proc.returncode != 0 and "interpreter not found" in proc.stderr


# --------------------------------------------------------------------------- install / uninstall


def test_editor_set_and_restore_when_there_was_no_local_editor(repo):
    assert repo.git("config", "--local", "--get", "core.editor", check=False) == ""
    set_editor(repo.path)
    assert "whack" in repo.git("config", "--local", "core.editor")
    set_editor(repo.path)  # again: the stored fallback must not become the shim
    assert "whack" not in repo.git("config", "--local", "whackiest.fallbackEditor")
    restore_editor(repo.path)
    assert repo.git("config", "--local", "--get", "core.editor", check=False) == ""
    assert repo.git("config", "--local", "--get-regexp", "whackiest", check=False) == ""


def test_editor_restore_puts_back_a_previous_local_editor(repo):
    repo.git("config", "core.editor", "nano -w")
    set_editor(repo.path)
    assert repo.git("config", "--local", "whackiest.fallbackEditor").strip() == "nano -w"
    restore_editor(repo.path)
    assert repo.git("config", "--local", "core.editor").strip() == "nano -w"


def test_uninstall_after_setup_restores_the_original_editor_and_removes_hooks(clone):
    clone.git("config", "core.editor", "nano")
    run_setup(clone)
    env = {**os.environ}
    out = subprocess.run([sys.executable, "-m", "whackiest_commit.cli", "uninstall"], cwd=clone.path, capture_output=True, text=True, env=env)
    assert out.returncode == 0, out.stderr
    assert clone.git("config", "--local", "core.editor").strip() == "nano"
    for stage in ("pre-commit", "prepare-commit-msg", "commit-msg"):
        path = hooks_dir(clone) / stage
        assert not path.exists() or "hook-impl" not in path.read_text()
    assert "left .pre-commit-config.yaml" in out.stdout
    clone.git("config", "--local", "--unset", "core.editor")


def test_direct_mode_installs_plain_hooks(repo):
    report = install_repo(repo.path, mode="direct")
    assert report.mode == "direct" and report.ok
    assert all("wHACKiest Commit hook" in (hooks_dir(repo) / s).read_text() for s in ("pre-commit", "prepare-commit-msg", "commit-msg"))
    assert not (repo.path / ".pre-commit-config.yaml").exists()
    assert (repo.path / ".whackiest.yaml").exists()


def test_an_existing_pre_commit_config_gets_the_hooks_appended(repo):
    repo.write(".pre-commit-config.yaml", "repos:\n  - repo: https://example.invalid/tool\n    rev: v1\n    hooks:\n      - id: black\n")
    report = install_repo(repo.path, mode="framework")
    text = (repo.path / ".pre-commit-config.yaml").read_text()
    assert report.ok and "id: black" in text and "id: whackiest-classify" in text and text.count("repos:") == 1
    import yaml

    assert len(yaml.safe_load(text)["repos"]) == 2


def test_a_config_that_cannot_be_edited_safely_is_left_alone_with_instructions(repo):
    original = "repos:\n  - repo: https://example.invalid/tool\n    rev: v1\n    hooks:\n      - id: black\nexclude: '^vendor/'\n"
    repo.write(".pre-commit-config.yaml", original)
    report = install_repo(repo.path, mode="framework")
    assert not report.ok and "templates/pre-commit-config.yaml" in " ".join(report.notes)
    assert (repo.path / ".pre-commit-config.yaml").read_text() == original


def test_a_foreign_hook_is_never_overwritten(repo):
    (hooks_dir(repo) / "pre-commit").write_text("#!/bin/sh\necho mine\n")
    report = install_repo(repo.path, mode="direct")
    assert not report.ok and "not a wHACKiest hook" in " ".join(report.notes)
    assert (hooks_dir(repo) / "pre-commit").read_text().endswith("echo mine\n")


def test_templates_in_the_repo_match_the_ones_in_code():
    root = SETUP.parent / "templates"
    assert (root / "pre-commit-config.yaml").read_text() == PRE_COMMIT_CONFIG
    assert (root / "whackiest.yaml").read_text() == WHACKIEST_YAML


def test_the_whackiest_yaml_template_is_valid_and_means_defaults(repo):
    repo.write(".whackiest.yaml", WHACKIEST_YAML)
    assert load_config(repo.path) == Config()
    repo.write(".whackiest.yaml", "review: off\nllm_model: gemini-x\n")  # an unquoted `off` is a YAML boolean
    cfg = load_config(repo.path)
    assert cfg.llm_model == "gemini-x" and cfg.review == "off"


# --------------------------------------------------------------------------- doctor


@pytest.fixture
def good_setup(clone, fake_server, monkeypatch):
    origin = clone.path.parent / "origin"
    assert clone.git("remote", "get-url", "origin").strip() == str(origin)
    monkeypatch.setenv(BASE_URL_ENV, fake_server.url)
    proc = run_setup(clone, KEY + "\n", {BASE_URL_ENV: fake_server.url})
    assert proc.returncode == 0, proc.stderr
    return clone


def statuses(repo, **kw):
    return {c.name: c for c in run_doctor(repo.path, **kw)}


def test_doctor_is_green_on_a_good_setup(good_setup):
    checks = statuses(good_setup)
    assert [n for n, c in checks.items() if c.status == FAIL] == []
    assert checks["gemini key"].status == OK and checks["remote"].status == OK and checks["editor shim"].status == OK
    assert all(checks[f"hook {s}"].status == OK for s in ("pre-commit", "prepare-commit-msg", "commit-msg"))
    out = subprocess.run([sys.executable, "-m", "whackiest_commit.cli", "doctor"], cwd=good_setup.path, capture_output=True,
                         text=True, start_new_session=True)
    assert out.returncode == 0 and "All good." in out.stdout, out.stdout


def test_doctor_reports_a_missing_hook_with_the_fix(good_setup):
    (hooks_dir(good_setup) / "commit-msg").unlink()
    c = statuses(good_setup)["hook commit-msg"]
    assert c.status == FAIL and "setup.sh" in c.fix


def test_doctor_reports_a_foreign_hook(good_setup):
    (hooks_dir(good_setup) / "commit-msg").write_text("#!/bin/sh\nexit 0\n")
    assert statuses(good_setup)["hook commit-msg"].status == FAIL


def test_doctor_reports_a_framework_config_without_our_hooks(good_setup):
    (good_setup.path / ".pre-commit-config.yaml").write_text("repos: []\n")
    assert statuses(good_setup)["hook pre-commit"].status == FAIL


def test_doctor_reports_the_editor_shim_problems(good_setup):
    good_setup.git("config", "--local", "core.editor", "vim")
    c = statuses(good_setup)["editor shim"]
    assert c.status == FAIL and "core.editor is vim" in c.detail
    set_editor(good_setup.path)
    good_setup.git("config", "--local", "whackiest.fallbackEditor", "no-such-editor-xyz")
    assert statuses(good_setup)["editor shim"].status == FAIL
    good_setup.git("config", "--local", "--unset", "whackiest.fallbackEditor")
    assert "no fallback editor" in statuses(good_setup)["editor shim"].detail


def test_doctor_reports_a_missing_key_as_a_warning_only(good_setup):
    key_file().unlink()
    c = statuses(good_setup)["gemini key"]
    assert c.status == WARN and "rules only" in c.detail


def test_doctor_reports_loose_key_file_permissions(good_setup):
    key_file().chmod(0o644)
    c = statuses(good_setup)["key file"]
    assert c.status == FAIL and "chmod 600" in c.fix


def test_doctor_reports_a_rejected_key_and_an_unknown_model(good_setup, fake_server):
    fake_server.status = 403
    c = statuses(good_setup)["gemini key"]
    assert c.status == FAIL and "replace the key" in c.fix
    fake_server.status = 404
    c = statuses(good_setup)["gemini key"]
    assert c.status == FAIL and "llm_model" in c.fix


def test_doctor_offline_does_not_contact_google_or_the_remote(good_setup, fake_server):
    before = len(fake_server.calls)
    checks = statuses(good_setup, offline=True)
    assert len(fake_server.calls) == before and "not verified" in checks["gemini key"].detail and "not contacted" in checks["remote"].detail


def test_doctor_reports_an_unreachable_remote(good_setup):
    good_setup.git("remote", "set-url", "origin", str(good_setup.path.parent / "gone.git"))
    c = statuses(good_setup)["remote"]
    assert c.status == FAIL and "not reachable" in c.detail and c.fix
    good_setup.git("remote", "remove", "origin")
    assert statuses(good_setup)["remote"].status == WARN


def test_doctor_reports_a_broken_config(good_setup):
    good_setup.write(".whackiest.yaml", "share_dominat: 1\n")
    c = statuses(good_setup)["config"]
    assert c.status == FAIL and "did you mean" in c.detail


def test_doctor_reports_console_scripts_missing_from_path(good_setup, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    c = statuses(good_setup)["console scripts"]
    assert c.status == FAIL and "PATH" in c.fix


def test_doctor_outside_a_repository(tmp_path):
    checks = {c.name: c for c in run_doctor(tmp_path)}
    assert checks["repository"].status == FAIL and "hook pre-commit" not in checks


def test_doctor_warns_about_a_missing_or_stale_profile(good_setup):
    assert statuses(good_setup)["profile"].status == WARN
    subprocess.run([sys.executable, "-m", "whackiest_commit.cli", "profile", "--no-llm"], cwd=good_setup.path, capture_output=True)
    assert statuses(good_setup)["profile"].status == OK
    good_setup.write("README.md", "# Changed\n\nA new description that is long enough.\n")
    assert statuses(good_setup)["profile"].status == WARN


def test_doctor_without_a_terminal_only_warns(good_setup):
    assert statuses(good_setup)["terminal"].status in (OK, WARN)


def test_every_misconfiguration_is_caught_one_at_a_time(good_setup):
    """Break one thing at a time: exactly the matching check fails, the others stay as they were."""
    broken = {
        "hook pre-commit": lambda r: (hooks_dir(r) / "pre-commit").unlink(),
        "editor shim": lambda r: r.git("config", "--local", "core.editor", "vim"),
        "key file": lambda r: key_file().chmod(0o666),
        "config": lambda r: r.write(".whackiest.yaml", "nope: 1\n"),
    }
    for name, breaker in broken.items():
        breaker(good_setup)
        failing = {n for n, c in statuses(good_setup, offline=True).items() if c.status == FAIL}
        assert name in failing, (name, failing)
        run_setup(good_setup, "n\n")  # setup repairs it
        good_setup.git("rm", "-q", "--cached", "-f", ".whackiest.yaml", check=False)
        (good_setup.path / ".whackiest.yaml").unlink(missing_ok=True)
        key_file().chmod(0o600)
        run_setup(good_setup, "n\n")
        assert [n for n, c in statuses(good_setup, offline=True).items() if c.status == FAIL] == [], name


def test_framework_hooks_work_without_the_scripts_on_path(clone, monkeypatch):
    """A teammate whose PATH lacks ~/.local/bin: the hooks fall back to setup.sh's install location."""
    run_setup(clone)
    default_bin = Path.home() / ".local" / "share" / "whackiest" / "venv" / "bin"
    default_bin.mkdir(parents=True)
    for name in ("whackiest-pre-commit", "whackiest-prepare-commit-msg", "whackiest-commit-msg"):
        (default_bin / name).symlink_to(BIN / name)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")  # no venv, no ~/.local/bin
    monkeypatch.setenv("GIT_EDITOR", "true")
    assert commit_a_test(clone) == "checkpoint: add tests for x"
    checks = statuses(clone, offline=True)
    assert checks["console scripts"].status == OK and str(default_bin) in checks["console scripts"].detail


def test_framework_hooks_without_any_install_fail_loudly(clone, monkeypatch):
    run_setup(clone)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    clone.write("a.py", "x = 1\n")
    clone.stage("a.py")
    proc = clone.run("commit", "-m", "whack: add a")
    assert proc.returncode != 0  # never silently skipped
    c = statuses(clone, offline=True)["console scripts"]
    assert c.status == FAIL and "setup.sh" in c.fix


def test_entries_from_the_first_template_are_upgraded_in_place(repo):
    old = PRE_COMMIT_CONFIG
    for script in ("whackiest-pre-commit", "whackiest-prepare-commit-msg", "whackiest-commit-msg"):
        old = old.replace(next(line for line in PRE_COMMIT_CONFIG.splitlines() if script in line and "entry:" in line),
                          f"        entry: {script}")
    old += "  - repo: https://example.invalid/other\n    rev: v1\n    hooks:\n      - id: black\n"
    repo.write(".pre-commit-config.yaml", old)
    report = install_repo(repo.path, mode="framework")
    text = (repo.path / ".pre-commit-config.yaml").read_text()
    assert report.ok and "work without ~/.local/bin" in " ".join(report.notes)
    assert "entry: whackiest-pre-commit\n" not in text and "command -v whackiest-pre-commit" in text and "id: black" in text
    assert install_repo(repo.path, mode="framework").notes == []  # nothing left to upgrade
