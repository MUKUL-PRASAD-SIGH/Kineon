"""Hard-override rules H1-H9: deterministic categories that need no scoring.

Rules are checked in precedence order and the first match wins:

    H1 docs  H2 tests  H3 experiments dir  H4 lockfiles/generated  H5 pure rename
    H6 model binaries  (H7 secrets: a flag, not a category)  H8 visual assets  H9 frontend code

Docs and tests come first, so `Button.test.tsx` is `checkpoint` and `docs/logo.svg`
is `scribble`. H1 and H2 also exist at commit level (`commit_override`): when every
staged file is docs (or tests) the whole commit is one clean group.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
from typing import Dict, Optional, Sequence, Tuple

from .collector import StagedChange
from .config import (
    DOC_DIRS, DOC_EXTENSIONS, DOC_STEMS, EXPERIMENT_DIRS, FRONTEND_DIRS, FRONTEND_EXTENSIONS,
    MODEL_EXTENSIONS, SCRIPT_EXTENSIONS, TEST_DIRS, TEST_FILE_GLOBS, VISUAL_EXTENSIONS, Config,
)
from .safety import is_generated, scan_secrets


@dataclass(frozen=True)
class OverrideMatch:
    rule: str  # "H1" ... "H9"
    category: str
    weight: Optional[float] = None  # set for locked files (H4); Phase 4 uses it as w
    reason: str = ""


@dataclass
class OverrideContext:
    cfg: Config = field(default_factory=Config)
    secret_paths: Dict[str, Tuple[str, ...]] = field(default_factory=dict)  # H7

    @classmethod
    def build(cls, changes: Sequence[StagedChange], cfg: Optional[Config] = None) -> "OverrideContext":
        cfg = cfg or Config()
        return cls(cfg=cfg, secret_paths=scan_secrets(changes, cfg))

    @property
    def h7(self) -> bool:
        """H7: secrets were found, so block the LLM call, warn and ask to continue."""
        return bool(self.secret_paths)


# --------------------------------------------------------------------------- path predicates


def _parts(path: str) -> Tuple[str, ...]:
    return tuple(p.lower() for p in PurePosixPath(path).parts)


def _name(path: str) -> str:
    return PurePosixPath(path).name.lower()


def _ext(path: str) -> str:
    return PurePosixPath(path).suffix.lstrip(".").lower()


def _has_dir(path: str, dirs: Sequence[str]) -> bool:
    """True if any directory segment (or consecutive pair like `src/hooks`) is listed."""
    segs = _parts(path)[:-1]
    for d in dirs:
        want = tuple(d.split("/"))
        n = len(want)
        if any(segs[i : i + n] == want for i in range(len(segs) - n + 1)):
            return True
    return False


def is_docs(path: str) -> bool:
    name = _name(path)
    stem = re.split(r"[.]", name, maxsplit=1)[0]
    return _ext(path) in DOC_EXTENSIONS or stem in DOC_STEMS or _has_dir(path, DOC_DIRS)


def is_test(path: str) -> bool:
    name = PurePosixPath(path).name
    return _has_dir(path, TEST_DIRS) or any(fnmatchcase(name, g) for g in TEST_FILE_GLOBS)


def is_experiment(path: str) -> bool:
    return _has_dir(path, EXPERIMENT_DIRS)


def is_model_binary(path: str) -> bool:
    return _ext(path) in MODEL_EXTENSIONS


def is_visual_asset(path: str) -> bool:
    name = _name(path)
    return _ext(path) in VISUAL_EXTENSIONS or name.endswith(".lottie.json")


def is_frontend_code(path: str) -> bool:
    ext = _ext(path)
    if ext in FRONTEND_EXTENSIONS:
        return True
    return ext in SCRIPT_EXTENSIONS and _has_dir(path, FRONTEND_DIRS)


# --------------------------------------------------------------------------- the rules


def match_override(change: StagedChange, context: Optional[OverrideContext] = None) -> Optional[OverrideMatch]:
    """The first hard override that applies to this file, or None."""
    ctx = context or OverrideContext()
    cfg, path = ctx.cfg, change.path

    if is_docs(path):
        return OverrideMatch("H1", "scribble", reason="documentation file")
    if is_test(path):
        return OverrideMatch("H2", "checkpoint", reason="test file")
    if is_experiment(path):
        return OverrideMatch("H3", "experiment", reason="under an experiments/prototype directory")
    if is_generated(path):
        return OverrideMatch("H4", "blueprint", cfg.locked_weight, "lockfile or generated file")
    if (
        change.status == "R"
        and change.similarity is not None
        and change.similarity >= cfg.rename_similarity_min
    ):
        return OverrideMatch("H5", "blueprint", reason=f"rename, {change.similarity}% similar")
    if is_model_binary(path):
        return OverrideMatch("H6", "brainwave", reason="model binary")
    # H7 (secrets) is a flag on the context, not a category.
    if is_visual_asset(path):
        return OverrideMatch("H8", "polish", reason="visual asset")
    if is_frontend_code(path):
        component = _ext(path) in ("tsx", "jsx", "vue", "svelte", "astro") or _ext(path) in SCRIPT_EXTENSIONS
        if change.status == "A" and cfg.frontend_new_files_as == "whack" and component:
            return OverrideMatch("H9", "whack", reason="new frontend component (frontend_new_files_as: whack)")
        return OverrideMatch("H9", "polish", reason="frontend code")
    return None


def apply_overrides(change: StagedChange, context: Optional[OverrideContext] = None) -> Optional[str]:
    """The category fixed by a hard override, or None when the file needs scoring."""
    match = match_override(change, context)
    return match.category if match else None


def override_weight(change: StagedChange, context: Optional[OverrideContext] = None) -> Optional[float]:
    """The fixed aggregation weight for locked files (H4), else None."""
    match = match_override(change, context)
    return match.weight if match else None


def commit_override(
    changes: Sequence[StagedChange], context: Optional[OverrideContext] = None
) -> Optional[OverrideMatch]:
    """H1/H2 at commit level: every staged file is docs, or every staged file is a test."""
    if not changes:
        return None
    if all(is_docs(c.path) for c in changes):
        return OverrideMatch("H1", "scribble", reason="every staged file is documentation")
    if all(is_test(c.path) for c in changes):
        return OverrideMatch("H2", "checkpoint", reason="every staged file is a test")
    return None
