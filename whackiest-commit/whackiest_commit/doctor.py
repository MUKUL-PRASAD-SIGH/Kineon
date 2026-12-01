"""`whack doctor`: check the whole setup and say how to fix each problem."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Union

from .config import ConfigError, load_config
from .gitutil import GitError, repo_root, run_git
from .install import HOOK_TYPES, MARKER, _config_has_our_hooks, editor_command
from .llm import KEY_FILE, GeminiClient, load_api_key

OK, WARN, FAIL = "ok", "warn", "FAIL"
SCRIPTS = ("whackiest-pre-commit", "whackiest-prepare-commit-msg", "whackiest-commit-msg", "whack-editor")


@dataclass
class Check:
    name: str
    status: str
    detail: str
    fix: str = ""


def _hook_state(root: Path, stage: str) -> str:
    """ours | framework | foreign | missing"""
    path = Path(run_git(["rev-parse", "--git-path", f"hooks/{stage}"], root).decode().strip())
    path = path if path.is_absolute() else root / path
    if not path.exists():
        return "missing"
    text = path.read_text(encoding="utf-8", errors="replace")
    if MARKER in text:
        return "ours"
    if "pre-commit" in text and "hook-impl" in text:
        return "framework"
    return "foreign"


def run_doctor(cwd: Optional[Union[str, Path]] = None, offline: bool = False) -> List[Check]:
    checks: List[Check] = []
    add = lambda *a: checks.append(Check(*a))  # noqa: E731

    if sys.version_info < (3, 10):
        add("python", FAIL, f"Python {sys.version.split()[0]} is too old", "install Python 3.10 or newer, then re-run ./setup.sh")
    else:
        add("python", OK, f"Python {sys.version.split()[0]}")
    git = shutil.which("git")
    if not git:
        add("git", FAIL, "git is not installed", "install git")
        return checks
    add("git", OK, subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip())
    try:
        root = repo_root(cwd)
    except (GitError, OSError):
        add("repository", FAIL, "not inside a git repository", "run `whack doctor` from your project")
        return checks
    add("repository", OK, str(root))

    try:
        cfg = load_config(root)
        add("config", OK, ".whackiest.yaml is valid" if (root / ".whackiest.yaml").exists() else "no .whackiest.yaml (defaults)")
    except ConfigError as exc:
        add("config", FAIL, str(exc), "fix or delete .whackiest.yaml")
        from .config import Config

        cfg = Config()

    states = {s: _hook_state(root, s) for s in HOOK_TYPES}
    framework_cfg = root / ".pre-commit-config.yaml"
    for stage, state in states.items():
        if state == "ours":
            add(f"hook {stage}", OK, "installed")
        elif state == "framework" and _config_has_our_hooks(framework_cfg):
            add(f"hook {stage}", OK, "installed via the pre-commit framework")
        elif state == "framework":
            add(f"hook {stage}", FAIL, "pre-commit is installed but .pre-commit-config.yaml has no wHACKiest hooks",
                "run ./setup.sh (or `whack install`)")
        elif state == "foreign":
            add(f"hook {stage}", FAIL, "another tool owns this hook", "run `whack install` after moving your hook into .pre-commit-config.yaml")
        else:
            add(f"hook {stage}", FAIL, "not installed", "run ./setup.sh (or `whack install`)")
    if any(s == "framework" for s in states.values()):
        default_bin = Path.home() / ".local" / "share" / "whackiest" / "venv" / "bin"
        missing = [n for n in SCRIPTS[:3] if not shutil.which(n) and not (default_bin / n).exists()]
        if missing:
            add("console scripts", FAIL, "not found on PATH or in " + str(default_bin) + ": " + ", ".join(missing),
                "run ./setup.sh (it installs them), or add their directory to PATH")
        else:
            where = "on PATH" if all(shutil.which(n) for n in SCRIPTS[:3]) else f"in {default_bin}"
            add("console scripts", OK, where)

    editor = run_git(["config", "--local", "--get", "core.editor"], root, check=False).decode().strip()
    fallback = run_git(["config", "--local", "--get", "whackiest.fallbackEditor"], root, check=False).decode().strip()
    if "whack-editor" not in editor and "whackiest_commit.tui" not in editor:
        add("editor shim", FAIL, f"core.editor is {editor or 'unset'}", f"run `git config core.editor {editor_command()}` or ./setup.sh")
    elif not fallback:
        add("editor shim", FAIL, "no fallback editor stored", "run `git config whackiest.fallbackEditor vim` (your usual editor)")
    elif shutil.which(fallback.split()[0]) is None and not Path(fallback.split()[0]).exists():
        add("editor shim", FAIL, f"fallback editor '{fallback}' was not found", "set whackiest.fallbackEditor to an editor that exists")
    else:
        add("editor shim", OK, f"core.editor -> shim, fallback '{fallback}'")

    key = load_api_key()
    key_file = KEY_FILE.expanduser()
    if key_file.exists():
        mode = stat.S_IMODE(key_file.stat().st_mode)
        if mode != 0o600:
            add("key file", FAIL, f"{key_file} has mode {oct(mode)}", f"chmod 600 {key_file}")
        else:
            add("key file", OK, f"{key_file} (mode 600)")
    if not key:
        add("gemini key", WARN, "no key: rules only (the tool works fully without one)", "run ./setup.sh to add one")
    elif not cfg.llm_model:
        add("gemini key", WARN, "key present but llm_model is empty: rules only", "set llm_model in .whackiest.yaml")
    elif offline:
        add("gemini key", OK, "present (not verified: --offline)")
    else:
        kind, detail = GeminiClient(key, cfg.llm_model, cfg.llm_timeout_s, 0).verify_status()
        status = {"ok": OK, "unreachable": WARN}.get(kind, FAIL)
        fix = {"rejected": "run ./setup.sh to replace the key", "model": "set llm_model in .whackiest.yaml"}.get(kind, "")
        add("gemini key", status, detail, fix)

    try:
        from .tui import NoTty, TtyTerminal

        TtyTerminal().close()
        add("terminal", OK, "a terminal is available")
    except NoTty:
        add("terminal", WARN, "no terminal here (normal in CI or an IDE button)",
            "commit from a terminal, or pass -m, or set WHACKIEST_SKIP=1")

    remote_url = run_git(["remote", "get-url", cfg.remote], root, check=False).decode().strip()
    if not remote_url:
        add("remote", WARN, f"no remote named '{cfg.remote}': splits will not be pushed", f"git remote add {cfg.remote} <url>")
    elif offline:
        add("remote", OK, f"{cfg.remote} -> {remote_url} (not contacted: --offline)")
    else:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        try:
            proc = subprocess.run(["git", "ls-remote", "--exit-code", "--heads", cfg.remote], cwd=root, capture_output=True,
                                  text=True, timeout=10, env=env)
            reachable = proc.returncode in (0, 2)  # 2 = reachable but no matching refs
        except (OSError, subprocess.SubprocessError):
            reachable = False
        add("remote", OK if reachable else FAIL, f"{cfg.remote} -> {remote_url}" + ("" if reachable else " is not reachable"),
            "" if reachable else "check your network and credentials, or `git remote set-url`")

    from .profile import load_profile, profile_is_stale

    if load_profile(root) is None:
        add("profile", WARN, "no .whackiest/profile.yaml yet", "run `whack profile` and commit the file")
    elif profile_is_stale(root):
        add("profile", WARN, "the profile is older than the README or the tree", "run `whack profile`")
    else:
        add("profile", OK, ".whackiest/profile.yaml is up to date")
    return checks


def format_report(checks: List[Check]) -> str:
    lines = []
    for c in checks:
        lines.append(f"[{c.status:>4}] {c.name}: {c.detail}")
        if c.fix and c.status != OK:
            lines.append(f"       fix: {c.fix}")
    failed = sum(1 for c in checks if c.status == FAIL)
    lines.append("")
    lines.append("All good." if not failed else f"{failed} problem(s) need fixing.")
    return "\n".join(lines)
