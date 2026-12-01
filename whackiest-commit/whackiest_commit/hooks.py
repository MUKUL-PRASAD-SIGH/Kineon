"""Entry points for the three git hooks, plus the shared skip rules.

    pre-commit          collect, classify, decide; cache to .git/whackiest/analysis.json
    prepare-commit-msg  write the suggested message and a comment block into the message file
    commit-msg          validate `<prefix>: <description>`

A hook never crashes a commit because of its own bug: unexpected errors are reported on
stderr and the hook exits 0, except for commit-msg, which only fails on an invalid message.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Sequence, Union

from .gitutil import GitError, git_dir

SKIP_ENV = "WHACKIEST_SKIP"


@dataclass(frozen=True)
class SkipDecision:
    skip: bool
    reason: str = ""


def read_message_first_line(message_file: Union[str, Path]) -> str:
    """First non-empty, non-comment line of a commit message file."""
    try:
        text = Path(message_file).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    for line in text.splitlines():
        if line.strip() and not line.startswith("#"):
            return line.strip()
    return ""


def check_skip(
    *,
    source: Optional[str] = None,
    message: Optional[str] = None,
    git_dir: Optional[Union[str, Path]] = None,
    env: Optional[Mapping[str, str]] = None,
    parent_cmdline: Optional[str] = None,
) -> SkipDecision:
    """Should the wHACKiest hooks stay out of this commit?

    source          prepare-commit-msg's second argument: message, template, merge,
                    squash or commit (commit = amend / -c / -C)
    message         the first line of the commit message, when known
    git_dir         the repository's git directory, to detect in-progress operations
    parent_cmdline  command line of the process that ran the hook (catches `--amend`
                    at the pre-commit stage, which has no `source`)
    """
    env = os.environ if env is None else env
    if env.get(SKIP_ENV) == "1":
        return SkipDecision(True, f"{SKIP_ENV}=1")

    source = source or env.get("PRE_COMMIT_COMMIT_MSG_SOURCE") or None
    if source == "merge":
        return SkipDecision(True, "merge commit")
    if source == "squash":
        return SkipDecision(True, "squash")
    if source == "commit":
        return SkipDecision(True, "amend or reused commit message")

    if parent_cmdline and "--amend" in parent_cmdline.split():
        return SkipDecision(True, "amend")

    if git_dir is not None:
        gd = Path(git_dir)
        for marker, reason in (
            ("MERGE_HEAD", "merge in progress"),
            ("SQUASH_MSG", "squash"),
            ("CHERRY_PICK_HEAD", "cherry-pick"),
            ("REVERT_HEAD", "revert"),
            ("rebase-merge", "rebase"),
            ("rebase-apply", "rebase"),
        ):
            if (gd / marker).exists():
                return SkipDecision(True, reason)

    if message:
        if message.startswith("fixup!"):
            return SkipDecision(True, "fixup! commit")
        if message.startswith("Revert"):
            return SkipDecision(True, "revert commit")
    return SkipDecision(False)


def _parent_cmdline() -> Optional[str]:
    """Command line of the `git commit ...` process that ran this hook, best effort.

    Walks up the process tree (the hook may be run through the `pre-commit` framework, which
    sits between git and us) and returns the first ancestor that is `git` running `commit`.
    """
    pid = os.getppid()
    for _ in range(6):
        try:
            out = subprocess.run(["ps", "-o", "ppid=,args=", "-p", str(pid)], capture_output=True, text=True, timeout=2)
        except (OSError, subprocess.SubprocessError):
            return None
        line = out.stdout.strip()
        if not line:
            return None
        ppid, _, args = line.partition(" ")
        tokens = args.split()
        if tokens and os.path.basename(tokens[0]) == "git" and "commit" in tokens:
            return args.strip()
        try:
            pid = int(ppid)
        except ValueError:
            return None
        if pid <= 1:
            return None
    return None


def _current_git_dir() -> Optional[Path]:
    try:
        return git_dir()
    except (GitError, OSError):
        return None


def _warn(text: str) -> None:
    print(f"wHACKiest: {text}", file=sys.stderr)


# --------------------------------------------------------------------------- pre-commit


def pre_commit_main(argv: Optional[Sequence[str]] = None) -> int:
    from .analysis import analyze_staged, save_analysis
    from .config import ConfigError, load_config

    if check_skip(git_dir=_current_git_dir(), parent_cmdline=_parent_cmdline()).skip:
        return 0
    try:
        cfg = load_config()
    except ConfigError as exc:
        _warn(str(exc))
        return 1
    try:
        analysis = analyze_staged(None, cfg)
        if analysis is None:
            return 0
        save_analysis(analysis)
    except Exception as exc:  # never block a commit because the classifier failed
        _warn(f"could not analyse the staged changes ({exc}); committing without a suggestion")
        return 0
    summary = "; ".join(" ".join(line.split()) for line in analysis.breakdown[:3])
    if analysis.llm == "blocked-secrets":
        summary += " (secrets found: nothing sent to Gemini)"
    if analysis.verdict == "UNKNOWN":
        summary = f"could not classify confidently (best guess: {analysis.guess})"
    print(f"wHACKiest: {analysis.verdict}: {summary}")
    if analysis.verdict == "MIXED":
        print("wHACKiest: this commit mixes several kinds of change; run `whack split` to separate them.")
    return 0


# --------------------------------------------------------------------------- prepare-commit-msg


def build_message_file(original: str, analysis, source_label: str = "rules", message: Optional[str] = None) -> str:
    """Suggested message, our comment block, then whatever git put in the file."""
    from .analysis import comment_block

    body = message if message is not None else analysis.message
    return f"{body}\n\n{comment_block(analysis, source_label)}\n{original}"


def prepare_commit_msg_main(argv: Optional[Sequence[str]] = None) -> int:
    from .analysis import analyze_staged, load_analysis, save_analysis
    from .config import load_config

    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        return 0
    msg_file = Path(args[0])
    source = args[1] if len(args) > 1 else (os.environ.get("PRE_COMMIT_COMMIT_MSG_SOURCE") or None)
    message = read_message_first_line(msg_file)
    if check_skip(source=source, message=message, git_dir=_current_git_dir()).skip:
        return 0
    if source == "message":  # the developer gave -m or -F: keep their words, commit-msg will validate
        return 0
    try:
        cfg = load_config()
        analysis = load_analysis() or analyze_staged(None, cfg)
        if analysis is None:
            return 0
        save_analysis(analysis)
        original = msg_file.read_text(encoding="utf-8", errors="replace")
        msg_file.write_text(build_message_file(original, analysis, analysis.primary.source if analysis.primary else "rules"),
                            encoding="utf-8")
    except Exception as exc:
        _warn(f"could not suggest a message ({exc})")
        return 0
    if (os.environ.get("WHACKIEST_REVIEW") or cfg.review) == "terminal":
        return _review_in_terminal(msg_file, original, analysis, cfg)
    return 0


def _review_in_terminal(msg_file: Path, original: str, analysis, cfg) -> int:
    """Menu for mixed changes, then the message review screen. 0 = go on, 1 = abort the commit."""
    from . import tui

    try:
        term = tui.open_terminal()
    except tui.NoTty:
        print(tui.NO_TTY_MESSAGE, file=sys.stderr)
        return 1
    try:
        if analysis.llm == "blocked-secrets":
            choice = tui.ask_secret_approval(term, analysis)
            if choice == "abort":
                term.write("Commit aborted. Nothing was changed.\n")
                return 1
            if choice == "send":
                from .analysis import analyze_staged, save_analysis

                analysis = analyze_staged(None, cfg, llm_approved=True) or analysis
                save_analysis(analysis)
                original_text = original
                msg_file.write_text(build_message_file(original_text, analysis, analysis.primary.source), encoding="utf-8")
        if analysis.verdict == "MIXED":
            action = tui.choose_mixed_action(term, analysis)
            if action == "abort":
                term.write("Commit aborted. Nothing was changed.\n")
                return 1
            if action == "split":
                return _split_from_hook(term, analysis, cfg)
        primary = analysis.primary
        result = tui.review_message(term, analysis, analysis.message, cfg, regenerate=_regenerator(analysis, cfg),
                                    source=primary.source if primary else "rules")
        if not result.accepted:
            term.write("Commit aborted. Nothing was changed.\n")
            return 1
        msg_file.write_text(build_message_file(original, analysis, primary.source if primary else "rules",
                                               message=result.message), encoding="utf-8")
        tui.write_approval(result.message)
        return 0
    except KeyboardInterrupt:
        term.write("\nCommit aborted. Nothing was changed.\n")
        return 1
    finally:
        term.close()


def _regenerator(analysis, cfg):
    """`[r]egenerate` callback: another Gemini wording for the main group, or None without Gemini."""
    if analysis.llm != "on" or analysis.primary is None:
        return None
    from .collector import collect
    from .llm import make_session

    session = make_session(cfg, bool(analysis.secrets), True, branch=analysis.branch)
    if session is None:
        return None
    group = analysis.primary

    def regenerate(current: str):
        members = [c for c in collect() if c.path in set(group.files)]
        message, source = session.message(group.category, members, avoid=current)
        return message if source == "Gemini" and message != current else None

    return regenerate


def _split_from_hook(term, analysis, cfg) -> int:
    """Split from inside prepare-commit-msg, then cancel the original commit (return 1)."""
    from .split import SplitError, split

    index = os.environ.get("GIT_INDEX_FILE")
    if index and Path(index).resolve() != (git_dir() / "index").resolve():
        term.write("This commit uses a temporary index (git commit -a or with paths), so it cannot be split here.\n"
                   "Stage what you want with `git add`, then run `whack split`.\n")
        return 1
    try:
        result = split(analysis, cfg)
    except SplitError as exc:
        term.write(f"Split failed: {exc}\n")
        return 1
    term.write(result.summary() + "\n")
    print(result.summary(), file=sys.stderr)
    return 1


# --------------------------------------------------------------------------- commit-msg


def commit_msg_main(argv: Optional[Sequence[str]] = None) -> int:
    from .config import ConfigError, load_config
    from .messages import format_failure, validate_message

    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        return 0
    try:
        text = Path(args[0]).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    first = read_message_first_line(args[0])
    if check_skip(message=first, git_dir=_current_git_dir(), parent_cmdline=_parent_cmdline()).skip:
        return 0
    try:
        cfg = load_config()
    except ConfigError as exc:
        _warn(str(exc))
        return 1
    result = validate_message(text, cfg)
    if result.errors == ["the message is empty"]:
        return 0  # git aborts an empty message by itself
    if not result.ok:
        print(format_failure(result, cfg), file=sys.stderr)
        return 1
    return 0


STAGES = {
    "pre-commit": pre_commit_main,
    "prepare-commit-msg": prepare_commit_msg_main,
    "commit-msg": commit_msg_main,
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    """`python -m whackiest_commit.hooks <stage> [hook args...]`, used by the git hook scripts."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] not in STAGES:
        print(f"usage: python -m whackiest_commit.hooks {{{','.join(STAGES)}}} [args]", file=sys.stderr)
        return 2
    return STAGES[args[0]](args[1:])


if __name__ == "__main__":
    sys.exit(main())
