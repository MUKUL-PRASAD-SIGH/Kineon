"""Aggregation and decision (Phase 4): per-file verdicts -> DOMINANT, MIXED or UNKNOWN.

Weights, not points, drive the shares: a file weighs `w = 1 + log2(1 + changed_lines)`
(locked files such as lockfiles weigh a fixed 2.0), a category's total is the sum of its
files' weights, and its share is its total over all totals. The log keeps one huge file
from drowning a small but real fix: a 1000-line file and a 20-line fix come out 67% / 33%.

    top share >= share_dominant ........... DOMINANT: one commit, minor categories mentioned
    otherwise, non-noise categories ....... one group each; two or more groups is MIXED
    noise ................................. under share_mixed AND at most noise_max_lines
                                            changed lines: folded into the dominant group
    no file has a verdict ................. UNKNOWN (Phase 8 asks Gemini, then the user)

Groups are ordered by commit dependency (`group_order`). A file always belongs to one
category; splitting a file by hunk is out of scope for v1.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .collector import StagedChange
from .config import Config
from .overrides import OverrideContext
from .scoring import FileVerdict, ScoringContext, classify_file

DOMINANT, MIXED, UNKNOWN = "DOMINANT", "MIXED", "UNKNOWN"


@dataclass
class Group:
    category: str
    files: List[str]  # paths, in staging order
    weight: float = 0.0
    lines: int = 0  # changed lines
    share: float = 0.0  # of the whole commit, 0..1
    folded: List[str] = field(default_factory=list)  # noise files folded in from other categories
    guessed: List[str] = field(default_factory=list)  # uncertain files placed here by best guess
    minor: Dict[str, List[str]] = field(default_factory=dict)  # category -> files mentioned in comments


@dataclass
class Decision:
    verdict: str
    groups: List[Group]  # ordered by commit dependency
    shares: Dict[str, float]  # category -> share 0..1 (only categories with files)
    totals: Dict[str, float]  # category -> summed weight
    lines: Dict[str, int]  # category -> changed lines
    files: Dict[str, List[str]]  # category -> paths
    unresolved: List[str] = field(default_factory=list)  # paths with no verdict
    secret_paths: Dict[str, tuple] = field(default_factory=dict)  # H7, from the override context
    verdicts: List[FileVerdict] = field(default_factory=list)  # per file, in staging order

    @property
    def dominant_category(self) -> Optional[str]:
        return max(self.shares, key=self.shares.get) if self.shares else None

    @property
    def h7(self) -> bool:
        return bool(self.secret_paths)

    def breakdown(self) -> List[str]:
        """Share table lines, biggest first, for the message comment block and the UI."""
        order = sorted(self.shares, key=lambda c: -self.shares[c])
        return [
            f"{c:<11}{self.shares[c] * 100:5.1f}%  {len(self.files[c])} file(s), {self.lines[c]} line(s)"
            for c in order
        ]


def file_weight(change: StagedChange, verdict: FileVerdict, cfg: Config) -> float:
    """Weight of one file in the aggregation. Locked files (H4) use their fixed weight."""
    if verdict.weight is not None:
        return verdict.weight
    n = change.changed_lines
    return 1 + (math.sqrt(n) if cfg.weight_formula == "sqrt" else math.log2(1 + n))


def decide(
    changes: Sequence[StagedChange],
    verdicts: Sequence[FileVerdict],
    cfg: Optional[Config] = None,
    secret_paths: Optional[Dict[str, tuple]] = None,
) -> Decision:
    """Turn per-file verdicts into a verdict and commit groups."""
    cfg = cfg or Config()
    pairs = list(zip(changes, verdicts))

    totals: Dict[str, float] = {}
    lines: Dict[str, int] = {}
    files: Dict[str, List[str]] = {}
    for change, verdict in pairs:
        if verdict.category is None:
            continue
        c = verdict.category
        totals[c] = totals.get(c, 0.0) + file_weight(change, verdict, cfg)
        lines[c] = lines.get(c, 0) + change.changed_lines
        files.setdefault(c, []).append(change.path)
    unresolved = [ch.path for ch, v in pairs if v.category is None]

    whole = sum(totals.values())
    shares = {c: t / whole for c, t in totals.items()} if whole else {}
    base = dict(shares=shares, totals=totals, lines=lines, files=files,
                unresolved=unresolved, secret_paths=dict(secret_paths or {}), verdicts=list(verdicts))
    if not shares:
        return Decision(UNKNOWN, [], **base)

    top = max(shares, key=lambda c: (shares[c], -cfg.group_order.index(c)))
    if shares[top] >= cfg.share_dominant:
        group = _make_group(top, files, totals, lines, shares)
        group.minor = {c: files[c] for c in files if c != top}
        group.files = [ch.path for ch, v in pairs if v.category is not None]  # staging order
        _place_unresolved([group], pairs, cfg)
        return Decision(DOMINANT, [group], **base)

    noise = {c for c in shares if shares[c] < cfg.share_mixed and lines[c] <= cfg.noise_max_lines}
    kept = [c for c in shares if c not in noise]
    if top in noise:  # cannot happen with sane thresholds, but never drop the leader
        noise.discard(top)
        kept.append(top)
    groups = {c: _make_group(c, files, totals, lines, shares) for c in kept}
    for c in sorted(noise):  # fold noise into the dominant group
        host = groups[top]
        host.files += files[c]
        host.folded += files[c]
        host.weight += totals[c]
        host.lines += lines[c]
    ordered = sorted(groups.values(), key=lambda g: cfg.group_order.index(g.category))
    ordered = _fold_small_groups(ordered, cfg)
    position = {ch.path: i for i, ch in enumerate(changes)}
    for g in ordered:  # keep staging order inside each group
        g.files.sort(key=position.__getitem__)
    _place_unresolved(ordered, pairs, cfg)
    return Decision(MIXED if len(ordered) > 1 else DOMINANT, ordered, **base)


def _make_group(category, files, totals, lines, shares) -> Group:
    return Group(category, list(files[category]), totals[category], lines[category], shares[category])


def _fold_small_groups(groups: List[Group], cfg: Config) -> List[Group]:
    """`min_group_lines`: merge groups that are too small into their heavier neighbour."""
    if cfg.min_group_lines <= 0:
        return groups
    groups = list(groups)
    while len(groups) > 1:
        small = [g for g in groups if g.lines < cfg.min_group_lines]
        if not small:
            break
        g = min(small, key=lambda x: x.weight)
        i = groups.index(g)
        neighbours = [groups[j] for j in (i - 1, i + 1) if 0 <= j < len(groups)]
        host = max(neighbours, key=lambda x: x.weight)
        host.files += g.files
        host.folded += g.files
        host.weight += g.weight
        host.lines += g.lines
        host.share += g.share
        groups.remove(g)
    return groups


def _place_unresolved(groups: List[Group], pairs, cfg: Config) -> None:
    """Uncertain files carry no share; put each in its best-guess group, else the heaviest."""
    heaviest = max(groups, key=lambda g: g.weight)
    by_category = {g.category: g for g in groups}
    for change, verdict in pairs:
        if verdict.category is not None:
            continue
        guess = verdict.score.leader if verdict.score else None
        host = by_category.get(guess, heaviest)
        host.files.append(change.path)
        host.guessed.append(change.path)


def analyze(
    changes: Sequence[StagedChange],
    cfg: Optional[Config] = None,
    branch: Optional[str] = None,
    roles: Optional[Dict[str, str]] = None,
    module_known=None,
    resolver=None,
) -> Decision:
    """The whole pipeline: overrides, scoring, optional LLM tie-break (`resolver`), aggregation."""
    cfg = cfg or Config()
    overrides = OverrideContext.build(changes, cfg)
    scoring = ScoringContext(cfg=cfg, branch=branch, roles=roles or {}, staged=list(changes), module_known=module_known)
    verdicts = [classify_file(c, overrides, scoring) for c in changes]
    if resolver is not None:
        verdicts = resolver(list(changes), verdicts)
    return decide(changes, verdicts, cfg, overrides.secret_paths)
