import subprocess
import sys
import time

import pytest

from whackiest_commit.cli import main
from whackiest_commit.config import DEFAULT_PREFIXES, Config, ConfigError, load_config


def test_fixture_stages_a_file(repo):
    repo.write("a.txt", "hello\n")
    repo.stage("a.txt")
    assert repo.staged_names() == ["a.txt"]


def test_repo_is_created_and_staged_quickly(make_repo):
    start = time.perf_counter()
    r = make_repo()
    r.write("x.py", "print(1)\n")
    r.stage("x.py")
    assert r.staged_names() == ["x.py"]
    assert time.perf_counter() - start < 1.0


def test_fixture_commit_and_history(repo):
    repo.write("a.txt", "1\n")
    repo.stage("a.txt")
    repo.commit("first")
    assert repo.git("log", "--format=%s").strip() == "first"


@pytest.mark.parametrize("fixture", ["web_app_repo", "ml_repo", "docs_repo"])
def test_fixture_repos_have_a_clean_initial_commit(fixture, request):
    r = request.getfixturevalue(fixture)
    assert r.git("status", "--porcelain") == ""
    assert r.git("log", "--format=%s").strip() == "initial"


def test_no_real_network(monkeypatch):
    import socket

    with pytest.raises(RuntimeError, match="blocked"):
        socket.create_connection(("example.com", 80), timeout=1)


# --- config -------------------------------------------------------------------


def test_config_defaults(repo):
    cfg = load_config(repo.path)
    assert cfg == Config()
    assert set(cfg.prefixes) == set(DEFAULT_PREFIXES) and len(cfg.prefixes) == 9
    assert cfg.share_dominant == 0.70 and cfg.share_mixed == 0.15
    assert cfg.diff_max_chars == 12000 and cfg.frontend_new_files_as == "whack"


def test_config_overrides_one_value(repo):
    repo.write(".whackiest.yaml", "share_dominant: 0.8\n")
    cfg = load_config(repo.path)
    assert cfg.share_dominant == 0.8
    assert cfg.share_mixed == 0.15  # untouched


def test_config_found_from_repo_root_when_no_path_given(repo, monkeypatch):
    repo.write(".whackiest.yaml", "noise_max_lines: 9\n")
    sub = repo.path / "deep"
    sub.mkdir()
    monkeypatch.chdir(sub)
    assert load_config().noise_max_lines == 9


def test_config_can_reword_but_not_rename_prefixes(repo):
    repo.write(".whackiest.yaml", "prefixes:\n  checkpoint: unit and integration tests\n")
    assert load_config(repo.path).prefixes["checkpoint"] == "unit and integration tests"
    repo.write(".whackiest.yaml", "prefixes:\n  feat: nope\n")
    with pytest.raises(ConfigError, match="fixed"):
        load_config(repo.path)


@pytest.mark.parametrize(
    "yaml_text, message",
    [
        ("share_dominat: 0.8\n", "did you mean 'share_dominant'"),
        ("share_dominant: high\n", "must be float"),
        ("share_dominant: 1.5\n", "between"),
        ("noise_max_lines: true\n", "must be int"),
        ("after_split: sideways\n", "one of"),
        ("- a\n- b\n", "mapping"),
        ("a: [unclosed\n", "not valid YAML"),
    ],
)
def test_config_rejects_bad_files(repo, yaml_text, message):
    repo.write(".whackiest.yaml", yaml_text)
    with pytest.raises(ConfigError, match=message):
        load_config(repo.path)


def test_empty_config_file_means_defaults(repo):
    repo.write(".whackiest.yaml", "")
    assert load_config(repo.path) == Config()


# --- cli ----------------------------------------------------------------------


def test_cli_help_runs():
    out = subprocess.run([sys.executable, "-m", "whackiest_commit.cli", "--help"], capture_output=True, text=True)
    assert out.returncode == 0
    for cmd in ("split", "undo-split", "doctor", "replay"):
        assert cmd in out.stdout


def test_cli_errors_are_reported_not_raised(capsys):
    assert main(["replay", "somewhere-that-does-not-exist"]) == 1
    assert "whack replay:" in capsys.readouterr().err
