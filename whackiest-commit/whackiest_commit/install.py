"""Install the three hooks straight into `.git/hooks` (no `pre-commit` framework needed).

`setup.sh` (Phase 10) prefers the `pre-commit` framework; this direct installer is the
fallback and what the integration tests use. The scripts call the interpreter that
installed this package, so no PATH setup is required.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import List, Optional, Union


STAGES = ("pre-commit", "prepare-commit-msg", "commit-msg")
MARKER = "# wHACKiest Commit hook"


class ForeignHookError(RuntimeError):
    """A hook that is not ours is already installed."""


def hook_script(stage: str, python: Optional[str] = None) -> str:
    python = python or sys.executable
    return f'#!/bin/sh\n{MARKER}\nexec "{python}" -m whackiest_commit.hooks {stage} "$@"\n'


def hooks_dir(cwd: Optional[Union[str, Path]] = None) -> Path:
    from .gitutil import run_git

    out = run_git(["rev-parse", "--git-path", "hooks"], cwd).decode().strip()
    p = Path(out)
    return p if p.is_absolute() else Path(cwd or ".") / p


def install_direct_hooks(cwd: Optional[Union[str, Path]] = None, python: Optional[str] = None) -> List[Path]:
    """Write the three hook scripts. Re-running is harmless; a foreign hook is never overwritten."""
    target = hooks_dir(cwd)
    target.mkdir(parents=True, exist_ok=True)
    written = []
    for stage in STAGES:
        path = target / stage
        if path.exists() and MARKER not in path.read_text(encoding="utf-8", errors="replace"):
            raise ForeignHookError(f"{path} already exists and is not a wHACKiest hook")
        path.write_text(hook_script(stage, python), encoding="utf-8")
        path.chmod(0o755)
        written.append(path)
    return written


def uninstall_direct_hooks(cwd: Optional[Union[str, Path]] = None) -> List[Path]:
    removed = []
    for stage in STAGES:
        path = hooks_dir(cwd) / stage
        if path.exists() and MARKER in path.read_text(encoding="utf-8", errors="replace"):
            path.unlink()
            removed.append(path)
    return removed


# =========================================================================== whole-repository install (Phase 10)

import shutil  # noqa: E402
import subprocess  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402

from .gitutil import repo_root, run_git  # noqa: E402
from .templates import PRE_COMMIT_BLOCK, PRE_COMMIT_CONFIG, STAGE_IDS, WHACKIEST_YAML  # noqa: E402

EDITOR_KEYS = ("whackiest.fallbackEditor", "whackiest.originalEditor", "whackiest.hadLocalEditor")
HOOK_TYPES = ("pre-commit", "prepare-commit-msg", "commit-msg")


@dataclass
class InstallReport:
    mode: str = ""  # framework | direct
    created: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    ok: bool = True


def framework_executable(python: Optional[str] = None) -> Optional[str]:
    """The `pre-commit` executable next to the interpreter, or on PATH."""
    beside = Path(python or sys.executable).parent / "pre-commit"
    if beside.exists():
        return str(beside)
    return shutil.which("pre-commit")


def _git_config(cwd, *args: str) -> str:
    return run_git(["config", *args], cwd, check=False).decode().strip()


def editor_command(python: Optional[str] = None) -> str:
    """How git should call the editor shim: the console script when it is on PATH, else `python -m`."""
    if shutil.which("whack-editor"):
        return "whack-editor"
    return f'"{python or sys.executable}" -m whackiest_commit.tui'


def set_editor(cwd: Optional[Union[str, Path]] = None, python: Optional[str] = None) -> str:
    """Point the repo-local `core.editor` at the shim and remember the previous editor. Idempotent."""
    cwd = cwd or "."
    current_local = _git_config(cwd, "--local", "--get", "core.editor")
    shim = editor_command(python)
    is_ours = "whack-editor" in current_local or "whackiest_commit.tui" in current_local
    if not is_ours:
        previous = current_local or _git_config(cwd, "--get", "core.editor") or os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi"
        run_git(["config", "--local", "whackiest.fallbackEditor", previous], cwd)
        run_git(["config", "--local", "whackiest.originalEditor", current_local], cwd)
        run_git(["config", "--local", "whackiest.hadLocalEditor", "true" if current_local else "false"], cwd)
    run_git(["config", "--local", "core.editor", shim], cwd)
    return shim


def restore_editor(cwd: Optional[Union[str, Path]] = None) -> str:
    """Undo `set_editor`: put back the original repo-local `core.editor` (or remove it)."""
    cwd = cwd or "."
    had = _git_config(cwd, "--local", "--get", "whackiest.hadLocalEditor") == "true"
    original = _git_config(cwd, "--local", "--get", "whackiest.originalEditor")
    current = _git_config(cwd, "--local", "--get", "core.editor")
    if "whack-editor" in current or "whackiest_commit.tui" in current:
        if had and original:
            run_git(["config", "--local", "core.editor", original], cwd)
        else:
            run_git(["config", "--local", "--unset", "core.editor"], cwd, check=False)
    for key in EDITOR_KEYS:
        run_git(["config", "--local", "--unset", key], cwd, check=False)
    return original


def _write_if_missing(path: Path, text: str, report: InstallReport) -> None:
    if not path.exists():
        path.write_text(text, encoding="utf-8")
        report.created.append(path.name)


def _config_has_our_hooks(path: Path) -> bool:
    text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    return all(i in text for i in STAGE_IDS)


def _upgrade_entries(path: Path) -> bool:
    """Rewrite entries from the first template (`entry: whackiest-pre-commit`) to the PATH-proof form."""
    from .templates import entry_for

    text = path.read_text(encoding="utf-8")
    new = text
    for script in ("whackiest-pre-commit", "whackiest-prepare-commit-msg", "whackiest-commit-msg"):
        new = re.sub(rf"^(\s*)entry: {script}\s*$", lambda m, s=script: f"{m.group(1)}entry: {entry_for(s)}", new, flags=re.M)
    if new != text:
        path.write_text(new, encoding="utf-8")
        return True
    return False


def _append_hooks(path: Path) -> bool:
    """Append our hooks to an existing config whose last top-level key is `repos:`."""
    import yaml

    text = path.read_text(encoding="utf-8")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return False
    if not isinstance(data, dict) or list(data)[-1] != "repos" or not isinstance(data.get("repos"), list):
        return False
    path.write_text(text.rstrip("\n") + "\n  - repo: local\n" + PRE_COMMIT_BLOCK.split("  - repo: local\n", 1)[1], encoding="utf-8")
    return True


def install_repo(cwd: Optional[Union[str, Path]] = None, mode: str = "auto", python: Optional[str] = None) -> InstallReport:
    """Templates, hooks and the editor shim for one repository. Safe to run again."""
    root = repo_root(cwd)
    report = InstallReport()
    framework = framework_executable(python)
    use_framework = mode == "framework" or (mode == "auto" and framework is not None)
    if use_framework and framework is None:
        report.notes.append("the pre-commit framework is not installed; installing direct git hooks instead")
        use_framework = False

    _write_if_missing(root / ".whackiest.yaml", WHACKIEST_YAML, report)
    if use_framework:
        config = root / ".pre-commit-config.yaml"
        if not config.exists():
            config.write_text(PRE_COMMIT_CONFIG, encoding="utf-8")
            report.created.append(config.name)
        elif _upgrade_entries(config):
            report.notes.append("updated the wHACKiest entries in .pre-commit-config.yaml so they work without ~/.local/bin on PATH")
        elif not _config_has_our_hooks(config):
            if _append_hooks(config):
                report.notes.append("added the wHACKiest hooks to your existing .pre-commit-config.yaml")
            else:
                report.ok = False
                report.notes.append("your .pre-commit-config.yaml has no wHACKiest hooks and could not be edited safely; "
                                    "copy them from whackiest-commit/templates/pre-commit-config.yaml")
        if report.ok:
            args = [framework, "install", *sum((["--hook-type", t] for t in HOOK_TYPES), [])]
            proc = subprocess.run(args, cwd=root, capture_output=True, text=True)
            if proc.returncode != 0:
                report.ok = False
                report.notes.append("pre-commit install failed: " + (proc.stderr or proc.stdout).strip().splitlines()[-1])
        report.mode = "framework"
    else:
        try:
            install_direct_hooks(root, python)
        except ForeignHookError as exc:
            report.ok = False
            report.notes.append(str(exc))
        report.mode = "direct"
    set_editor(root, python)
    return report


def uninstall_repo(cwd: Optional[Union[str, Path]] = None, python: Optional[str] = None) -> List[str]:
    """Remove the hooks and restore the original editor. Committed config files are left alone."""
    root = repo_root(cwd)
    done: List[str] = []
    framework = framework_executable(python)
    config = root / ".pre-commit-config.yaml"
    if framework and _config_has_our_hooks(config):
        proc = subprocess.run([framework, "uninstall", *sum((["--hook-type", t] for t in HOOK_TYPES), [])],
                              cwd=root, capture_output=True, text=True)
        if proc.returncode == 0:
            done.append("removed the pre-commit framework hooks")
    removed = uninstall_direct_hooks(root)
    if removed:
        done.append(f"removed {len(removed)} direct hook(s)")
    restore_editor(root)
    done.append("restored the original core.editor")
    if config.exists() and _config_has_our_hooks(config):
        done.append("left .pre-commit-config.yaml in place (it is committed); delete the wHACKiest entries if you want them gone")
    return done
