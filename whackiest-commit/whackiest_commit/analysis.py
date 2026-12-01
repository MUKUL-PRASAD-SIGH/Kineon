"""The analysis cache: what `pre-commit` computes and `prepare-commit-msg` reuses.

Stored at `<git-dir>/whackiest/analysis.json`, keyed by the index tree so a stale result
is never applied to a different set of staged changes.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Union

from .collector import StagedChange, collect
from .config import Config
from .decision import DOMINANT, MIXED, UNKNOWN, Decision, analyze
from .llm import LlmSession, load_api_key, make_session
from .safety import scan_secrets
from .scoring import FileVerdict
from .gitutil import GitError, git_dir, repo_root, run_git
from .profile import effective_roles
from .messages import suggest_message
from .repo_context import ImportIndex, current_branch

CACHE_VERSION = 1


@dataclass
class GroupInfo:
    category: str
    files: List[str]
    share: float
    weight: float
    lines: int
    message: str
    folded: List[str] = field(default_factory=list)
    guessed: List[str] = field(default_factory=list)
    minor: Dict[str, List[str]] = field(default_factory=dict)
    source: str = "rules"  # who wrote the message: "rules" or "Gemini"


@dataclass
class Analysis:
    tree: str
    branch: Optional[str]
    verdict: str  # DOMINANT | MIXED | UNKNOWN
    groups: List[GroupInfo]
    shares: Dict[str, float]
    breakdown: List[str]
    files: Dict[str, dict]  # path -> status, lines, category, source, rule, reason, signals
    unresolved: List[str] = field(default_factory=list)
    secrets: Dict[str, List[str]] = field(default_factory=dict)  # H7: path -> kinds
    guess: Optional[str] = None  # best-guess category when the verdict is UNKNOWN
    llm: str = "off"  # off | no-key | blocked-secrets | on
    version: int = CACHE_VERSION
    created: float = 0.0

    @property
    def primary(self) -> Optional[GroupInfo]:
        """The group the single suggested message is about: the largest share."""
        return max(self.groups, key=lambda g: g.share) if self.groups else None

    @property
    def message(self) -> str:
        g = self.primary
        return g.message if g else ""

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, sort_keys=True)

    @classmethod
    def from_dict(cls, data: dict) -> "Analysis":
        data = dict(data)
        data["groups"] = [GroupInfo(**g) for g in data["groups"]]
        return cls(**data)


def index_tree(cwd: Optional[Union[str, Path]] = None) -> str:
    """Hash of the current index; changes whenever the staged content changes."""
    try:
        return run_git(["write-tree"], cwd).decode().strip()
    except GitError:
        return ""


def cache_path(cwd: Optional[Union[str, Path]] = None) -> Path:
    return git_dir(cwd) / "whackiest" / "analysis.json"


def _file_info(change: StagedChange, verdict) -> dict:
    signals = []
    if verdict.score is not None:
        s = verdict.score
        top = sorted(s.signals, key=lambda x: -x.points)[:4]
        signals = [str(x) for x in top]
    return {
        "status": change.status, "old_path": change.old_path, "lines": change.changed_lines, "category": verdict.category,
        "leader": verdict.score.leader if verdict.score else verdict.category,
        "source": verdict.source, "rule": verdict.rule, "reason": verdict.reason, "signals": signals,
    }


def build_analysis(
    changes: List[StagedChange], decision: Decision, cfg: Config, tree: str = "", branch: Optional[str] = None,
    session: Optional[LlmSession] = None, llm: str = "off",
) -> Analysis:
    by_path = {c.path: c for c in changes}
    files = {c.path: _file_info(c, v) for c, v in zip(changes, decision.verdicts)}
    groups: List[GroupInfo] = []
    guess = None

    def write(category: str, members: List[StagedChange]):
        if session is not None:
            return session.message(category, members)
        return suggest_message(category, members, cfg), "rules"

    for g in decision.groups:
        members = [by_path[p] for p in g.files]
        message, source = write(g.category, members)
        groups.append(GroupInfo(g.category, list(g.files), g.share, g.weight, g.lines, message,
                                list(g.folded), list(g.guessed), {k: list(v) for k, v in g.minor.items()}, source))
    if decision.verdict == UNKNOWN and changes:
        heaviest = max(zip(changes, decision.verdicts), key=lambda cv: cv[0].changed_lines)
        guess = heaviest[1].score.leader if heaviest[1].score else "blueprint"
        message, source = write(guess, list(changes))
        groups = [GroupInfo(guess, [c.path for c in changes], 1.0, 0.0, sum(c.changed_lines for c in changes),
                            message, guessed=[c.path for c in changes], source=source)]
    return Analysis(
        tree=tree, branch=branch, verdict=decision.verdict, groups=groups, shares=dict(decision.shares),
        breakdown=decision.breakdown(), files=files, unresolved=list(decision.unresolved),
        secrets={k: list(v) for k, v in decision.secret_paths.items()}, guess=guess, llm=llm, created=time.time(),
    )


def llm_status(cfg: Config, secrets_found: bool, approved: bool) -> str:
    """off (disabled), no-key (rules only), blocked-secrets (H7, waiting for approval) or on."""
    if not cfg.llm_model:
        return "off"
    if not load_api_key():
        return "no-key"
    if secrets_found and not approved:
        return "blocked-secrets"
    return "on"


def make_resolver(session: LlmSession):
    """Call A as a resolver for `analyze`: uncertain files get a Gemini category if it is confident enough."""

    def resolve(changes: List[StagedChange], verdicts: List[FileVerdict]) -> List[FileVerdict]:
        uncertain = [(c, v) for c, v in zip(changes, verdicts) if v.category is None]
        if not uncertain:
            return verdicts
        candidates = {c.path: [(cat, v.score.points[cat]) for cat in v.score.ranking[:3] if v.score.points[cat] > 0]
                      for c, v in uncertain if v.score}
        answers = session.classify_uncertain([c for c, _ in uncertain], candidates)
        out = []
        for c, v in zip(changes, verdicts):
            hit = answers.get(c.path) if v.category is None else None
            if hit and hit[1] >= session.cfg.llm_min_confidence:
                out.append(FileVerdict(c.path, hit[0], "llm", reason=f"Gemini ({hit[1]:.0%} sure)", score=v.score))
            else:
                out.append(v)
        return out

    return resolve


def _profile_roles(cwd: Optional[Union[str, Path]]):
    """Directory roles from the project profile (saved file plus rules for new directories)."""
    try:
        return effective_roles(repo_root(cwd))
    except Exception:  # a broken profile must never break a commit
        return {}, None


def analyze_staged(
    cwd: Optional[Union[str, Path]] = None,
    cfg: Optional[Config] = None,
    llm_approved: bool = False,
    transport=None,
    profile_summary: str = "",
) -> Optional[Analysis]:
    """Collect, classify and decide for what is staged now. None when nothing is staged.

    With a Gemini key the uncertain files are tie-broken (Call A) and the messages written (Call B);
    without one, or when secrets were found and not approved, everything stays rule-based.
    """
    cfg = cfg or Config()
    changes = collect(cwd)
    if not changes:
        return None
    branch = current_branch(cwd)
    roles, profile = _profile_roles(cwd)
    if profile is not None and not profile_summary:
        profile_summary = profile.summary_text()
    secrets = scan_secrets(changes, cfg)
    status = llm_status(cfg, bool(secrets), llm_approved)
    session = (make_session(cfg, bool(secrets), llm_approved, profile_summary, branch, transport)
               if status == "on" else None)
    decision = analyze(changes, cfg, branch=branch, roles=roles, module_known=ImportIndex(cwd),
                       resolver=make_resolver(session) if session else None)
    return build_analysis(changes, decision, cfg, index_tree(cwd), branch, session, status)


def save_analysis(analysis: Analysis, cwd: Optional[Union[str, Path]] = None) -> Path:
    path = cache_path(cwd)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(analysis.to_json(), encoding="utf-8")
    tmp.replace(path)
    return path


def load_analysis(cwd: Optional[Union[str, Path]] = None, require_fresh: bool = True) -> Optional[Analysis]:
    """The cached analysis, or None if missing, unreadable, an old version or stale."""
    try:
        data = json.loads(cache_path(cwd).read_text(encoding="utf-8"))
        analysis = Analysis.from_dict(data)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if analysis.version != CACHE_VERSION:
        return None
    if require_fresh and analysis.tree != index_tree(cwd):
        return None
    return analysis


def comment_block(analysis: Analysis, source: str = "rules") -> str:
    """The `#` lines placed under the suggested message (git strips them on commit)."""
    out = [f"# wHACKiest Commit: message suggested from your staged changes ({source})."]
    out += [f"#   {line}" for line in analysis.breakdown]
    if analysis.verdict == MIXED:
        cats = ", ".join(g.category for g in analysis.groups)
        out += [f"# This commit mixes {len(analysis.groups)} kinds of change ({cats}).",
                "# Run `whack split` to commit them separately on a new branch."]
    elif analysis.verdict == DOMINANT and analysis.groups and analysis.groups[0].minor:
        minor = ", ".join(f"{c} ({len(f)} file(s))" for c, f in analysis.groups[0].minor.items())
        out.append(f"# Also touches: {minor}.")
    elif analysis.verdict == UNKNOWN:
        out.append(f"# Could not classify confidently; best guess is '{analysis.guess}'. Check the prefix.")
    out.append("# Why:")
    for path, info in list(analysis.files.items())[:8]:
        why = info["reason"] or "; ".join(s.split(": ", 1)[-1] for s in info["signals"][:3]) or "no strong signal"
        out.append(f"#   {path} -> {info['category'] or 'uncertain'}: {why}")
    if len(analysis.files) > 8:
        out.append(f"#   ... and {len(analysis.files) - 8} more file(s)")
    if analysis.secrets:
        out.append("# WARNING: possible secrets in " + ", ".join(sorted(analysis.secrets)) + ". Nothing is sent to an LLM.")
    return "\n".join(out)
