"""Terminal interaction (Phase 6): single-keypress menus, the review screen, the editor shim.

Git redirects stdin for hooks and the `pre-commit` framework captures output, so everything
here talks to the controlling terminal directly (`/dev/tty`, or `CONIN$`/`CONOUT$` on Windows).
The interaction layer is the thin `Terminal` class; `ScriptedTerminal` replaces it in tests.

Menus read one key without Enter. The message line is edited with prompt_toolkit (cursor,
arrows, backspace, paste, unicode). Ctrl+C and `q` abort cleanly: nothing is changed.
"""

from __future__ import annotations

import hashlib
import json
import os
import select
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Union

from .config import Config
from .messages import first_line, format_failure, validate_message

NO_TTY_MESSAGE = "wHACKiest: no terminal available. Run `git commit` from a terminal, or set WHACKIEST_SKIP=1."


class NoTty(RuntimeError):
    """There is no controlling terminal (IDE commit button, CI)."""


# --------------------------------------------------------------------------- terminals


class Terminal:
    """What the interactive flows need from a terminal. Replace in tests."""

    def write(self, text: str) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def read_key(self) -> str:  # pragma: no cover - interface
        """One keypress: a single character, or 'enter', 'esc', 'ctrl-c', 'ctrl-d'."""
        raise NotImplementedError

    def edit(self, prefill: str, label: str = "") -> Optional[str]:  # pragma: no cover - interface
        """Edit `prefill` on one line. None if the user pressed Ctrl+C."""
        raise NotImplementedError

    def close(self) -> None:
        pass


def prompt_edit(prefill: str, label: str = "> ", input=None, output=None) -> Optional[str]:
    """prompt_toolkit single-line editor with a pre-filled value. None on Ctrl+C / Ctrl+D."""
    from prompt_toolkit import PromptSession

    session = PromptSession(input=input, output=output)
    try:
        return session.prompt(label, default=prefill)
    except (KeyboardInterrupt, EOFError):
        return None


def controlling_tty_path() -> str:
    """The device path of this process's controlling terminal, or `/dev/tty` if it cannot be found.

    macOS's kqueue refuses to watch `/dev/tty` itself (prompt_toolkit then fails with EOF), but it
    accepts the real device (`/dev/ttys003`), which `ps` reports.
    """
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["ps", "-o", "tty=", "-p", str(os.getpid())], capture_output=True, text=True, timeout=2)
            name = out.stdout.strip()
            if name and name not in ("?", "??"):
                path = name if name.startswith("/dev/") else "/dev/" + name
                if os.path.exists(path):
                    return path
        except (OSError, subprocess.SubprocessError):
            pass
    return "/dev/tty"


class TtyTerminal(Terminal):
    """The real terminal, opened directly so it works inside git hooks."""

    def __init__(self) -> None:
        try:
            if os.name == "nt":  # pragma: no cover - Windows: WSL or Git Bash is the supported route
                self._in = open("CONIN$", "r")
                self._out = open("CONOUT$", "w")
            else:
                open("/dev/tty", "r").close()  # no controlling terminal -> OSError -> NoTty
                path = controlling_tty_path()
                try:
                    self._in, self._out = open(path, "r"), open(path, "w")
                except OSError:
                    self._in, self._out = open("/dev/tty", "r"), open("/dev/tty", "w")
        except OSError as exc:
            raise NoTty(str(exc)) from exc
        self._fd = self._in.fileno()

    def write(self, text: str) -> None:
        self._out.write(text)
        self._out.flush()

    def read_key(self) -> str:
        import termios
        import tty

        saved = termios.tcgetattr(self._fd)
        try:
            tty.setcbreak(self._fd)
            try:
                first = os.read(self._fd, 1)
            except KeyboardInterrupt:
                return "ctrl-c"
            if first in (b"\r", b"\n"):
                return "enter"
            if first == b"\x03":
                return "ctrl-c"
            if first == b"\x04":
                return "ctrl-d"
            if first == b"\x1b":  # Escape, or the start of an arrow/function key sequence: drain it
                while select.select([self._fd], [], [], 0.02)[0]:
                    os.read(self._fd, 1)
                return "esc"
            need = 0
            if first[0] >= 0xF0:
                need = 3
            elif first[0] >= 0xE0:
                need = 2
            elif first[0] >= 0xC0:
                need = 1
            data = first + (os.read(self._fd, need) if need else b"")
            return data.decode("utf-8", "replace")
        finally:
            termios.tcsetattr(self._fd, termios.TCSADRAIN, saved)

    def edit(self, prefill: str, label: str = "> ") -> Optional[str]:
        from prompt_toolkit.input.defaults import create_input
        from prompt_toolkit.output.defaults import create_output

        return prompt_edit(prefill, label, input=create_input(stdin=self._in), output=create_output(stdout=self._out))

    def close(self) -> None:
        for f in (self._in, self._out):
            try:
                f.close()
            except OSError:
                pass


class ScriptedTerminal(Terminal):
    """Feeds scripted keys and edits; records everything written. For tests."""

    def __init__(self, keys: Iterable[str] = (), edits: Iterable[Optional[str]] = ()):
        self.keys: List[str] = list(keys)
        self.edits: List[Optional[str]] = list(edits)
        self.output: List[str] = []
        self.edit_prefills: List[str] = []

    def write(self, text: str) -> None:
        self.output.append(text)

    @property
    def text(self) -> str:
        return "".join(self.output)

    def read_key(self) -> str:
        if not self.keys:
            raise AssertionError("scripted terminal ran out of keys")
        return self.keys.pop(0)

    def edit(self, prefill: str, label: str = "> ") -> Optional[str]:
        if not self.edits:
            raise AssertionError("scripted terminal ran out of edits")
        self.edit_prefills.append(prefill)
        return self.edits.pop(0)


def open_terminal() -> Terminal:
    """The factory hooks use; tests monkeypatch it. Raises NoTty."""
    return TtyTerminal()


# --------------------------------------------------------------------------- menus


def ask(term: Terminal, prompt: str, options: Dict[str, str]) -> str:
    """Show `prompt` and wait for one of the keys in `options` (key -> action name).

    Unknown keys are ignored. Ctrl+C, Ctrl+D and Esc return 'abort'.
    """
    term.write(prompt + " ")
    while True:
        key = term.read_key()
        if key in ("ctrl-c", "ctrl-d"):
            term.write("\n")
            return "abort"
        action = options.get(key.lower() if len(key) == 1 else key)
        if action:
            term.write(f"{action}\n")
            return action


def choose_mixed_action(term: Terminal, analysis) -> str:
    """`[s]plit [o]ne commit [a]bort` for changes that mix categories. -> split | one | abort."""
    term.write(f"\nThis commit mixes {len(analysis.groups)} kinds of change:\n")
    term.write(render_breakdown(analysis) + "\n\n")
    return ask(term, "[s]plit into one commit per category   [o]ne commit   [a]bort:",
               {"s": "split", "o": "one", "a": "abort", "q": "abort", "esc": "abort"})


def render_breakdown(analysis) -> str:
    """Share table with the signals that fired per category."""
    by_category: Dict[str, List[str]] = {}
    for path, info in analysis.files.items():
        why = info["reason"] or "; ".join(s.split(": ", 1)[-1] for s in info["signals"][:3]) or "no strong signal"
        by_category.setdefault(info["category"] or f"uncertain (guess: {info['leader']})", []).append(f"{path}: {why}")
    lines = []
    for row in analysis.breakdown:
        lines.append("  " + row)
        category = row.split()[0]
        lines += [f"      - {item}" for item in by_category.get(category, [])[:4]]
    unresolved = [p for p, i in analysis.files.items() if i["category"] is None]
    if unresolved:
        lines.append("  uncertain: " + ", ".join(unresolved[:5]))
    if analysis.secrets:
        lines.append("  ! possible secrets in: " + ", ".join(sorted(analysis.secrets)))
    return "\n".join(lines)


def ask_secret_approval(term: Terminal, analysis) -> str:
    """H7: secrets were found, so nothing was sent to Gemini. -> 'send' (redacted diff), 'rules' or 'abort'."""
    term.write("\n! Possible secrets were found in: " + ", ".join(sorted(analysis.secrets)) + "\n")
    term.write("  Nothing was sent to Gemini. Sending would use the redacted diff only.\n")
    action = ask(term, "[Enter] continue with rules only   [c] send the redacted diff to Gemini   [q]uit:",
                 {"enter": "rules", "c": "send", "q": "abort", "esc": "abort"})
    return action


# --------------------------------------------------------------------------- the review screen


@dataclass
class ReviewResult:
    accepted: bool
    message: str


def _replace_prefix(message: str, prefix: str) -> str:
    description = message.split(":", 1)[1].strip() if ":" in message else message.strip()
    return f"{prefix}: {description or 'describe the change'}"


def choose_prefix(term: Terminal, cfg: Config) -> Optional[str]:
    """Show the nine prefixes and let the user pick one with a digit. None = cancelled."""
    names = list(cfg.prefixes)
    term.write("\nPick a prefix:\n")
    for i, name in enumerate(names, 1):
        term.write(f"  {i}  {name:<11} {cfg.prefixes[name]}\n")
    options = {str(i): name for i, name in enumerate(names, 1)}
    options.update({"esc": "cancel", "q": "cancel"})
    action = ask(term, "number (Esc to cancel):", options)
    return None if action in ("cancel", "abort") else action


def review_message(
    term: Terminal,
    analysis,
    message: str,
    cfg: Optional[Config] = None,
    regenerate: Optional[Callable[[str], Optional[str]]] = None,
    source: str = "rules",
) -> ReviewResult:
    """`[Enter] accept [e]dit [r]egenerate [p]refix [q]uit` until the message is valid and accepted."""
    cfg = cfg or Config()
    term.write(f"\nSuggested commit message ({source}):\n\n    {message}\n\n")
    term.write("Breakdown:\n" + render_breakdown(analysis) + "\n\n")
    while True:
        valid = validate_message(message, cfg)
        if not valid.ok:
            term.write(format_failure(valid, cfg) + "\n")
            options = {"e": "edit", "p": "prefix", "q": "abort", "esc": "abort"}
            prompt = "[e]dit  [p]refix  [q]uit:"
        else:
            options = {"enter": "accept", "e": "edit", "r": "regenerate", "p": "prefix", "q": "abort", "esc": "abort"}
            prompt = f"{message}\n[Enter] accept  [e]dit  [r]egenerate  [p]refix  [q]uit:"
        action = ask(term, prompt, options)
        if action == "abort":
            return ReviewResult(False, message)
        if action == "accept":
            return ReviewResult(True, message)
        if action == "edit":
            edited = term.edit(message, "message> ")
            if edited is None:
                return ReviewResult(False, message)
            message = edited.strip() or message
        elif action == "regenerate":
            new = regenerate(message) if regenerate else None
            if new:
                message = new
                term.write(f"New suggestion: {message}\n")
            else:
                term.write("Nothing new to suggest (rules give one answer; a Gemini key allows rewrites).\n")
        elif action == "prefix":
            chosen = choose_prefix(term, cfg)
            if chosen:
                message = _replace_prefix(message, chosen)


# --------------------------------------------------------------------------- approval + editor shim


def _approval_path(cwd: Optional[Union[str, Path]] = None) -> Path:
    from .gitutil import git_dir

    return git_dir(cwd) / "whackiest" / "approved.json"


def _digest(subject: str) -> str:
    return hashlib.sha256(subject.encode("utf-8")).hexdigest()


def write_approval(message: str, cwd: Optional[Union[str, Path]] = None) -> None:
    """Remember that the developer approved this first line in the terminal."""
    path = _approval_path(cwd)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"subject": _digest(first_line(message))}), encoding="utf-8")


def consume_approval(message_file: Union[str, Path], cwd: Optional[Union[str, Path]] = None) -> bool:
    """True if `message_file` holds the message approved in the terminal. The approval is single use."""
    try:
        path = _approval_path(cwd)
        data = json.loads(path.read_text(encoding="utf-8"))
        path.unlink()
        text = Path(message_file).read_text(encoding="utf-8", errors="replace")
        return data.get("subject") == _digest(first_line(text))
    except (OSError, ValueError, KeyError):
        return False


def fallback_editor(cwd: Optional[Union[str, Path]] = None) -> str:
    """The editor to open when the message was not approved: `whackiest.fallbackEditor`, else the usual ones."""
    from .gitutil import run_git

    configured = run_git(["config", "--get", "whackiest.fallbackEditor"], cwd, check=False).decode().strip()
    for candidate in (configured, os.environ.get("VISUAL", ""), os.environ.get("EDITOR", ""), "vi"):
        if candidate and "whack-editor" not in candidate and "whackiest_commit.tui" not in candidate:
            return candidate
    return "vi"


def editor_main(argv: Optional[Sequence[str]] = None) -> int:
    """`whack-editor`, set as the repo-local `core.editor`.

    Does nothing when the message was already approved in the terminal; otherwise opens
    the editor stored in `whackiest.fallbackEditor`.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("usage: whack-editor <message-file>", file=sys.stderr)
        return 2
    if consume_approval(args[0]):
        return 0
    editor = fallback_editor()
    return subprocess.call(["sh", "-c", f'{editor} "$@"', "whack-editor", *args])


if __name__ == "__main__":
    sys.exit(editor_main())
