"""Prefixes, thresholds and defaults, overridable from `.whackiest.yaml`.

Every tunable number lives here so Phase 11 tuning needs no code change.
`.whackiest.yaml` is a flat mapping of field name to value; unknown keys and
wrongly typed values raise `ConfigError` so a typo never silently does nothing.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import yaml

CONFIG_FILENAME = ".whackiest.yaml"

# The nine prefixes are fixed; only their one-line meanings can be overridden.
DEFAULT_PREFIXES: Dict[str, str] = {
    "whack": "new features",
    "unbreak": "bug fixes",
    "polish": "UI/UX improvements",
    "brainwave": "AI/ML implementations",
    "experiment": "experiments and prototypes",
    "blueprint": "architecture and refactoring",
    "scribble": "documentation",
    "tune": "performance improvements",
    "checkpoint": "testing and validation",
}

# Shared pattern tables (used by the safety filters now, by overrides H4 in Phase 2).
LOCKFILE_NAMES = (
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock",
    "Cargo.lock", "go.sum", "Gemfile.lock", "composer.lock", "uv.lock",
)
GENERATED_GLOBS = ("*.min.js", "*.map")  # matched against the file name
GENERATED_DIRS = ("dist", "build")  # matched against any path segment
NEVER_SEND_GLOBS = (  # matched against the file name
    ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*",
    "secrets*", "credentials*",
)
NEVER_SEND_DIRS = ("node_modules",)
BINARY_EXTENSIONS = frozenset(
    "png jpg jpeg gif webp avif ico bmp tiff psd mp3 mp4 mov avi webm wav ogg flac "
    "woff woff2 ttf otf eot pdf zip gz tgz bz2 xz 7z rar jar war class so dylib dll exe "
    "o a pyc pt pth h5 onnx pkl pickle safetensors npy npz parquet sqlite sqlite3 db".split()
)


# Path tables for the hard overrides (Phase 2). Directories and extensions match
# case-insensitively; TEST_FILE_GLOBS match the file name case-sensitively (so
# `*Test.kt` does not catch `latest.kt`).
DOC_EXTENSIONS = ("md", "rst")
DOC_STEMS = ("readme", "changelog", "license", "licence", "contributing")  # README, README.txt, ...
DOC_DIRS = ("docs",)
TEST_DIRS = ("tests", "test", "__tests__", "spec", "specs", "androidtest")
TEST_FILE_GLOBS = (
    "test_*.py", "*_test.py", "conftest.py", "*_test.go", "*.test.*", "*.spec.*", "*_spec.rb",
    "*Test.kt", "*Tests.kt", "*Test.java", "*Tests.java", "*Test.swift", "*Tests.swift",
)
EXPERIMENT_DIRS = ("experiments", "prototype", "poc", "sandbox", "playground", "scratch", "spike")
MODEL_EXTENSIONS = ("pt", "pth", "h5", "onnx", "pkl", "safetensors")
VISUAL_EXTENSIONS = (
    "png", "jpg", "jpeg", "gif", "webp", "svg", "ico", "bmp", "avif",
    "woff", "woff2", "ttf", "otf", "eot", "mp4", "webm", "lottie",
)
FRONTEND_EXTENSIONS = (
    "css", "scss", "sass", "less", "styl", "html", "htm", "vue", "svelte", "jsx", "tsx",
    "astro", "hbs", "ejs", "pug", "jinja", "jinja2", "j2",
)
SCRIPT_EXTENSIONS = ("js", "ts", "mjs", "cjs", "mts", "cts")  # frontend only inside FRONTEND_DIRS
FRONTEND_DIRS = (  # a directory name, or a consecutive pair such as src/hooks
    "frontend", "client", "web", "ui", "public", "static", "assets", "templates",
    "components", "pages", "views", "styles", "src/hooks", "src/store",
)


# Project-profile role -> the category it hints at (Phase 9). `backend` is deliberately absent.
ROLE_CATEGORY = {
    "frontend": "polish", "ml": "brainwave", "tests": "checkpoint",
    "docs": "scribble", "infra": "blueprint", "experiments": "experiment",
}


# Points per named signal (docs/design.md). Keys are "<category>.<signal>".
DEFAULT_SIGNAL_POINTS: Dict[str, int] = {
    # whack
    "whack.new_file_dir": 5, "whack.route": 4, "whack.symbol": 3, "whack.symbol_cap": 6,
    "whack.cli": 4, "whack.migration": 5, "whack.env_config": 2, "whack.additions_ratio": 3,
    "whack.new_dependency": 2, "whack.text_hint": 2, "whack.new_file": 4,
    # unbreak
    "unbreak.branch": 3, "unbreak.issue_ref": 4, "unbreak.small_diff": 3, "unbreak.guard": 3,
    "unbreak.try_except": 3, "unbreak.boundary": 3, "unbreak.near_identical": 3,
    "unbreak.regression_test": 2, "unbreak.small_edit": 2,
    # tune
    "tune.cache": 4, "tune.db": 5, "tune.batching": 3, "tune.async": 3, "tune.loop_lookup": 4,
    "tune.perf_text": 3, "tune.bundle": 3, "tune.neutral": 2, "tune.index_migration": 5,
    # others
    "blueprint.refactor_shape": 4, "blueprint.rename_edit": 4, "blueprint.deleted": 4,
    "scribble.comment_only": 5, "experiment.branch": 3,
    "brainwave.ml_dependency": 5,
}


def _list(*items: str):
    return field(default_factory=lambda: list(items))


@dataclass
class Config:
    # --- commit message validator (Phase 5) ---
    prefixes: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_PREFIXES))
    subject_max_len: int = 72
    description_min_len: int = 3
    banned_words: List[str] = _list("update", "changes", "wip", "misc", "stuff", "fix")

    # --- hard overrides (Phase 2) ---
    # polish | whack. Phase 11: "whack" (new components count as features) scored better on both halves
    # of the labelled set (61.8% -> 66.2%); stylesheets and markup stay polish either way.
    frontend_new_files_as: str = "whack"
    locked_weight: float = 2.0  # weight of lockfiles/generated files (H4)
    rename_similarity_min: int = 90  # percent; H5

    # --- scoring (Phase 3, docs/design.md Step 4) ---
    score_min: int = 5  # winner needs at least this many points...
    score_lead: int = 2  # ...and this lead over the runner-up
    points_path_strong: int = 10
    points_path_medium: int = 5
    points_keyword: int = 2  # per distinct keyword hit, added lines only
    points_keyword_cap: int = 6  # max per category
    points_role_hint: int = 4  # project-profile role hint (Phase 9)
    refactor_balance: float = 0.30  # adds vs deletes within this fraction => refactor shape
    refactor_min_lines: int = 6  # ...but only when both sides have at least this many lines
    unbreak_small_diff_lines: int = 30  # "small diff" for unbreak (+3)
    unbreak_small_edit_lines: int = 10  # structural "under 10 lines, file existed" (+2)
    additions_ratio: float = 3.0  # additions outnumber deletions this many to 1 (whack)
    additions_ratio_min_lines: int = 5  # ...with at least this many added lines
    near_identical_ratio: float = 0.75  # similarity for "replaced by near-identical lines"
    comment_only_ratio: float = 1.0  # share of changed lines that must be comments
    disambiguation_margin: int = 2  # whack/unbreak/tune closer than this => disambiguate
    # Points of the named design signals; override single entries in .whackiest.yaml.
    signal_points: Dict[str, int] = field(default_factory=lambda: dict(DEFAULT_SIGNAL_POINTS))
    tie_break_order: List[str] = _list(
        "unbreak", "whack", "brainwave", "tune", "blueprint",
        "polish", "checkpoint", "experiment", "scribble",
    )

    # --- aggregation and decision (Phase 4) ---
    weight_formula: str = "log2"  # log2: 1 + log2(1 + lines); sqrt: 1 + sqrt(lines)
    share_dominant: float = 0.70  # top share at least this => DOMINANT
    share_mixed: float = 0.15  # two categories at least this => MIXED
    noise_max_lines: int = 5  # a sub-share_mixed category this small is noise
    min_group_lines: int = 0  # 0 = every non-noise group is its own commit
    group_order: List[str] = _list(
        "blueprint", "whack", "unbreak", "brainwave", "tune",
        "polish", "experiment", "checkpoint", "scribble",
    )

    # --- terminal review (Phase 6) ---
    review: str = "terminal"  # terminal: prompt in the terminal (aborts without one); off: never prompt

    # --- split flow (Phase 7) ---
    remote: str = "origin"
    protected_branches: List[str] = _list("main", "master")
    after_split: str = "stay"  # stay | return
    push_from_protected: bool = False  # push the split branch even if the original branch was protected

    # --- Gemini (Phase 8) ---
    # CONFIRM in Google AI Studio that this is the Flash model you want; `whack doctor` and setup.sh
    # check that it exists. Set it to "" to run rules-only.
    llm_model: str = "gemini-flash-latest"
    llm_timeout_s: float = 5.0
    llm_max_retries: int = 1  # one retry on HTTP 429/5xx, no more
    llm_min_confidence: float = 0.5  # Call A answers below this stay "uncertain"

    # --- safety filters and diff trimming (Phase 1) ---
    diff_max_chars: int = 12000
    redaction_marker: str = "[REDACTED]"
    secret_min_len: int = 32  # long random-looking strings at least this long
    secret_min_entropy: float = 4.2  # Shannon bits per character


_CHOICES = {
    "frontend_new_files_as": ("polish", "whack"),
    "after_split": ("stay", "return"),
    "weight_formula": ("log2", "sqrt"),
    "review": ("terminal", "off"),
}
_RANGES = {  # inclusive (low, high)
    "comment_only_ratio": (0.0, 1.0),
    "near_identical_ratio": (0.0, 1.0),
    "share_dominant": (0.0, 1.0),
    "share_mixed": (0.0, 1.0),
    "refactor_balance": (0.0, 1.0),
    "rename_similarity_min": (0, 100),
    "llm_min_confidence": (0.0, 1.0),
}


class ConfigError(ValueError):
    """`.whackiest.yaml` is unreadable or has an invalid entry."""


def _coerce(name: str, default: Any, value: Any) -> Any:
    if isinstance(default, bool):
        ok = isinstance(value, bool)
    elif isinstance(default, int):
        ok = isinstance(value, int) and not isinstance(value, bool)
    elif isinstance(default, float):
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        value = float(value) if ok else value
    elif isinstance(default, str):
        if isinstance(value, bool):  # YAML 1.1 reads an unquoted `off` / `on` as a boolean
            value = "on" if value else "off"
        ok = isinstance(value, str)
    elif isinstance(default, list):
        ok = isinstance(value, list) and all(isinstance(v, str) for v in value)
    else:  # pragma: no cover - every default above is handled
        ok = True
    if not ok:
        raise ConfigError(
            f"{CONFIG_FILENAME}: '{name}' must be {type(default).__name__}, got {value!r}"
        )
    if name in _CHOICES and value not in _CHOICES[name]:
        raise ConfigError(f"{CONFIG_FILENAME}: '{name}' must be one of {_CHOICES[name]}, got {value!r}")
    if name in _RANGES:
        lo, hi = _RANGES[name]
        if not lo <= value <= hi:
            raise ConfigError(f"{CONFIG_FILENAME}: '{name}' must be between {lo} and {hi}, got {value!r}")
    return value


def config_from_dict(data: Dict[str, Any]) -> Config:
    """Build a Config from defaults plus the overrides in `data`."""
    cfg = Config()
    known = {f.name for f in fields(Config)}
    for name, value in data.items():
        if name not in known:
            hint = difflib.get_close_matches(name, known, n=1)
            extra = f" (did you mean '{hint[0]}'?)" if hint else ""
            raise ConfigError(f"{CONFIG_FILENAME}: unknown setting '{name}'{extra}")
        if name == "signal_points":
            if not isinstance(value, dict) or not all(
                isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) for k, v in value.items()
            ):
                raise ConfigError(f"{CONFIG_FILENAME}: 'signal_points' must map signal name to an integer")
            bad = set(value) - set(DEFAULT_SIGNAL_POINTS)
            if bad:
                raise ConfigError(f"{CONFIG_FILENAME}: unknown signal(s) {sorted(bad)}")
            cfg.signal_points.update(value)
            continue
        if name == "prefixes":
            if not isinstance(value, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in value.items()
            ):
                raise ConfigError(f"{CONFIG_FILENAME}: 'prefixes' must map prefix to a description")
            bad = set(value) - set(DEFAULT_PREFIXES)
            if bad:
                raise ConfigError(
                    f"{CONFIG_FILENAME}: the nine prefixes are fixed; unknown prefix {sorted(bad)}. "
                    "You can only change their descriptions."
                )
            cfg.prefixes.update(value)
            continue
        setattr(cfg, name, _coerce(name, getattr(cfg, name), value))
    for name in ("tie_break_order", "group_order"):
        if sorted(getattr(cfg, name)) != sorted(DEFAULT_PREFIXES):
            raise ConfigError(f"{CONFIG_FILENAME}: '{name}' must list each of the nine prefixes exactly once")
    return cfg


def load_config(repo_root: Optional[Union[str, Path]] = None) -> Config:
    """Defaults, overridden by `<repo_root>/.whackiest.yaml` when it exists.

    With no `repo_root`, the current git repository's root is used (falling back
    to the current directory outside a repository).
    """
    if repo_root is None:
        from .gitutil import GitError, repo_root as find_root

        try:
            repo_root = find_root()
        except (GitError, OSError):
            repo_root = Path.cwd()
    path = Path(repo_root) / CONFIG_FILENAME
    if not path.is_file():
        return Config()
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"{CONFIG_FILENAME}: not valid YAML: {exc}") from exc
    if data is None:
        return Config()
    if not isinstance(data, dict):
        raise ConfigError(f"{CONFIG_FILENAME}: expected a mapping of setting to value")
    return config_from_dict(data)
