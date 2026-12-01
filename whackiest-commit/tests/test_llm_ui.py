"""Gemini in the terminal flow: the H7 approval prompt, the source label and [r]egenerate."""

import json
import os
import sys

import pexpect
import pytest

from test_llm import AWS, ok  # noqa: F401  (fake_server fixture is imported below)
from whackiest_commit.analysis import analyze_staged
from whackiest_commit.config import Config
from whackiest_commit.hooks import _regenerator
from whackiest_commit.install import install_direct_hooks
from whackiest_commit.llm import BASE_URL_ENV
from whackiest_commit.tui import ScriptedTerminal, ask_secret_approval, review_message


def test_secret_approval_prompt_choices():
    class A:
        secrets = {"src/config.py": ["AWS access key"]}

    assert ask_secret_approval(ScriptedTerminal(["enter"]), A) == "rules"
    assert ask_secret_approval(ScriptedTerminal(["x", "c"]), A) == "send"
    assert ask_secret_approval(ScriptedTerminal(["q"]), A) == "abort"
    assert ask_secret_approval(ScriptedTerminal(["ctrl-c"]), A) == "abort"
    term = ScriptedTerminal(["enter"])
    ask_secret_approval(term, A)
    assert "src/config.py" in term.text and "Nothing was sent to Gemini" in term.text


def test_regenerate_asks_gemini_for_another_wording(repo, fake_server, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv(BASE_URL_ENV, fake_server.url)
    repo.write("README.md", "# x\n")
    repo.stage("README.md")
    fake_server.payload = ok({"message": "scribble: describe the project goals"})[1]
    analysis = analyze_staged(repo.path, Config())
    assert analysis.llm == "on" and analysis.message == "scribble: describe the project goals"
    monkeypatch.chdir(repo.path)
    regenerate = _regenerator(analysis, Config())
    fake_server.payload = ok({"message": "scribble: explain what the project does"})[1]
    assert regenerate(analysis.message) == "scribble: explain what the project does"
    assert "Do not repeat this wording: scribble: describe the project goals" in json.dumps(fake_server.calls[-1]["body"])
    fake_server.payload = ok({"message": "scribble: describe the project goals"})[1]
    assert regenerate(analysis.message) is None  # the same wording again is not "new"
    term = ScriptedTerminal(["r", "enter"])
    fake_server.payload = ok({"message": "scribble: explain what the project does"})[1]
    result = review_message(term, analysis, analysis.message, Config(), regenerate=regenerate, source="Gemini")
    assert result.message == "scribble: explain what the project does" and "(Gemini)" in term.text


def test_without_a_key_there_is_no_regenerator(repo):
    repo.write("README.md", "# x\n")
    repo.stage("README.md")
    assert _regenerator(analyze_staged(repo.path, Config()), Config()) is None


@pytest.fixture
def term_repo(make_repo, monkeypatch, tmp_path, fake_server):
    r = make_repo()
    r.write("README.md", "# Project\n")
    r.stage("README.md")
    r.commit("scribble: seed the project")
    install_direct_hooks(r.path)
    r.git("config", "core.editor", f"{sys.executable} -m whackiest_commit.tui")
    monkeypatch.setenv("WHACKIEST_REVIEW", "terminal")
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv(BASE_URL_ENV, fake_server.url)
    r.write("src/config.py", f'KEY = "{AWS}"\nREGION = "eu"\n')
    r.stage("src/config.py")
    return r


def spawn(repo):
    return pexpect.spawn("git", ["commit"], cwd=str(repo.path), env=dict(os.environ), encoding="utf-8", timeout=30,
                         dimensions=(40, 120))


def test_secrets_ask_first_and_rules_only_sends_nothing(term_repo, fake_server):
    child = spawn(term_repo)
    child.expect("Possible secrets were found in: src/config.py")
    child.expect(r"\[c\] send the redacted diff")
    child.send("\r")  # continue with rules only
    child.expect(r"\(rules\)")
    child.expect(r"\[Enter\] accept")
    child.send("\r")
    child.expect(pexpect.EOF)
    child.close()
    assert child.exitstatus == 0 and fake_server.calls == []
    assert term_repo.git("log", "-1", "--format=%s").strip().startswith("whack: add config")


def test_approving_sends_only_the_redacted_diff(term_repo, fake_server):
    fake_server.payload = ok({"message": "whack: add the region setting"})[1]
    child = spawn(term_repo)
    child.expect(r"\[c\] send the redacted diff")
    child.send("c")
    child.expect(r"\(Gemini\)")
    child.expect(r"\[Enter\] accept")
    child.send("\r")
    child.expect(pexpect.EOF)
    child.close()
    assert child.exitstatus == 0
    assert term_repo.git("log", "-1", "--format=%s").strip() == "whack: add the region setting"
    sent = json.dumps(fake_server.calls)
    assert fake_server.calls and AWS not in sent and "[REDACTED]" in sent


def test_quitting_at_the_secret_prompt_aborts(term_repo, fake_server):
    before = term_repo.git("rev-parse", "HEAD")
    child = spawn(term_repo)
    child.expect(r"\[c\] send the redacted diff")
    child.send("q")
    child.expect(pexpect.EOF)
    child.close()
    assert child.exitstatus != 0 and term_repo.git("rev-parse", "HEAD") == before and fake_server.calls == []
