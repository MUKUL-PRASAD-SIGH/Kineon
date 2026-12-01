"""`whack replay <repo> --since N`: run the classifier over past commits and compare with the human label.

The classifier never sees the commit message (it would leak the label); it gets only the diff, exactly
as it would have at commit time. The label comes from a hand-made CSV (`commit,label[,subject]`), else from
the prefix the author used: a wHACKiest prefix, or a conventional-commit type (`feat` -> whack, ...).
Per commit the prediction is the dominant category of the decision, with the verdict (DOMINANT, MIXED,
UNKNOWN) recorded so the split rate can be reported.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Union

from .collector import collect_commit
from .config import DEFAULT_PREFIXES, Config
from .decision import Decision, analyze
from .gitutil import run_git
from .repo_context import ImportIndex

CATEGORIES = tuple(DEFAULT_PREFIXES)
CONVENTIONAL = {
    "feat": "whack", "feature": "whack", "add": "whack", "fix": "unbreak", "bug": "unbreak", "hotfix": "unbreak",
    "docs": "scribble", "doc": "scribble", "test": "checkpoint", "tests": "checkpoint", "perf": "tune",
    "refactor": "blueprint", "chore": "blueprint", "build": "blueprint", "ci": "blueprint", "style": "polish",
    "ui": "polish", "ml": "brainwave", "model": "brainwave", "experiment": "experiment", "spike": "experiment",
    "poc": "experiment", "wip": "experiment",
}


def label_from_subject(subject: str) -> Optional[str]:
    """The category the author's own prefix names, or None."""
    m = re.match(r"^([A-Za-z]+)(?:\([^)]*\))?!?:\s", subject)
    if not m:
        return None
    word = m.group(1).lower()
    return word if word in DEFAULT_PREFIXES else CONVENTIONAL.get(word)


def load_labels(path: Union[str, Path]) -> Dict[str, str]:
    """`commit,label` CSV -> {full hash: label}. Unknown labels are rejected."""
    labels: Dict[str, str] = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            label = row["label"].strip()
            if label not in DEFAULT_PREFIXES:
                raise ValueError(f"{path}: unknown label {label!r} for {row['commit']}")
            labels[row["commit"].strip()] = label
    return labels


@dataclass
class CommitResult:
    commit: str
    subject: str
    label: Optional[str]
    predicted: Optional[str]
    verdict: str
    shares: Dict[str, float] = field(default_factory=dict)
    signals: List[str] = field(default_factory=list)  # for misses: what fired for the biggest file
    files: int = 0

    @property
    def correct(self) -> Optional[bool]:
        return None if self.label is None or self.predicted is None else self.label == self.predicted


@dataclass
class Report:
    results: List[CommitResult]

    @property
    def scored(self) -> List[CommitResult]:
        return [r for r in self.results if r.label is not None]

    @property
    def accuracy(self) -> float:
        scored = self.scored
        return sum(1 for r in scored if r.correct) / len(scored) if scored else 0.0

    def confusion(self) -> Dict[str, Dict[str, int]]:
        matrix: Dict[str, Dict[str, int]] = {c: {p: 0 for p in CATEGORIES} for c in CATEGORIES}
        for r in self.scored:
            if r.predicted:
                matrix[r.label][r.predicted] += 1
        return matrix

    @property
    def misses(self) -> List[CommitResult]:
        return [r for r in self.scored if not r.correct]

    def verdict_counts(self) -> Dict[str, int]:
        counts = {"DOMINANT": 0, "MIXED": 0, "UNKNOWN": 0}
        for r in self.results:
            counts[r.verdict] = counts.get(r.verdict, 0) + 1
        return counts

    @property
    def split_rate(self) -> float:
        return self.verdict_counts()["MIXED"] / len(self.results) if self.results else 0.0

    def worst_pair(self):
        """The most frequent (label, predicted) confusion, or None."""
        pairs: Dict[tuple, int] = {}
        for r in self.misses:
            if r.predicted:
                pairs[(r.label, r.predicted)] = pairs.get((r.label, r.predicted), 0) + 1
        return max(pairs.items(), key=lambda kv: kv[1]) if pairs else None

    def to_dict(self) -> dict:
        return {
            "commits": len(self.results), "labelled": len(self.scored), "accuracy": round(self.accuracy, 4),
            "verdicts": self.verdict_counts(), "split_rate": round(self.split_rate, 4),
            "confusion": self.confusion(),
            "misses": [{"commit": r.commit[:10], "subject": r.subject, "label": r.label, "predicted": r.predicted,
                        "verdict": r.verdict, "signals": r.signals} for r in self.misses],
        }

    def format(self, show_misses: int = 25) -> str:
        scored = self.scored
        lines = [f"Replayed {len(self.results)} commit(s); {len(scored)} with a label."]
        lines.append(f"Accuracy: {self.accuracy * 100:.1f}% ({sum(1 for r in scored if r.correct)}/{len(scored)})")
        v = self.verdict_counts()
        lines.append(f"Verdicts: DOMINANT {v['DOMINANT']}, MIXED {v['MIXED']} (split rate {self.split_rate * 100:.1f}%), UNKNOWN {v['UNKNOWN']}")
        used = [c for c in CATEGORIES if any(r.label == c or r.predicted == c for r in scored)]
        if used:
            lines += ["", "Confusion matrix (rows: label, columns: predicted)", " " * 12 + " ".join(f"{c[:6]:>6}" for c in used)]
            matrix = self.confusion()
            for c in used:
                lines.append(f"{c:<12}" + " ".join(f"{matrix[c][p]:>6}" for p in used))
        worst = self.worst_pair()
        if worst:
            lines.append(f"\nMost confused: {worst[0][0]} predicted as {worst[0][1]} ({worst[1]}x)")
        if self.misses:
            lines.append(f"\nMisses ({len(self.misses)}):")
            for r in self.misses[:show_misses]:
                lines.append(f"  {r.commit[:8]} {r.subject[:56]!r}: label {r.label}, predicted {r.predicted} [{r.verdict}]")
                lines += [f"      {s}" for s in r.signals[:3]]
        return "\n".join(lines)


def predicted_category(decision: Decision) -> Optional[str]:
    if decision.groups:
        top = max(decision.groups, key=lambda g: g.share)
        return top.category
    return None


def replay_commit(cwd, rev: str, cfg: Config, label: Optional[str] = None, resolver_for: Optional[Callable] = None) -> CommitResult:
    full = run_git(["rev-parse", rev], cwd).decode().strip()
    subject = run_git(["log", "-1", "--format=%s", full], cwd).decode().strip()
    changes = collect_commit(cwd, full)
    if not changes:
        return CommitResult(full, subject, label, None, "UNKNOWN")
    decision = analyze(changes, cfg, branch=None, module_known=ImportIndex(cwd, f"{full}^"),
                       resolver=resolver_for(changes) if resolver_for else None)
    predicted = predicted_category(decision)
    if predicted is None and decision.verdicts:  # UNKNOWN: use the best guess of the biggest file
        biggest = max(zip(changes, decision.verdicts), key=lambda cv: cv[0].changed_lines)[1]
        predicted = biggest.score.leader if biggest.score else None
    signals: List[str] = []
    if label is not None and predicted != label and decision.verdicts:
        biggest_change, biggest = max(zip(changes, decision.verdicts), key=lambda cv: cv[0].changed_lines)
        signals.append(f"{biggest_change.path}: " + (f"{biggest.rule} {biggest.reason}" if biggest.source == "override" else
                                                      "; ".join(biggest.score.explain()[:4]) if biggest.score else ""))
    return CommitResult(full, subject, label, predicted, decision.verdict, dict(decision.shares), signals, len(changes))


def replay(
    cwd: Union[str, Path],
    since: int = 50,
    labels: Optional[Dict[str, str]] = None,
    cfg: Optional[Config] = None,
    only_labelled: bool = False,
    resolver_for: Optional[Callable] = None,
) -> Report:
    """Classify the last `since` non-merge commits (or every labelled commit present, with `labels`)."""
    cfg = cfg or Config()
    if labels and only_labelled:
        # commits missing from this clone (shallow, or another repository) are skipped
        revs = [h for h in labels if run_git(["rev-parse", "--verify", "--quiet", f"{h}^{{commit}}"], cwd, check=False).strip()]
    else:
        out = run_git(["log", "--no-merges", f"-n{since}", "--format=%H"], cwd).decode().split()
        revs = out
    results = []
    for rev in revs:
        label = (labels or {}).get(rev)
        if label is None:
            subject = run_git(["log", "-1", "--format=%s", rev], cwd).decode().strip()
            label = label_from_subject(subject) if not labels else None
        results.append(replay_commit(cwd, rev, cfg, label, resolver_for))
    return Report(results)


def report_json(report: Report) -> str:
    return json.dumps(report.to_dict(), indent=2, sort_keys=True)
