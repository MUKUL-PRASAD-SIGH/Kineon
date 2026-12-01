"""Repository facts the scorer needs that are not in the staged diff."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Dict, Optional, Tuple, Union

from .gitutil import run_git


def current_branch(cwd: Optional[Union[str, Path]] = None) -> Optional[str]:
    """The checked-out branch name, or None when HEAD is detached or unborn."""
    out = run_git(["symbolic-ref", "--short", "-q", "HEAD"], cwd, check=False).decode().strip()
    return out or None


class ImportIndex:
    """Answers "did any other committed file already import this module?" with `git grep` at HEAD.

    One targeted grep per module (cached), never a scan of the whole tree. If the repository
    has no commits yet, every module counts as known, so no "new dependency" signal fires.
    """

    def __init__(self, cwd: Optional[Union[str, Path]] = None, rev: str = "HEAD"):
        self.cwd = cwd
        self.rev = rev  # the revision searched; a past commit's parent when replaying history
        self._cache: Dict[Tuple[str, str], bool] = {}

    def __call__(self, module: str, path: str) -> bool:
        key = (module, path)
        if key not in self._cache:
            self._cache[key] = self._known(module, path)
        return self._cache[key]

    def _known(self, module: str, path: str) -> bool:
        m = re.sub(r"([.+*?^$(){}|\[\]\\])", r"\\\1", module)
        pattern = (
            rf"(^|[[:space:]])(import|from)[[:space:]]+{m}([[:space:].]|$)"
            rf"|require\(['\"]{m}['\"/]|from ['\"]{m}['\"/]"
        )
        result = subprocess.run(
            ["git", "grep", "-q", "-E", "-e", pattern, self.rev, "--", ".", f":(exclude,literal){path}"],
            cwd=self.cwd, capture_output=True,
        )
        if result.returncode == 0:
            return True
        return result.returncode != 1  # 1 = searched, not found; anything else (no HEAD...) = unknown
