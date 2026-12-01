"""Turn "what is staged" into structured data.

Uses `git diff --staged` with `-z` so paths with spaces, newlines and non-ASCII
characters survive. The patch is requested with `--unified=1`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

from .gitutil import run_git

_DIFF_FLAGS = ["-M", "--no-color", "--no-ext-diff", "--no-textconv"]
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # the parent of a root commit

# What to diff: the index (staged changes), or two revisions (a past commit, for `whack replay`).
Source = Optional[Tuple[str, str]]


def _source_args(source: Source) -> List[str]:
    return ["--staged"] if source is None else [source[0], source[1]]


@dataclass
class StagedChange:
    path: str  # new path for renames
    status: str  # A, M, D or R
    old_path: Optional[str] = None  # only for renames
    similarity: Optional[int] = None  # percent, only for renames
    lines_added: int = 0
    lines_removed: int = 0
    added_text: str = ""  # added lines, newline-joined, no '+' prefix
    removed_text: str = ""  # removed lines, newline-joined, no '-' prefix
    is_binary: bool = False
    patch: str = ""  # hunks only (from the first '@@'), unified=1

    @property
    def changed_lines(self) -> int:
        return self.lines_added + self.lines_removed

    @property
    def is_pure_rename(self) -> bool:
        return self.status == "R" and self.changed_lines == 0 and not self.is_binary


def _split_z(data: bytes) -> List[str]:
    parts = data.split(b"\0")
    if parts and parts[-1] == b"":
        parts.pop()
    return [p.decode("utf-8", "surrogateescape") for p in parts]


def _parse_name_status(tokens: List[str]) -> List[Tuple[str, str, Optional[str], Optional[int]]]:
    """-> [(status, path, old_path, similarity)] in git's order."""
    out = []
    i = 0
    while i < len(tokens):
        code = tokens[i]
        kind = code[:1]
        if kind in ("R", "C"):
            old, new = tokens[i + 1], tokens[i + 2]
            out.append(("R", new, old, int(code[1:] or 0)))
            i += 3
        else:
            status = kind if kind in ("A", "M", "D") else "M"  # type changes count as edits
            out.append((status, tokens[i + 1], None, None))
            i += 2
    return out


def _parse_numstat(tokens: List[str]) -> Dict[str, Tuple[int, int, bool]]:
    """-> {path: (added, removed, is_binary)} keyed by the new path."""
    out: Dict[str, Tuple[int, int, bool]] = {}
    i = 0
    while i < len(tokens):
        added, removed, path = tokens[i].split("\t", 2)
        if path == "":  # rename: the next two tokens are old and new path
            path = tokens[i + 2]
            i += 3
        else:
            i += 1
        binary = added == "-"
        out[path] = (0 if binary else int(added), 0 if binary else int(removed), binary)
    return out


def _parse_patch(raw: str) -> Tuple[str, str, str]:
    """Split one file's diff into (hunks, added_text, removed_text)."""
    lines = raw.split("\n")
    start = next((i for i, ln in enumerate(lines) if ln.startswith("@@")), None)
    if start is None:
        return "", "", ""
    hunks = lines[start:]
    while hunks and hunks[-1] == "":
        hunks.pop()
    added = [ln[1:] for ln in hunks if ln.startswith("+")]
    removed = [ln[1:] for ln in hunks if ln.startswith("-")]
    return "\n".join(hunks), "\n".join(added), "\n".join(removed)


def _blocks_from_full_diff(cwd, expected: int, source: Source = None) -> Optional[List[str]]:
    """One `git diff` call, split per file. Content lines always carry a ' ', '+' or
    '-' prefix, so a line starting with `diff --git ` is always a file header.
    Returns None if the block count does not match the file list."""
    raw = run_git(["diff", *_source_args(source), *_DIFF_FLAGS, "--unified=1"], cwd).decode("utf-8", "replace")
    blocks = [b for b in raw.split("diff --git ")[1:]]
    return blocks if len(blocks) == expected else None


def _block_for(cwd, entry, source: Source = None) -> str:
    _status, path, old, _sim = entry
    paths = [old, path] if old else [path]
    return run_git(
        ["--literal-pathspecs", "diff", *_source_args(source), *_DIFF_FLAGS, "--unified=1", "--", *paths], cwd
    ).decode("utf-8", "replace")


def collect_commit(cwd: Optional[Union[str, Path]], rev: str) -> List[StagedChange]:
    """The changes a past commit made (against its first parent, or nothing for a root commit)."""
    parent = run_git(["rev-parse", "--verify", "--quiet", f"{rev}^"], cwd, check=False).decode().strip()
    return collect(cwd, (parent or EMPTY_TREE, rev))


def collect(cwd: Optional[Union[str, Path]] = None, source: Source = None) -> List[StagedChange]:
    """Everything that is staged (or changed between two revisions), as `StagedChange` objects in git's order."""
    base = _source_args(source)
    entries = _parse_name_status(
        _split_z(run_git(["diff", *base, *_DIFF_FLAGS, "--name-status", "-z"], cwd))
    )
    if not entries:
        return []
    numstat = _parse_numstat(_split_z(run_git(["diff", *base, *_DIFF_FLAGS, "--numstat", "-z"], cwd)))
    blocks = _blocks_from_full_diff(cwd, len(entries), source)

    changes: List[StagedChange] = []
    for i, entry in enumerate(entries):
        status, path, old, sim = entry
        added, removed, binary = numstat.get(path, (0, 0, False))
        raw = blocks[i] if blocks is not None else _block_for(cwd, entry, source)
        patch, added_text, removed_text = ("", "", "") if binary else _parse_patch(raw)
        changes.append(
            StagedChange(
                path=path, status=status, old_path=old, similarity=sim,
                lines_added=added, lines_removed=removed,
                added_text=added_text, removed_text=removed_text,
                is_binary=binary, patch=patch,
            )
        )
    return changes
