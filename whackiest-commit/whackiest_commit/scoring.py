"""Per-file scoring engine (Phase 3), following docs/design.md Step 4.

For files no hard override fixes, `score()` gives all nine categories points from:

    path/extension    +10 strong, +5 medium (best match per category)
    diff keywords     +2 per distinct hit on ADDED lines only, max +6 per category
    rule sets         the named signals of whack, unbreak and tune (and a few of the others)
    structure         refactor shape, new file, small edit, comment-only change
    branch name       fix/ (unbreak +3), experiment/ (+3), feature/ or feat/ (whack +2)
    role hint         from the project profile (Phase 9 fills `ScoringContext.roles`)

Where the design lists the same row twice (unbreak branch, small diff, new file under
src/, additions 3:1, migrations) it fires ONCE. Rows of different kinds stack on purpose,
for example the keyword `cache` (+2) and "caching added" (+4). The commit message is never
used: it does not exist at pre-commit time, and using it would leak the label when replaying
history. Only the branch name is.

Verdict: the top category wins only with at least `score_min` points and a lead of at least
`score_lead`; otherwise the file is *uncertain*. whack/unbreak/tune within
`disambiguation_margin` points are settled by evidence (repairs -> unbreak, new capability ->
whack, faster with the same output -> tune). `leader` is always filled, ties following
`tie_break_order`, so an uncertain file still has a best guess for fallbacks.
"""

from __future__ import annotations

import difflib
import re
import sys
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Set

from .collector import StagedChange
from .config import DEFAULT_PREFIXES, ROLE_CATEGORY, Config
from .overrides import OverrideContext, is_test, match_override
from .signals import (
    ASYNC, BATCHING, BUNDLE, CACHE, CLI, COMPARATORS, COMMENT_START, DB, ENV_CONFIG,
    EXPERIMENT_BRANCH, FEATURE_BRANCH, FIX_BRANCH, FOR_LOOP, GUARD, ISSUE_REF, KEYWORDS,
    LOOKUP, MANIFEST, MIGRATION_CREATE, MIGRATION_INDEX, MIGRATION_PATH, ML_LIBRARIES, NEW_FILE_DIRS,
    PATH_SIGNALS, PERF_TEXT, PRIVATE_LINE, REGRESSION_TEST, ROUTE, SYMBOL_PATTERNS, TRY_EXCEPT,
)

CATEGORIES = tuple(DEFAULT_PREFIXES)
TRIO = ("unbreak", "whack", "tune")  # the easily confused categories
_MAX_TEXT = 200_000  # scanning stops here; keeps huge diffs cheap
_TOKEN = re.compile(r"\w+|[<>=!]=?=?|[+\-*/%]")


@dataclass
class Signal:
    category: str
    points: int
    kind: str  # path | keyword | rule | structure | branch | role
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
    # Every staged change of the commit, for cross-file signals (a test staged alongside).
    staged: Sequence[StagedChange] = ()
    # module name, path of the importing file -> did any other file already import it?
    # None disables the "new dependency" signal (see repo_context.ImportIndex).
    module_known: Optional[Callable[[str, str], bool]] = None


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


# --------------------------------------------------------------------------- helpers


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


_PY_FROM = re.compile(r"^\s*from\s+([A-Za-z_]\w*)[\w.]*\s+import\b")
_PY_IMPORT = re.compile(r"^\s*import\s+([\w.]+(?:\s+as\s+\w+)?(?:\s*,\s*[\w.]+(?:\s+as\s+\w+)?)*)\s*(?:#.*)?$")
_JS_SPEC = re.compile(r"""(?:\bfrom\s+|\brequire\(\s*|^\s*import\s+)['"]([^'"]+)['"]""")


def imported_modules(text: str) -> Set[str]:
    """Top-level module names imported on these lines (Python and JS/TS); relative imports are skipped."""
    mods: Set[str] = set()
    for line in text.split("\n"):
        if (m := _PY_FROM.match(line)):
            mods.add(m.group(1))
        elif (m := _PY_IMPORT.match(line)):
            for part in m.group(1).split(","):
                mods.add(part.strip().split()[0].split(".")[0])
        else:
            for m in _JS_SPEC.finditer(line):
                spec = m.group(1)
                if spec[0] in "./":
                    continue
                parts = spec.split("/")
                mods.add("/".join(parts[:2]) if spec.startswith("@") else parts[0])
    return mods


def _nonblank(text: str) -> List[str]:
    return [ln for ln in text.split("\n") if ln.strip()]


def _ext(path: str) -> str:
    return PurePosixPath(path).suffix.lstrip(".").lower()


def boundary_changed(removed: Sequence[str], added: Sequence[str]) -> bool:
    """A comparison operator, a +/-1 or a constant changed between a removed and an added line."""
    added_tokens = [_TOKEN.findall(a[:300]) for a in added]
    for r in removed:
        rt = _TOKEN.findall(r[:300])
        for at in added_tokens:
            if rt == at or abs(len(rt) - len(at)) > 3:
                continue
            m = difflib.SequenceMatcher(None, rt, at, autojunk=False)
            if m.real_quick_ratio() < 0.6 or m.quick_ratio() < 0.6:
                continue  # too different to be the same line with a tweaked boundary
            for tag, i1, i2, j1, j2 in m.get_opcodes():
                if tag == "equal":
                    continue
                old, new = rt[i1:i2], at[j1:j2]
                if len(old) == len(new) == 1 and old[0] in COMPARATORS and new[0] in COMPARATORS:
                    return True
                if len(old) == len(new) == 1 and old[0].isdigit() and new[0].isdigit():
                    return True  # changed constant
                if tag == "insert" and new in (["+", "1"], ["-", "1"]):
                    return True
                if tag == "delete" and old in (["+", "1"], ["-", "1"]):
                    return True
    return False


def near_identical_replacement(removed: Sequence[str], added: Sequence[str], threshold: float) -> bool:
    """Most removed lines come back as near-identical (not equal) added lines: a modification."""
    removed = [r.strip() for r in removed if r.strip()]
    added = [a.strip() for a in added if a.strip()]
    if not removed or not added:
        return False
    hits = 0
    for r in removed:
        for a in added[:60]:
            if a == r:
                continue
            m = difflib.SequenceMatcher(None, r[:300], a[:300], autojunk=False)
            # cheap upper bounds first: most pairs are rejected without the expensive ratio()
            if m.real_quick_ratio() >= threshold and m.quick_ratio() >= threshold and m.ratio() >= threshold:
                hits += 1
                break
    return hits >= max(1, len(removed) / 2)


# --------------------------------------------------------------------------- scoring


class _Facts:
    def __init__(self, change: StagedChange, ctx: "ScoringContext"):
        self.change, self.ctx, self.cfg = change, ctx, ctx.cfg
        self.path = change.path
        self.lower = change.path.lower()
        self.added_text = change.added_text[:_MAX_TEXT]
        self.removed_text = change.removed_text[:_MAX_TEXT]
        self.added = _nonblank(self.added_text)
        self.removed = _nonblank(self.removed_text)
        self.n_add, self.n_rem = change.lines_added, change.lines_removed
        self.existed = change.status in ("M", "R", "D")
        self.new_symbols = sorted(extract_symbols(self.added_text) - extract_symbols(self.removed_text))
        self.has_text = not change.is_binary and bool(self.added_text or self.removed_text)
        changed = self.added + self.removed
        comments = comment_line_count(self.added) + comment_line_count(self.removed) if changed else 0
        self.comment_ratio = comments / len(changed) if changed else 0.0
        self.comment_only = bool(comments) and self.comment_ratio >= self.cfg.comment_only_ratio
        self.signals: List[Signal] = []
        self.features: Dict[str, object] = {
            "new_public_symbols": self.new_symbols, "lines_added": self.n_add, "lines_removed": self.n_rem,
        }

    def pts(self, key: str) -> int:
        return self.cfg.signal_points[key]

    def add(self, category: str, points: int, kind: str, label: str, tag: Optional[str] = None) -> None:
        self.signals.append(Signal(category, points, kind, label, tag))

    def rule(self, key: str, label: str, tag: Optional[str] = None, kind: str = "rule") -> None:
        category = key.split(".")[0]
        self.add(category, self.pts(key), kind, label, tag)


def score(change: StagedChange, context: Optional[ScoringContext] = None) -> FileScore:
    """Score one file in all nine categories."""
    ctx = context or ScoringContext()
    f = _Facts(change, ctx)
    _path_signals(f)
    _keyword_signals(f)
    if f.has_text or change.status in ("D", "R", "A"):
        _whack_rules(f)
        _unbreak_rules(f)
        _tune_rules(f)
        _other_rules(f)
    _branch_signals(f)
    _role_signal(f)

    points = {c: 0 for c in CATEGORIES}
    for s in f.signals:
        points[s.category] += s.points
    cfg = ctx.cfg
    ranking = sorted(CATEGORIES, key=lambda c: (-points[c], cfg.tie_break_order.index(c)))
    category, resolved_by = _verdict(points, ranking, f.signals, cfg)
    return FileScore(change.path, points, f.signals, ranking, category, resolved_by, f.features)


def _path_signals(f: _Facts) -> None:
    cfg, best = f.cfg, {}
    for ps in PATH_SIGNALS:
        if ps.pattern.search(f.lower):
            pts = cfg.points_path_strong if ps.strength == "strong" else cfg.points_path_medium
            if ps.category not in best or pts > best[ps.category].points:
                best[ps.category] = Signal(ps.category, pts, "path", ps.label)
    # experiment directories are strong (Step 4); file names are medium
    from .overrides import is_experiment

    if is_experiment(f.path):
        best["experiment"] = Signal("experiment", cfg.points_path_strong, "path", "experiment directory")
    # manifests: an ML library added => brainwave (+5); otherwise a dependency change is blueprint (extension)
    if MANIFEST.search(f.lower):
        if ML_LIBRARIES.search(f.added_text):
            f.rule("brainwave.ml_dependency", "manifest gains an ML library", kind="path")
        else:
            best.setdefault("blueprint", Signal("blueprint", cfg.points_path_medium, "path", "dependency manifest (extension)"))
    f.signals.extend(best.values())


def _keyword_signals(f: _Facts) -> None:
    cfg, hits = f.cfg, {}
    if not f.added_text:
        return
    for kw in KEYWORDS:
        if hits.get(kw.category, 0) * cfg.points_keyword >= cfg.points_keyword_cap:
            continue
        if kw.pattern.search(f.added_text):
            hits[kw.category] = hits.get(kw.category, 0) + 1
            f.add(kw.category, cfg.points_keyword, "keyword", kw.label, kw.tag)


def _whack_rules(f: _Facts) -> None:
    c = f.change
    is_new = c.status == "A"
    parts = PurePosixPath(f.lower).parts[:-1]
    if is_new and any(d in NEW_FILE_DIRS for d in parts):
        f.rule("whack.new_file_dir", "new file under src/ app/ lib/ routes/ api/ ...", "capability")
    if is_new and f.n_add and not f.n_rem:
        f.rule("whack.new_file", "new file, nothing deleted", "capability", kind="structure")
    if ROUTE.search(f.added_text):
        f.rule("whack.route", "new route/endpoint", "capability")
    if f.new_symbols:
        pts = min(f.pts("whack.symbol") * len(f.new_symbols), f.pts("whack.symbol_cap"))
        f.add("whack", pts, "rule", f"new public symbols ({', '.join(f.new_symbols[:3])})", "capability")
    if CLI.search(f.added_text):
        f.rule("whack.cli", "new CLI command or flag", "capability")
    if MIGRATION_PATH.search(f.lower) and MIGRATION_CREATE.search(f.added_text):
        f.rule("whack.migration", "migration creates a table or column", "capability")
    if ENV_CONFIG.search(f.added_text) and not ENV_CONFIG.search(f.removed_text):
        f.rule("whack.env_config", "new environment variable or config option", "capability")
    if (f.existed and f.n_add >= f.cfg.additions_ratio_min_lines and f.n_add >= f.cfg.additions_ratio * max(f.n_rem, 1)):
        f.rule("whack.additions_ratio", "additions outnumber deletions 3:1 in an existing file")
    if ctx_known := f.ctx.module_known:
        new_mods = [m for m in sorted(imported_modules(f.added_text) - imported_modules(f.removed_text))
                    if m not in getattr(sys, "stdlib_module_names", ()) and not ctx_known(m, f.path)]
        if new_mods:
            f.rule("whack.new_dependency", f"new dependency ({', '.join(new_mods[:3])})", "capability")


def _unbreak_rules(f: _Facts) -> None:
    c, cfg = f.change, f.cfg
    if ISSUE_REF.search(f.added_text):
        f.rule("unbreak.issue_ref", "references an issue (fixes #123)", "fixes")
    no_new_files = not any(s.status == "A" for s in f.ctx.staged)
    # Refinement of the design: a small diff only reads as a fix when it modifies something
    # (removes at least one line); a bare one-line addition to a manifest is not a bug fix.
    # ...and a comment-only edit is documentation, not a fix.
    modification = f.n_rem > 0 and not f.comment_only
    if (c.status == "M" and modification and 0 < f.n_add + f.n_rem < cfg.unbreak_small_diff_lines
            and not f.new_symbols and no_new_files):
        f.rule("unbreak.small_diff", "small diff in an existing file, nothing new")
    if f.existed and modification and 0 < f.n_add + f.n_rem < cfg.unbreak_small_edit_lines:
        f.rule("unbreak.small_edit", "under 10 lines changed in an existing file", kind="structure")
    if GUARD.search(f.added_text) and (
        len(GUARD.findall(f.added_text)) > len(GUARD.findall(f.removed_text)) or (".get(" in f.added_text and "[" in f.removed_text)
    ):
        f.rule("unbreak.guard", "new guard clause", "fixes")
    if len(TRY_EXCEPT.findall(f.added_text)) > len(TRY_EXCEPT.findall(f.removed_text)):
        f.rule("unbreak.try_except", "new or widened error handling", "fixes")
    if f.removed and f.added and boundary_changed(f.removed[:60], f.added[:60]):
        f.rule("unbreak.boundary", "changed comparison, boundary or constant", "fixes")
    if near_identical_replacement(f.removed[:60], f.added[:60], cfg.near_identical_ratio):
        f.rule("unbreak.near_identical", "removed lines replaced by near-identical lines (modification)")
    if not is_test(f.path) and any(
        is_test(s.path) and s.path != f.path and REGRESSION_TEST.search(s.added_text) for s in f.ctx.staged
    ):
        f.rule("unbreak.regression_test", "a staged test reproduces the error", "fixes")


def _tune_rules(f: _Facts) -> None:
    added = f.added_text
    if not f.has_text:
        return
    def more(pattern) -> bool:  # the pattern appears more often in what was added than in what was removed
        return len(pattern.findall(added)) > len(pattern.findall(f.removed_text))

    if more(CACHE):
        f.rule("tune.cache", "caching added", "speed")
    if more(DB):
        f.rule("tune.db", "database indexing/query optimisation", "speed")
    if more(BATCHING):
        f.rule("tune.batching", "batching, pagination, laziness or pooling", "speed")
    if f.existed and more(ASYNC):
        f.rule("tune.async", "async/parallel added to existing code", "speed")
    removed_loops = sum(1 for ln in f.removed if FOR_LOOP.search(ln))
    if removed_loops >= 2 and LOOKUP.search(added):
        f.rule("tune.loop_lookup", "nested loop replaced by a lookup", "speed")
    if PERF_TEXT.search(added):
        f.rule("tune.perf_text", "mentions perf/benchmark/profiling", "speed")
    if BUNDLE.search(added):
        f.rule("tune.bundle", "bundle-size work", "speed")
    if MIGRATION_PATH.search(f.lower) and MIGRATION_INDEX.search(added) and not MIGRATION_CREATE.search(added):
        f.rule("tune.index_migration", "migration that only adds an index", "speed")
    if _refactor_shape(f) and not f.new_symbols and f.existed:
        f.rule("tune.neutral", "behaviour-neutral: similar adds and deletes, no new symbols")


def _refactor_shape(f: _Facts) -> bool:
    cfg = f.cfg
    big = min(f.n_add, f.n_rem) >= cfg.refactor_min_lines
    return bool(big and abs(f.n_add - f.n_rem) <= cfg.refactor_balance * max(f.n_add, f.n_rem))


def _other_rules(f: _Facts) -> None:
    c = f.change
    if c.status == "D":
        f.rule("blueprint.deleted", "file deleted", kind="structure")
    if c.status == "R" and f.n_add + f.n_rem > 0:
        f.rule("blueprint.rename_edit", "file renamed with edits")
    if _refactor_shape(f) and not f.new_symbols:
        f.rule("blueprint.refactor_shape", "refactor shape: adds and deletes balanced, no new symbols", kind="structure")
    f.features["comment_ratio"] = f.comment_ratio
    if f.comment_only:
        f.rule("scribble.comment_only", "only comments and docstrings changed", kind="structure")


def _branch_signals(f: _Facts) -> None:
    branch = (f.ctx.branch or "").strip()
    if not branch:
        return
    if FIX_BRANCH.search(branch):
        f.rule("unbreak.branch", f"branch '{branch}'", kind="branch")
    if EXPERIMENT_BRANCH.search(branch):
        f.rule("experiment.branch", f"branch '{branch}'", kind="branch")
    if FEATURE_BRANCH.search(branch):
        f.rule("whack.text_hint", f"branch '{branch}'", kind="branch")


def _role_signal(f: _Facts) -> None:
    role = _role_for_path(f.path, f.ctx.roles)
    if role in ROLE_CATEGORY:
        f.add(ROLE_CATEGORY[role], f.cfg.points_role_hint, "role", f"directory role '{role}'")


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
    reason: str = ""  # why, for overrides


def classify_file(
    change: StagedChange,
    overrides: Optional[OverrideContext] = None,
    scoring: Optional[ScoringContext] = None,
) -> FileVerdict:
    """Hard override if one applies, otherwise the scored verdict."""
    match = match_override(change, overrides)
    if match:
        return FileVerdict(change.path, match.category, "override", match.rule, match.weight, reason=match.reason)
    result = score(change, scoring)
    return FileVerdict(change.path, result.category, "score", score=result)
