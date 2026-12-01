"""Entry points for the three git hooks, plus the shared skip rules.

Phase 1 delivers the skip rules. The hooks themselves only evaluate them and
exit 0; classification, messages and validation are wired in Phase 5.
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
    """Best-effort command line of the parent (git) process."""
    try:
        out = subprocess.run(
            ["ps", "-o", "args=", "-p", str(os.getppid())], capture_output=True, text=True, timeout=2
        )
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _current_git_dir() -> Optional[Path]:
    try:
        return git_dir()
    except (GitError, OSError):
        return None


def pre_commit_main(argv: Optional[Sequence[str]] = None) -> int:
    decision = check_skip(git_dir=_current_git_dir(), parent_cmdline=_parent_cmdline())
    if decision.skip:
        return 0
    return 0  # Phase 5: collect, classify, decide, cache


def prepare_commit_msg_main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    msg_file = args[0] if args else None
    source = args[1] if len(args) > 1 else None
    message = read_message_first_line(msg_file) if msg_file else ""
    decision = check_skip(source=source, message=message, git_dir=_current_git_dir())
    if decision.skip:
        return 0
    return 0  # Phase 5: write the suggested message and breakdown


def commit_msg_main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    message = read_message_first_line(args[0]) if args else ""
    decision = check_skip(message=message, git_dir=_current_git_dir())
    if decision.skip:
        return 0
    return 0  # Phase 5: validate `<prefix>: <description>`
