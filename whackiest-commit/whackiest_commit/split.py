"""Split flow (Phase 7): one commit per category on a new branch, then push.

Order of operations (each step is undone by `whack undo-split`):

  1. backup     refs/whackiest/backup-<ts> -> `git stash create` (working tree + index)
  2. park       unstaged edits go to a stash (`--keep-index`), only if there are any
  3. branch     `split/<base>-<YYYYMMDD-HHMM>` (a counter is added if the name exists)
  4. unstage    `git reset -q`
  5. commit     per group, in dependency order: `git add -A -- <files>` + `git commit --no-verify`
  6. restore    pop the parked stash
  7. push       `git push -u <remote> <branch>` unless the original branch was protected
  8. finish     stay on the new branch (`after_split: stay`) or go back (`return`)

Every nested git command runs with WHACKIEST_SKIP=1: `--no-verify` skips pre-commit and commit-msg
but NOT prepare-commit-msg, so without the guard the hook would call itself.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Union

from .analysis import Analysis, GroupInfo
from .config import Config
from .gitutil import GitError, git_dir
from .messages import validate_message

BACKUP_PREFIX = "refs/whackiest/backup-"


class SplitError(RuntimeError):
    """The split could not be done; the repository was left as it was (or restored)."""


@dataclass
class SplitCommit:
    category: str
    message: str
    files: List[str]
    sha: str


@dataclass
class SplitResult:
    branch: str
    original_branch: Optional[str]
    original_head: str
    backup_ref: str
    commits: List[SplitCommit] = field(default_factory=list)
    pushed: bool = False
    push_skipped: str = ""  # why the push did not happen
    push_error: str = ""
    remote: str = "origin"
    stayed: bool = True
    parked_restored: bool = True

    @property
    def recover_command(self) -> str:
        return f"git push -u {self.remote} {self.branch}"

    def summary(self) -> str:
        n = len(self.commits)
        out = f"Split into {n} commit{'s' if n != 1 else ''} on {self.branch}"
        if self.pushed:
            out += " and pushed."
        elif self.push_skipped:
            out += f". Not pushed ({self.push_skipped}). To push later: {self.recover_command}"
        elif self.push_error:
            out += f". Push failed ({self.push_error}). To push later: {self.recover_command}"
        else:
            out += "."
        return out + " Original commit cancelled."


# --------------------------------------------------------------------------- git helpers


class _Git:
    def __init__(self, cwd: Union[str, Path]):
        self.cwd = str(cwd)
        env = {k: v for k, v in os.environ.items() if k not in ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE")}
        env["WHACKIEST_SKIP"] = "1"  # nested commits must not re-enter our hooks
        self.env = env

    def __call__(self, *args: str, check: bool = True, input: Optional[str] = None) -> str:
        proc = subprocess.run(["git", *args], cwd=self.cwd, env=self.env, capture_output=True, text=True, input=input)
        if check and proc.returncode != 0:
            raise GitError(f"git {' '.join(args[:3])} failed: {(proc.stderr or proc.stdout).strip()}")
        return proc.stdout.strip()

    def ok(self, *args: str) -> bool:
        return subprocess.run(["git", *args], cwd=self.cwd, env=self.env, capture_output=True).returncode == 0


def _branch_name(git: _Git, original: Optional[str], head: str, now: datetime) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", original) if original else f"detached-{head[:7]}"
    name = f"split/{base.strip('-')}-{now.strftime('%Y%m%d-%H%M')}"
    candidate, n = name, 1
    while git.ok("show-ref", "--verify", "--quiet", f"refs/heads/{candidate}"):
        n += 1
        candidate = f"{name}-{n}"
    return candidate


def _meta_dir(cwd) -> Path:
    return git_dir(cwd) / "whackiest" / "splits"


def _group_paths(analysis: Analysis, group: GroupInfo) -> List[str]:
    """Paths to `git add`: the files plus the old paths of renames."""
    paths: List[str] = []
    for f in group.files:
        paths.append(f)
        old = analysis.files.get(f, {}).get("old_path")
        if old:
            paths.append(old)
    return paths


# --------------------------------------------------------------------------- split


def plan_messages(analysis: Analysis, cfg: Config, overrides: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """The message per category, validated. Raises SplitError for an invalid one."""
    messages = {}
    for g in analysis.groups:
        msg = (overrides or {}).get(g.category) or g.message
        v = validate_message(msg, cfg)
        if not v.ok or not msg.startswith(g.category + ":"):
            raise SplitError(f"invalid message for the {g.category} group: {msg!r} ({'; '.join(v.errors) or 'wrong prefix'})")
        messages[g.category] = msg
    return messages


def split(
    analysis: Analysis,
    cfg: Optional[Config] = None,
    cwd: Union[str, Path, None] = None,
    messages: Optional[Dict[str, str]] = None,
    push: bool = True,
    now: Optional[datetime] = None,
) -> SplitResult:
    """Run the split flow for the currently staged changes described by `analysis`."""
    cfg = cfg or Config()
    cwd = cwd or "."
    git = _Git(cwd)
    if len(analysis.groups) < 2:
        raise SplitError("nothing to split: the staged changes are one kind of change")
    msgs = plan_messages(analysis, cfg, messages)
    now = now or datetime.now()

    original = git("symbolic-ref", "--short", "-q", "HEAD", check=False) or None
    head = git("rev-parse", "HEAD")
    stamp = now.strftime("%Y%m%d-%H%M%S-%f")
    backup_ref = f"{BACKUP_PREFIX}{stamp}"
    stash_commit = git("stash", "create", check=False)
    git("update-ref", backup_ref, stash_commit or head)
    branch = _branch_name(git, original, head, now)
    result = SplitResult(branch=branch, original_branch=original, original_head=head, backup_ref=backup_ref,
                         remote=cfg.remote)
    meta = {"backup_ref": backup_ref, "original_branch": original, "original_head": head, "split_branch": branch,
            "created": now.isoformat(), "had_stash": bool(stash_commit), "pushed": False, "remote": cfg.remote}

    parked = bool(git("diff", "--name-only")) or bool(git("ls-files", "--deleted"))
    try:
        if parked:
            git("stash", "push", "--keep-index", "-m", f"whackiest-unstaged-{stamp}")
        git("checkout", "-q", "-b", branch)
        git("reset", "-q")
        for g in analysis.groups:
            git("add", "-A", "--", *_group_paths(analysis, g))
            if not git("diff", "--cached", "--name-only"):
                continue  # nothing staged for this group (e.g. the change was undone)
            git("commit", "-q", "--no-verify", "-m", msgs[g.category])
            result.commits.append(SplitCommit(g.category, msgs[g.category], list(g.files), git("rev-parse", "HEAD")))
        if parked:
            _restore_parked(git, result)
    except (GitError, SplitError) as exc:
        _restore(git, meta, force=True)
        raise SplitError(f"split failed and was rolled back: {exc}") from exc

    # push
    if not push:
        result.push_skipped = "--no-push"
    elif original in cfg.protected_branches and not cfg.push_from_protected:
        result.push_skipped = f"'{original}' is protected; set push_from_protected to push split branches"
    elif branch in cfg.protected_branches:
        result.push_skipped = f"'{branch}' is protected"
    else:
        try:
            git("push", "-u", cfg.remote, branch)
            result.pushed = True
        except GitError as exc:
            result.push_error = str(exc).splitlines()[0][:200]
    meta["pushed"] = result.pushed

    if cfg.after_split == "return" and original and not git("status", "--porcelain", "-uno"):
        git("checkout", "-q", original)
        result.stayed = False
    meta["post_status"] = git("status", "--porcelain=v1", "-uno")
    meta["commits"] = [c.sha for c in result.commits]
    meta["stayed"] = result.stayed
    d = _meta_dir(cwd)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{stamp}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return result


def _restore_parked(git: _Git, result: SplitResult) -> None:
    """Bring the parked unstaged edits back.

    Not `git stash pop`: for a file that was staged as new and edited afterwards, pop sees an
    add/add conflict against the original HEAD. The stash's index commit (`stash^2`) is exactly
    what was committed, so the unstaged edits are the diff from it to the stash itself.
    """
    try:
        delta = git("diff", "--binary", "--no-renames", "stash@{0}^2", "stash@{0}")
        if delta:
            git("apply", "--whitespace=nowarn", "-", input=delta + "\n")
        git("stash", "drop", "-q")
    except GitError as exc:
        result.parked_restored = False
        raise SplitError(f"could not restore your unstaged edits: {exc}") from exc


# --------------------------------------------------------------------------- undo


def _restore(git: _Git, meta: dict, force: bool) -> None:
    """Put the repository back to the state captured in the backup."""
    original = meta["original_branch"]
    if original:
        git("checkout", "-q", "-f", original)
    else:
        git("checkout", "-q", "-f", "--detach", meta["original_head"])
    git("reset", "-q", "--hard")  # clean slate; the backup below brings the staged and unstaged changes back
    if meta["had_stash"]:
        # Files that were staged as new became untracked after `git reset`; clear them so the
        # backup can re-add them.
        added = git("diff", "--name-only", "--diff-filter=A", "HEAD", f"{meta['backup_ref']}^2", check=False)
        for rel in filter(None, added.splitlines()):
            try:
                (Path(git.cwd) / rel).unlink()
            except OSError:
                pass
        git("stash", "apply", "-q", "--index", meta["backup_ref"])
    # drop the parked stash created by the split, if it is still there
    for line in git("stash", "list", check=False).splitlines():
        if "whackiest-unstaged-" in line:
            git("stash", "drop", "-q", line.split(":")[0])
            break
    if meta["split_branch"] != original:
        git("branch", "-D", meta["split_branch"], check=False)


def latest_backup(cwd: Union[str, Path, None] = None) -> Optional[dict]:
    """Metadata of the most recent split that has not been undone."""
    d = _meta_dir(cwd or ".")
    for path in sorted(d.glob("*.json"), reverse=True) if d.is_dir() else []:
        meta = json.loads(path.read_text(encoding="utf-8"))
        meta["_file"] = str(path)
        if not meta.get("undone"):
            return meta
    return None


def undo_split(cwd: Union[str, Path, None] = None, force: bool = False) -> str:
    """Restore the repository to the state before the latest split. Returns a report."""
    cwd = cwd or "."
    git = _Git(cwd)
    meta = latest_backup(cwd)
    if meta is None:
        raise SplitError("no split to undo (no backup found under .git/whackiest/splits)")
    if not git.ok("rev-parse", "--verify", "--quiet", meta["backup_ref"]):
        raise SplitError(f"the backup ref {meta['backup_ref']} no longer exists")
    original = meta["original_branch"]
    if original and not force:
        if git("rev-parse", original, check=False) != meta["original_head"]:
            raise SplitError(f"'{original}' has moved since the split; use --force to restore anyway")
    if not force and git("status", "--porcelain=v1", "-uno") != meta.get("post_status", ""):
        raise SplitError("files changed since the split; use --force to discard those changes and restore")
    _restore(git, meta, force)
    path = Path(meta["_file"])
    meta["undone"] = True
    path.write_text(json.dumps({k: v for k, v in meta.items() if k != "_file"}, indent=2), encoding="utf-8")
    report = f"Restored the state from before the split; removed branch {meta['split_branch']}."
    if meta.get("pushed"):
        report += f" It was pushed: delete it with `git push {meta['remote']} --delete {meta['split_branch']}`."
    return report
