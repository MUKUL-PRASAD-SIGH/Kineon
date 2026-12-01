"""Rule-based commit messages and the commit-msg validator (Phase 5).

Format: `<prefix>: <description>`, where the description is `<verb> <what>` built from the
group's new public symbols, or its file or directory name (`whack: add export csv`,
`scribble: update readme`, `checkpoint: add tests for auth`).
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Dict, List, Optional, Sequence

from .collector import StagedChange
from .config import Config
from .overrides import is_test
from .safety import is_lockfile
from .scoring import extract_symbols

# --------------------------------------------------------------------------- generation

# verb for edits / verb for files that are all new
VERBS: Dict[str, tuple] = {
    "whack": ("add", "add"),
    "unbreak": ("resolve", "resolve"),
    "polish": ("improve", "add"),
    "brainwave": ("update", "add"),
    "experiment": ("try", "try"),
    "blueprint": ("refactor", "add"),
    "scribble": ("update", "add"),
    "tune": ("optimize", "optimize"),
    "checkpoint": ("test", "add tests for"),
}
EXAMPLES: Dict[str, str] = {
    "whack": "whack: add google login",
    "unbreak": "unbreak: resolve API timeout issue",
    "polish": "polish: improve dashboard layout",
    "brainwave": "brainwave: implement prediction pipeline",
    "experiment": "experiment: try graph embeddings",
    "blueprint": "blueprint: split auth into modules",
    "scribble": "scribble: update installation guide",
    "tune": "tune: cache baseline lookups",
    "checkpoint": "checkpoint: add tests for export",
}
_TEST_AFFIX = re.compile(r"^(test_|tests_)|(_test|_tests|\.test|\.spec|test|tests)$", re.I)
_SKIP_DIRS = {"src", "app", "lib", "backend", "frontend", "core", "main", "java", "kotlin", "kotlin+java", "sources", "tests", "test"}
_FRIENDLY = {"readme": "readme", "changelog": "changelog", "license": "license", "contributing": "contributing guide",
             "dockerfile": "docker build", "makefile": "makefile"}


def humanize(name: str) -> str:
    """`export_csv` -> `export csv`, `AuthRoutes` -> `auth routes`."""
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    name = re.sub(r"[_\-.]+", " ", name)
    return re.sub(r"\s+", " ", name).strip().lower()


def _stem(path: str) -> str:
    p = PurePosixPath(path)
    name = p.name
    if is_lockfile(path):
        return "dependencies"
    stem = name.split(".")[0] if name.startswith(("README", "CHANGELOG", "LICENSE")) else p.stem
    friendly = _FRIENDLY.get(stem.lower())
    if friendly:
        return friendly
    stripped = _TEST_AFFIX.sub("", stem).strip("_-. ")
    return humanize(stripped or stem)


def _common_dir(paths: Sequence[str]) -> Optional[str]:
    parts = [PurePosixPath(p).parts[:-1] for p in paths]
    if not parts or not all(parts):
        return None
    common = []
    for level in zip(*parts):
        if len(set(level)) != 1:
            break
        common.append(level[0])
    # prefer the deepest informative directory name
    for name in reversed(common):
        if name.lower() not in _SKIP_DIRS and not name.startswith("."):
            return humanize(name)
    return None


def describe_object(changes: Sequence[StagedChange]) -> str:
    """What the commit is about: a new symbol, a file, or a directory."""
    if not changes:
        return "project"
    ranked = sorted(changes, key=lambda c: -c.changed_lines)
    if all(is_test(c.path) for c in changes):
        # tests are best described by what they test (the file names), not by their helper functions
        stems = list(dict.fromkeys(_stem(c.path) for c in ranked))
        if len(stems) <= 2:
            return " and ".join(stems)
        return f"{stems[0]}, {stems[1]} and {len(stems) - 2} more"
    symbols: List[str] = []
    for c in ranked:
        if c.is_binary or not c.added_text:
            continue
        symbols += sorted(extract_symbols(c.added_text) - extract_symbols(c.removed_text))
    symbols = [s for s in symbols if not s.lower().startswith("test")]
    if symbols:
        return humanize(symbols[0])
    if len(changes) == 1:
        return _stem(changes[0].path)
    paths = [c.path for c in changes]
    directory = _common_dir(paths)
    if directory:
        return directory
    stems = Counter(_stem(p) for p in paths)
    top, n = stems.most_common(1)[0]
    return top if n > 1 else _stem(ranked[0].path)


def suggest_message(category: str, changes: Sequence[StagedChange], cfg: Optional[Config] = None) -> str:
    """A rule-based `<prefix>: <verb> <what>` message, at most `subject_max_len` characters."""
    cfg = cfg or Config()
    edit_verb, new_verb = VERBS[category]
    all_new = bool(changes) and all(c.status == "A" for c in changes)
    verb = new_verb if all_new else edit_verb
    obj = describe_object(changes)
    if category == "unbreak" and not obj.endswith(("issue", "bug")):
        obj += " issue"
    msg = f"{category}: {verb} {obj}"
    limit = cfg.subject_max_len
    if len(msg) > limit:
        msg = msg[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return msg


# --------------------------------------------------------------------------- validation


@dataclass
class Validation:
    ok: bool
    errors: List[str] = field(default_factory=list)
    subject: str = ""


def first_line(message: str) -> str:
    """First non-empty, non-comment line (git strips `#` lines)."""
    for line in message.splitlines():
        if line.strip() and not line.startswith("#"):
            return line.rstrip()
    return ""


def prefix_regex(cfg: Config) -> "re.Pattern[str]":
    return re.compile(r"^(" + "|".join(cfg.prefixes) + r"): .+")


def validate_message(message: str, cfg: Optional[Config] = None) -> Validation:
    """Check `<prefix>: <description>` plus the length and wording rules."""
    cfg = cfg or Config()
    subject = first_line(message)
    errors: List[str] = []
    if not subject:
        return Validation(False, ["the message is empty"], subject)
    if not prefix_regex(cfg).match(subject):
        head = subject.split(":", 1)[0].strip() if ":" in subject else ""
        if head in cfg.prefixes:
            errors.append("write a description after the prefix: '<prefix>: <description>' (note the space after the colon)")
        elif head.lower() in cfg.prefixes:
            errors.append(f"the prefix must be lower case: '{head.lower()}'")
        else:
            errors.append("it must start with one of the nine prefixes followed by ': '")
        return Validation(False, errors, subject)
    description = subject.split(": ", 1)[1].strip()
    if len(subject) > cfg.subject_max_len:
        errors.append(f"the first line is {len(subject)} characters; the limit is {cfg.subject_max_len}")
    if len(description) < cfg.description_min_len:
        errors.append(f"the description needs at least {cfg.description_min_len} characters")
    if description.endswith("."):
        errors.append("the description must not end with a period")
    if description.strip(" .!?").lower() in cfg.banned_words:
        errors.append(f"'{description}' says nothing; describe what changed")
    return Validation(not errors, errors, subject)


def prefix_help(cfg: Optional[Config] = None) -> str:
    """The nine prefixes with one-line meanings and an example, for failure output."""
    cfg = cfg or Config()
    width = max(len(p) for p in cfg.prefixes)
    lines = ["Valid prefixes:"]
    lines += [f"  {p:<{width}}  {meaning}" for p, meaning in cfg.prefixes.items()]
    lines += ["", "Format:   <prefix>: <description>   (first line at most "
              f"{cfg.subject_max_len} characters, no trailing period)", "Example:  whack: add google login"]
    return "\n".join(lines)


def format_failure(validation: Validation, cfg: Optional[Config] = None) -> str:
    cfg = cfg or Config()
    out = ["wHACKiest: commit message rejected."]
    if validation.subject:
        out.append(f"  first line: {validation.subject!r}")
    out += [f"  - {e}" for e in validation.errors]
    out += ["", prefix_help(cfg), "", "Commit again with a valid message (or set WHACKIEST_SKIP=1 to bypass once)."]
    return "\n".join(out)
