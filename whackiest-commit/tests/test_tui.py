"""Unit tests for the interaction layer (scripted input) and the editor shim."""

import stat
import sys

import pytest
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from whackiest_commit.collector import StagedChange
from whackiest_commit.config import Config
from whackiest_commit.decision import analyze
from whackiest_commit.analysis import build_analysis
from whackiest_commit.tui import (
    NO_TTY_MESSAGE, ScriptedTerminal, ask, choose_mixed_action, choose_prefix, consume_approval,
    editor_main, fallback_editor, prompt_edit, render_breakdown, review_message, write_approval,
)


def make_analysis(specs):
    """specs: [(path, lines)] -> an Analysis built from the real pipeline."""
    changes = [StagedChange(path=p, status="A", lines_added=n, added_text="x = 1\n" * n) for p, n in specs]
    return build_analysis(changes, analyze(changes), Config())


DOMINANT = make_analysis([("tests/test_a.py", 4)])
MIXED = make_analysis([("src/export.py", 300), ("tests/test_export.py", 100), ("README.md", 40)])


# --------------------------------------------------------------------------- menus


@pytest.mark.parametrize("key, action", [("s", "split"), ("o", "one"), ("a", "abort"), ("S", "split"), ("q", "abort"), ("esc", "abort")])
def test_mixed_menu_returns_the_right_action(key, action):
    assert choose_mixed_action(ScriptedTerminal([key]), MIXED) == action


def test_unknown_keys_are_ignored():
    term = ScriptedTerminal(["x", "1", "enter", "z", "o"])
    assert choose_mixed_action(term, MIXED) == "one"
    assert term.keys == []  # every scripted key was consumed, the unknown ones silently


def test_ctrl_c_and_ctrl_d_abort():
    assert choose_mixed_action(ScriptedTerminal(["ctrl-c"]), MIXED) == "abort"
    assert ask(ScriptedTerminal(["ctrl-d"]), "?", {"a": "yes"}) == "abort"


def test_mixed_menu_shows_the_breakdown():
    term = ScriptedTerminal(["a"])
    choose_mixed_action(term, MIXED)
    assert "mixes 3 kinds" in term.text and "[s]plit" in term.text and "[o]ne commit" in term.text and "[a]bort" in term.text
    assert "whack" in term.text and "%" in term.text


# --------------------------------------------------------------------------- review screen


def test_enter_accepts_a_valid_message():
    term = ScriptedTerminal(["enter"])
    r = review_message(term, DOMINANT, "checkpoint: add tests for a")
    assert (r.accepted, r.message) == (True, "checkpoint: add tests for a")
    assert "[Enter] accept" in term.text and "[e]dit" in term.text and "[r]egenerate" in term.text and "[p]refix" in term.text
    assert "[q]uit" in term.text and "(rules)" in term.text


def test_editing_the_prefilled_line_then_enter_returns_the_edited_text():
    term = ScriptedTerminal(["e", "enter"], edits=["whack: add my own wording"])
    r = review_message(term, DOMINANT, "checkpoint: add tests for a")
    assert term.edit_prefills == ["checkpoint: add tests for a"]  # the line comes pre-filled
    assert (r.accepted, r.message) == (True, "whack: add my own wording")


def test_an_invalid_edit_is_not_accepted_until_fixed():
    term = ScriptedTerminal(["e", "e", "enter"], edits=["update stuff", "unbreak: resolve the bug"])
    r = review_message(term, DOMINANT, "checkpoint: add tests for a")
    assert r.accepted and r.message == "unbreak: resolve the bug"
    assert "rejected" in term.text and "Valid prefixes" in term.text
    assert "Enter] accept" in term.text.split("rejected")[0]  # accept was offered before, hidden while invalid


def test_enter_does_nothing_while_the_message_is_invalid():
    term = ScriptedTerminal(["e", "enter", "q"], edits=["nonsense"])
    r = review_message(term, DOMINANT, "checkpoint: add tests for a")
    assert not r.accepted


def test_quit_and_ctrl_c_abort():
    assert not review_message(ScriptedTerminal(["q"]), DOMINANT, "checkpoint: add tests for a").accepted
    assert not review_message(ScriptedTerminal(["ctrl-c"]), DOMINANT, "checkpoint: add tests for a").accepted
    assert not review_message(ScriptedTerminal(["e"], edits=[None]), DOMINANT, "checkpoint: add tests for a").accepted  # Ctrl+C while editing


def test_prefix_picker_swaps_the_prefix_and_keeps_the_description():
    term = ScriptedTerminal(["p", "1", "enter"])  # 1 = whack
    r = review_message(term, DOMINANT, "checkpoint: add tests for a")
    assert r.accepted and r.message == "whack: add tests for a"
    for name in Config().prefixes:
        assert name in term.text  # all nine are listed


def test_prefix_picker_can_be_cancelled_and_revalidates():
    term = ScriptedTerminal(["p", "esc", "enter"])
    assert review_message(term, DOMINANT, "checkpoint: add tests for a").message == "checkpoint: add tests for a"
    assert choose_prefix(ScriptedTerminal(["9"]), Config()) == "checkpoint"
    assert choose_prefix(ScriptedTerminal(["0", "x", "3"]), Config()) == "polish"  # junk ignored


def test_prefix_picker_on_an_invalid_message_fixes_it():
    term = ScriptedTerminal(["e", "p", "2", "enter"], edits=["do something"])
    r = review_message(term, DOMINANT, "checkpoint: add tests for a")
    assert r.accepted and r.message == "unbreak: do something"


def test_regenerate_uses_the_callback_or_explains():
    term = ScriptedTerminal(["r", "enter"])
    r = review_message(term, DOMINANT, "checkpoint: add tests for a", regenerate=lambda current: "checkpoint: cover the a module")
    assert r.message == "checkpoint: cover the a module" and "New suggestion" in term.text
    term = ScriptedTerminal(["r", "enter"])
    r = review_message(term, DOMINANT, "checkpoint: add tests for a")
    assert r.message == "checkpoint: add tests for a" and "Nothing new" in term.text


def test_source_label_is_shown():
    term = ScriptedTerminal(["enter"])
    review_message(term, DOMINANT, "checkpoint: add tests for a", source="Gemini")
    assert "(Gemini)" in term.text


def test_breakdown_lists_shares_and_reasons():
    text = render_breakdown(MIXED)
    assert "whack" in text and "checkpoint" in text and "scribble" in text and "%" in text
    assert "src/export.py" in text and "tests/test_export.py: test file" in text


def test_breakdown_flags_secrets():
    a = make_analysis([("a.py", 3)])
    a.secrets = {"a.py": ["AWS access key"]}
    assert "possible secrets in: a.py" in render_breakdown(a)


# --------------------------------------------------------------------------- prompt_toolkit editor


def edit(prefill, keys):
    with create_pipe_input() as inp:
        inp.send_text(keys)
        return prompt_edit(prefill, "> ", input=inp, output=DummyOutput())


def test_enter_returns_the_prefill_unchanged():
    assert edit("whack: add x", "\r") == "whack: add x"


def test_backspace_and_typing():
    assert edit("whack: add x", "\x7fy\r") == "whack: add y"


def test_arrow_keys_move_the_cursor():
    # Left, Left, Backspace deletes the char before the cursor, then type and Enter
    assert edit("whack: add xy", "\x1b[D\x1b[D\x7fQ\r") == "whack: addQxy"
    assert edit("abc", "\x1b[D\x1b[DX\r") == "aXbc"
    assert edit("abc", "\x01Z\r") == "Zabc"  # Ctrl+A goes home


def test_unicode_and_paste():
    assert edit("whack: add ", "café ☕\r") == "whack: add café ☕"
    assert edit("whack: add ", "\x1b[200~pasted text, with: punctuation\x1b[201~\r") == "whack: add pasted text, with: punctuation"
    assert edit("", "\x1b[200~日本語\x1b[201~\r") == "日本語"


def test_ctrl_c_returns_none():
    assert edit("whack: add x", "\x03") is None


def test_ctrl_d_on_an_empty_line_returns_none():
    assert edit("", "\x04") is None


# --------------------------------------------------------------------------- no terminal


def test_no_controlling_terminal_raises_notty(tmp_path):
    import subprocess

    # a fresh session has no controlling terminal, exactly like an IDE commit button
    code = "from whackiest_commit.tui import TtyTerminal, NoTty\ntry:\n    TtyTerminal()\nexcept NoTty:\n    print('notty')\n"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, start_new_session=True)
    assert out.stdout.strip() == "notty", out.stderr
    assert "terminal" in NO_TTY_MESSAGE and "WHACKIEST_SKIP=1" in NO_TTY_MESSAGE


# --------------------------------------------------------------------------- approval and the editor shim


def test_approval_matches_only_the_approved_first_line(repo, tmp_path):
    msg = tmp_path / "msg"
    write_approval("whack: add x\n\nbody", repo.path)
    msg.write_text("whack: add x\n\n# comments\n")
    assert consume_approval(msg, repo.path) is True
    assert consume_approval(msg, repo.path) is False  # single use
    write_approval("whack: add x", repo.path)
    msg.write_text("whack: add something else\n")
    assert consume_approval(msg, repo.path) is False
    assert consume_approval(tmp_path / "missing", repo.path) is False


def make_editor(tmp_path, name="editor.sh", body='echo edited >> "$1"'):
    path = tmp_path / name
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_editor_shim_skips_when_the_message_was_approved(repo, tmp_path, monkeypatch):
    monkeypatch.chdir(repo.path)
    marker = tmp_path / "opened"
    repo.git("config", "whackiest.fallbackEditor", str(make_editor(tmp_path, body=f'touch "{marker}"')))
    msg = tmp_path / "msg"
    msg.write_text("whack: add x\n")
    write_approval("whack: add x")
    assert editor_main([str(msg)]) == 0
    assert not marker.exists()


def test_editor_shim_falls_back_to_the_stored_editor(repo, tmp_path, monkeypatch):
    monkeypatch.chdir(repo.path)
    repo.git("config", "whackiest.fallbackEditor", str(make_editor(tmp_path)))
    msg = tmp_path / "msg"
    msg.write_text("whack: add x\n")
    assert editor_main([str(msg)]) == 0  # not approved: the fallback runs
    assert msg.read_text().endswith("edited\n")
    write_approval("whack: add x")
    msg.write_text("whack: something different\n")  # approved text was changed afterwards
    assert editor_main([str(msg)]) == 0
    assert msg.read_text().endswith("edited\n")


def test_fallback_editor_never_points_back_at_the_shim(repo, monkeypatch):
    monkeypatch.chdir(repo.path)
    repo.git("config", "whackiest.fallbackEditor", "whack-editor")
    monkeypatch.setenv("EDITOR", "nano")
    monkeypatch.delenv("VISUAL", raising=False)
    assert fallback_editor() == "nano"
    repo.git("config", "whackiest.fallbackEditor", "vim -u NONE")
    assert fallback_editor() == "vim -u NONE"


def test_editor_shim_usage(capsys):
    assert editor_main([]) == 2
