"""Safety filters: secret redaction, the never-send list and diff trimming for the LLM.

Nothing here talks to the network. Anything that may leave the machine must pass
through `trim_for_llm`, which redacts and excludes sensitive files first.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import PurePosixPath
from typing import Dict, List, Sequence, Tuple

from .collector import StagedChange
from .config import (
    BINARY_EXTENSIONS, GENERATED_DIRS, GENERATED_GLOBS, LOCKFILE_NAMES,
    NEVER_SEND_DIRS, NEVER_SEND_GLOBS, Config,
)

# --------------------------------------------------------------------------- file lists


def _name_and_dirs(path: str) -> Tuple[str, List[str]]:
    p = PurePosixPath(path)
    return p.name, list(p.parts[:-1])


def is_lockfile(path: str) -> bool:
    return _name_and_dirs(path)[0] in LOCKFILE_NAMES


def is_generated(path: str) -> bool:
    """Lockfiles and generated output (H4 in Phase 2 uses the same definition)."""
    name, dirs = _name_and_dirs(path)
    return (
        name in LOCKFILE_NAMES
        or any(fnmatch(name, g) for g in GENERATED_GLOBS)
        or any(d in GENERATED_DIRS for d in dirs)
    )


def has_binary_extension(path: str) -> bool:
    return PurePosixPath(path).suffix.lstrip(".").lower() in BINARY_EXTENSIONS


def is_never_send(path: str, is_binary: bool = False) -> bool:
    """True for files whose content must never be sent to an LLM."""
    name, dirs = _name_and_dirs(path)
    return (
        is_binary
        or has_binary_extension(path)
        or is_generated(path)
        or any(d in NEVER_SEND_DIRS for d in dirs)
        or any(fnmatch(name, g) for g in NEVER_SEND_GLOBS)
    )


# --------------------------------------------------------------------------- redaction

_KEY_BLOCK = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----"
)
_KEY_HEADER = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----")
_URL_CREDS = re.compile(r"(\b[a-zA-Z][a-zA-Z0-9+.\-]*://[^\s:/@\"']+:)([^\s@/\"']+)(@)")
_KNOWN_TOKENS = [
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("sk- API key", re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{16,}")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("Slack token", re.compile(r"\bxox[bpas]-[A-Za-z0-9\-]{10,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}")),
]
_ASSIGNMENT = re.compile(
    r"""(?ix)
    (?P<key>[\w.\-]*(?:password|passwd|secret|token|api[_\-]?key|apikey|private[_\-]?key|access[_\-]?key)[\w.\-]*)
    (?P<sep>["']?\s*[:=]\s*)
    (?:
        (?P<q>["'])(?P<qval>[^"'\s]{6,})(?P=q)
      | (?P<uval>(?=[A-Za-z0-9+/=_\-]*\d)[A-Za-z0-9+/=_\-]{12,})
    )
    """
)
# '=' is excluded so `KEY=value` is judged on the value alone.
_TOKENISH = re.compile(r"(?<![A-Za-z0-9+/_\-])(?<!base64,)[A-Za-z0-9+/_\-]{32,}(?![A-Za-z0-9+/_\-])")


@dataclass(frozen=True)
class Redaction:
    text: str
    found: bool  # drives hard override H7
    kinds: Tuple[str, ...] = ()  # what was found, never the secret itself


def shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    counts: Dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = len(s)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def _looks_random(token: str, cfg: Config) -> bool:
    if token.count("/") >= 2:  # a path or URL, not a key
        return False
    pairs = list(zip(token, token[1:]))
    if sum(ord(b) - ord(a) == 1 for a, b in pairs) > 0.3 * len(pairs):  # "abcdef..." alphabets
        return False
    return (
        len(token) >= cfg.secret_min_len
        and any(c.islower() for c in token)
        and any(c.isupper() for c in token)
        and any(c.isdigit() for c in token)
        and shannon_entropy(token) >= cfg.secret_min_entropy
    )


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def redact(text: str, cfg: Config = None) -> Redaction:
    """Replace secrets in `text` with the redaction marker."""
    cfg = cfg or Config()
    mark = cfg.redaction_marker
    kinds: List[str] = []

    def sub(pattern, repl, kind):
        nonlocal text
        new = pattern.sub(repl, text)
        if new != text:  # a callback may decline to change a match
            kinds.append(kind)
            text = new

    sub(_KEY_BLOCK, mark, "private key")
    sub(_KEY_HEADER, mark, "private key")
    sub(_URL_CREDS, lambda m: m.group(1) + mark + m.group(3), "password in URL")
    for kind, pattern in _KNOWN_TOKENS:
        sub(pattern, mark, kind)

    def assignment(m: "re.Match[str]") -> str:
        value = m.group("qval") or m.group("uval")
        if "://" in value or value[0] in "${<%" or mark in value:
            return m.group(0)  # a URL, template or already-redacted value
        if _squash(value) == _squash(m.group("key")):
            return m.group(0)  # a wire name such as patientSecret = "patient_secret"
        q = m.group("q") or ""
        return f"{m.group('key')}{m.group('sep')}{q}{mark}{q}"

    sub(_ASSIGNMENT, assignment, "credential assignment")
    sub(_TOKENISH, lambda m: mark if _looks_random(m.group(0), cfg) else m.group(0),
        "high-entropy string")
    return Redaction(text=text, found=bool(kinds), kinds=tuple(dict.fromkeys(kinds)))


def scan_secrets(changes: Sequence[StagedChange], cfg: Config = None) -> Dict[str, Tuple[str, ...]]:
    """{path: kinds} for every staged text file whose diff contains a secret.

    Lockfiles and generated files are skipped (their integrity hashes look like
    secrets and they are never sent anywhere). `.env`, `*.pem` and `*.key` files
    are scanned: committing those is worth a warning.
    """
    found: Dict[str, Tuple[str, ...]] = {}
    for c in changes:
        if c.is_binary or is_generated(c.path):
            continue
        result = redact(c.added_text, cfg)
        if result.found:
            found[c.path] = result.kinds
    return found


# --------------------------------------------------------------------------- trimming


def split_hunks(patch: str) -> List[str]:
    """Split a hunks-only patch into one string per '@@' hunk."""
    hunks: List[List[str]] = []
    for line in patch.split("\n"):
        if line.startswith("@@"):
            hunks.append([line])
        elif hunks:
            hunks[-1].append(line)
    return ["\n".join(h) for h in hunks]


def _changed(hunk: str) -> int:
    return sum(1 for ln in hunk.split("\n")[1:] if ln[:1] in ("+", "-"))


def _header(c: StagedChange) -> str:
    if c.status == "R":
        return f"### {c.old_path} -> {c.path} (renamed {c.similarity}%)"
    return f"### {c.path} ({c.status})"


def trim_for_llm(changes: Sequence[StagedChange], cfg: Config = None) -> str:
    """Redacted, size-limited diff text that is safe to send to an LLM.

    Excludes the never-send list, redacts secrets, keeps 1 line of context
    (the collector's `--unified=1`), includes the largest hunks first and
    summarises what did not fit as `+N more lines in <file>`. The result never
    exceeds `cfg.diff_max_chars`.
    """
    cfg = cfg or Config()
    limit = cfg.diff_max_chars
    files = [c for c in changes if not is_never_send(c.path, c.is_binary)]

    headers = [redact(_header(c), cfg).text for c in files]
    hunks = [split_hunks(redact(c.patch, cfg).text) for c in files]
    summary_reserve = sum(len(f"+999999 more lines in {c.path}") + 1 for c in files)
    budget = limit - sum(len(h) + 1 for h in headers) - summary_reserve

    # largest hunks first
    order = sorted(
        ((fi, hi) for fi, hs in enumerate(hunks) for hi in range(len(hs))),
        key=lambda k: -len(hunks[k[0]][k[1]]),
    )
    kept: Dict[Tuple[int, int], str] = {}
    omitted = [0] * len(files)
    for fi, hi in order:
        text = hunks[fi][hi]
        if len(text) + 1 <= budget:
            kept[(fi, hi)] = text
            budget -= len(text) + 1
        elif not kept and budget > 0 and len(text) + 1 > limit:
            # a single hunk larger than the whole allowance: keep its head
            lines, used, head = text.split("\n"), 0, []
            for ln in lines:
                if used + len(ln) + 1 > budget:
                    break
                head.append(ln)
                used += len(ln) + 1
            if len(head) > 1:
                kept[(fi, hi)] = "\n".join(head)
                budget -= used
                omitted[fi] += _changed(text) - _changed(kept[(fi, hi)])
            else:
                omitted[fi] += _changed(text)
        else:
            omitted[fi] += _changed(text)

    out: List[str] = []
    for fi, c in enumerate(files):
        out.append(headers[fi])
        out.extend(kept[(fi, hi)] for hi in range(len(hunks[fi])) if (fi, hi) in kept)
        if omitted[fi]:
            out.append(f"+{omitted[fi]} more lines in {c.path}")
    result = "\n".join(out)
    if len(result) > limit:  # pathological: thousands of files
        result = result[: limit - 20].rstrip() + "\n[diff truncated]"
    return result
