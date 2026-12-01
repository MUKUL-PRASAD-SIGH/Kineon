"""Thin, dependency-free wrappers around the git CLI."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional, Sequence, Union

PathLike = Union[str, Path]


class GitError(RuntimeError):
    """A git command failed."""


def run_git(args: Sequence[str], cwd: Optional[PathLike] = None, check: bool = True, env=None) -> bytes:
    """Run `git <args>` and return raw stdout bytes."""
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, env=env)
    if check and proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()
        raise GitError(f"git {' '.join(args[:3])} failed: {err}")
    return proc.stdout


def git_dir(cwd: Optional[PathLike] = None) -> Path:
    """Absolute path of the repository's git directory."""
    return Path(run_git(["rev-parse", "--absolute-git-dir"], cwd).decode().strip())


def repo_root(cwd: Optional[PathLike] = None) -> Path:
    """Absolute path of the working tree root."""
    return Path(run_git(["rev-parse", "--show-toplevel"], cwd).decode().strip())
