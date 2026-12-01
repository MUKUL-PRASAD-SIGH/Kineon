"""Per-file scoring engine (Phase 3).

For files that no hard override fixes, `score()` gives every category points from
five kinds of evidence, and `FileScore` says who won:

    path/extension   +10 strong, +5 medium (best match per category)
    diff keywords    +2 per distinct hit on ADDED lines only, max +6 per category
    structure        refactor shape, new symbols, small edits, comment-only changes, ...
    branch hint      `fix/...`, `feature/...` (alone never enough)
    role hint        from the project profile (Phase 9 fills `ScoringContext.roles`)

Verdict: the top category wins only if it has at least `score_min` points and leads the
runner-up by at least `score_lead`; otherwise the file is *uncertain*. whack/unbreak/tune
are easy to confuse, so when they are within `disambiguation_margin` points of each other
the kind of evidence decides: repairs -> unbreak, new capability -> whack, faster with
the same output -> tune. `leader` is always filled (ties follow `tie_break_order`) so an
uncertain file still has a best guess for fallbacks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Dict, List, Mapping, Optional, Sequence, Set

from .collector import StagedChange
from .config import DEFAULT_PREFIXES, ROLE_CATEGORY, Config
from .overrides import OverrideContext, match_override
from .signals import (
    BRANCH_HINTS, CODE_EXTENSIONS, COMMENT_START, KEYWORDS, PATH_SIGNALS, PRIVATE_LINE,
    SYMBOL_PATTERNS,
)

CATEGORIES = tuple(DEFAULT_PREFIXES)
TRIO = ("unbreak", "whack", "tune")  # the easily confused categories
_MAX_TEXT = 200_000  # keyword scanning stops here; keeps huge diffs cheap

_CONDITION = re.compile(r"^\s*(if|elif|else\s+if|while|guard)\b|\bif\s*\(")


@dataclass
class Signal:
    category: str
    points: int
    kind: str  # path | keyword | structure | branch | role
    label: str
    tag: Optional[str] = None  # fixes | capability | speed

    def __str__(self) -> str:
        return f"{self.category} {self.points:+d}: {self.label}"


@dataclass
class ScoringContext:
    cfg: Config = field(default_factory=Config)
    branch: Optional[str] = None
    # Project profile (Phase 9): directory prefix -> role, e.g. {"data_science": "ml"}.
    roles: Mapping[str, str] = field(default_factory=dict)


@dataclass
class FileScore:
    path: str
    points: Dict[str, int]
    signals: List[Signal]
    ranking: List[str]  # all nine, best first; equal scores follow tie_break_order
    category: Optional[str]  # the verdict; None means uncertain
    resolved_by: Optional[str] = None  # "disambiguation" when whack/unbreak/tune was settled by evidence
    features: Dict[str, object] = field(default_factory=dict)

    @property
    def uncertain(self) -> bool:
        return self.category is None

    @property
    def leader(self) -> str:
        """Best guess even when uncertain (ties broken by priority)."""
        return self.ranking[0]

    @property
    def lead(self) -> int:
        return self.points[self.ranking[0]] - self.points[self.ranking[1]]

    def explain(self, category: Optional[str] = None) -> List[str]:
        """The signals that fired, for one category or (default) all of them."""
        return [str(s) for s in self.signals if category in (None, s.category)]


# --------------------------------------------------------------------------- features


def extract_symbols(text: str) -> Set[str]:
    """Public symbol names defined on these lines (private ones are skipped)."""
    names: Set[str] = set()
    for line in text.split("\n"):
        if PRIVATE_LINE.search(line):
            continue
        for pat in SYMBOL_PATTERNS:
            for m in pat.finditer(line):
                if not m.group(1).startswith("_"):
                    names.add(m.group(1))
    return names


def comment_line_count(lines: Sequence[str]) -> int:
    """How many non-blank lines are comments or docstring content."""
    count, in_doc = 0, False
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        quotes = line.count('"""') + line.count("'''")
        if in_doc or quotes:
            count += 1
            if quotes % 2 == 1:
                in_doc = not in_doc
        elif COMMENT_START.match(raw):
            count += 1
    return count


def _nonblank(text: str) -> List[str]:
    return [ln for ln in text.split("\n") if ln.strip()]


def _ext(path: str) -> str:
    return PurePosixPath(path).suffix.lstrip(".").lower()


# --------------------------------------------------------------------------- scoring


def score(change: StagedChange, context: Optional[ScoringContext] = None) -> FileScore:
    """Score one file in all nine categories."""
    ctx = context or ScoringContext()
    cfg = ctx.cfg
    signals: List[Signal] = []
    features: Dict[str, object] = {}

    # 1. path / extension: only the strongest match per category counts
    best: Dict[str, Signal] = {}
    lowered = change.path.lower()
    for ps in PATH_SIGNALS:
        if ps.pattern.search(lowered):
            pts = cfg.points_path_strong if ps.strength == "strong" else cfg.points_path_medium
            if ps.category not in best or pts > best[ps.category].points:
                best[ps.category] = Signal(ps.category, pts, "path", ps.label)
    signals.extend(best.values())

    added = change.added_text[:_MAX_TEXT]
    removed = change.removed_text[:_MAX_TEXT]
    text_available = not change.is_binary and (added or removed)

    # 2. keywords on added lines only: +2 per distinct hit, capped per category
    keyword_hits: Dict[str, int] = {}
    if added:
        for kw in KEYWORDS:
            if keyword_hits.get(kw.category, 0) * cfg.points_keyword >= cfg.points_keyword_cap:
                continue
            if kw.pattern.search(added):
                keyword_hits[kw.category] = keyword_hits.get(kw.category, 0) + 1
                signals.append(Signal(kw.category, cfg.points_keyword, "keyword", kw.label, kw.tag))

    # 3. structure
    if text_available or change.status in ("D", "R"):
        _structural(change, added, removed, cfg, signals, features)

    # 4. branch-name hint
    branch = (ctx.branch or "").strip()
    if branch:
        for pattern, category in BRANCH_HINTS:
            if pattern.search(branch):
                signals.append(Signal(category, cfg.points_branch_hint, "branch", f"branch '{branch}'"))
                break

    # 5. project-profile role hint (never a hard override; `backend` gives nothing)
    role = _role_for_path(change.path, ctx.roles)
    if role in ROLE_CATEGORY:
        signals.append(Signal(ROLE_CATEGORY[role], cfg.points_role_hint, "role", f"directory role '{role}'"))

    points = {c: 0 for c in CATEGORIES}
    for s in signals:
        points[s.category] += s.points

    ranking = sorted(CATEGORIES, key=lambda c: (-points[c], cfg.tie_break_order.index(c)))
    category, resolved_by = _verdict(points, ranking, signals, cfg)
    return FileScore(change.path, points, signals, ranking, category, resolved_by, features)


def _structural(change, added, removed, cfg, signals, features) -> None:
    n_add, n_rem = change.lines_added, change.lines_removed
    added_syms, removed_syms = extract_symbols(added), extract_symbols(removed)
    new_syms = sorted(added_syms - removed_syms)
    features.update(new_public_symbols=new_syms, lines_added=n_add, lines_removed=n_rem)
    strong, weak = cfg.points_structural, cfg.points_structural_weak

    def add(category, pts, label, tag=None):
        signals.append(Signal(category, pts, "structure", label, tag))

    if change.status == "D":
        add("blueprint", strong, "file deleted")
        return
    if change.status == "R":
        add("blueprint", weak, "file renamed or moved")

    # comment-only change: documentation hiding in a code file
    changed_lines = _nonblank(added) + _nonblank(removed)
    if changed_lines:
        comments = comment_line_count(_nonblank(added)) + comment_line_count(_nonblank(removed))
        features["comment_ratio"] = comments / len(changed_lines)
        if comments and comments / len(changed_lines) >= cfg.comment_only_ratio:
            add("scribble", cfg.points_comment_only, "only comments and docstrings changed")
            return  # nothing else about this edit is behavioural

    # adds new public symbols while removing little: a new capability
    removal_ok = n_rem <= cfg.new_symbol_removal_ratio * max(n_add, 1)
    if new_syms and removal_ok:
        add("whack", strong, f"new public symbols ({', '.join(new_syms[:3])})", "capability")
    if change.status == "A" and _ext(change.path) in CODE_EXTENSIONS and n_add:
        add("whack", strong, "new source file", "capability")

    # refactor shape: adds and deletes balanced, nothing new exposed
    big = min(n_add, n_rem) >= cfg.refactor_min_lines
    balanced = big and abs(n_add - n_rem) <= cfg.refactor_balance * max(n_add, n_rem)
    features["refactor_shape"] = bool(balanced and not new_syms)
    if balanced and not new_syms:
        add("blueprint", cfg.points_refactor, "refactor shape: adds and deletes balanced, no new symbols")
    if change.status == "M" and n_rem >= 3 and n_add == 0:
        add("blueprint", weak, "removes code and adds nothing")

    # small edits that change existing code in place look like fixes
    small = 1 <= n_add and 1 <= n_rem and n_add + n_rem <= cfg.small_diff_max_lines
    if change.status == "M" and small and not new_syms:
        add("unbreak", weak, "small in-place edit")  # too weak to count as evidence
    if _CONDITION.search(added) and _CONDITION.search(removed) and n_add and n_rem and not new_syms:
        add("unbreak", weak, "a condition was changed", "fixes")

    # optimisation shape: speed keywords while replacing existing code
    if n_rem and not new_syms and any(s.tag == "speed" for s in signals):
        add("tune", weak, "optimisation edit: replaces existing code, adds no new symbols", "speed")


def _role_for_path(path: str, roles: Mapping[str, str]) -> Optional[str]:
    """Role of the longest directory prefix of `path` found in `roles`."""
    parts = PurePosixPath(path).parts[:-1]
    for n in range(len(parts), 0, -1):
        prefix = "/".join(parts[:n])
        for key in (prefix, prefix + "/"):
            if key in roles:
                return roles[key]
    return None


def _verdict(points, ranking, signals, cfg):
    top, second = ranking[0], ranking[1]
    if points[top] < cfg.score_min:
        return None, None
    if points[top] - points[second] >= cfg.score_lead:
        return top, None
    contenders = [c for c in ranking if points[top] - points[c] < cfg.disambiguation_margin]
    if all(c in TRIO for c in contenders):
        tags = {s.tag for s in signals if s.tag}
        evidence = {"unbreak": "fixes" in tags, "whack": "capability" in tags, "tune": "speed" in tags}
        for c in cfg.tie_break_order:  # unbreak > whack > ... > tune
            if c in contenders and evidence[c]:
                return c, "disambiguation"
    return None, None


# --------------------------------------------------------------------------- glue


@dataclass
class FileVerdict:
    path: str
    category: Optional[str]  # None = uncertain
    source: str  # "override" | "score"
    rule: Optional[str] = None  # H1..H9 when source == "override"
    weight: Optional[float] = None  # fixed weight for locked files
    score: Optional[FileScore] = None


def classify_file(
    change: StagedChange,
    overrides: Optional[OverrideContext] = None,
    scoring: Optional[ScoringContext] = None,
) -> FileVerdict:
    """Hard override if one applies, otherwise the scored verdict."""
    match = match_override(change, overrides)
    if match:
        return FileVerdict(change.path, match.category, "override", match.rule, match.weight)
    result = score(change, scoring)
    return FileVerdict(change.path, result.category, "score", score=result)
