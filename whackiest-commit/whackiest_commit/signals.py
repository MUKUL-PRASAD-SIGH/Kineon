"""Signal tables for the scoring engine (Phase 3), transcribed from docs/design.md.

Data only: what to look for. Point values live in `config.py` (`DEFAULT_SIGNAL_POINTS`,
`points_path_*`, `points_keyword*`), so tuning needs no code change here.

Every entry carries an evidence `tag` used to disambiguate whack/unbreak/tune:
    fixes       evidence of repairing wrong behaviour       (-> unbreak)
    capability  evidence of adding something new            (-> whack)
    speed       evidence of making existing code faster     (-> tune)

Entries marked "extension" are not in the design (it is web-centric); they cover the
Swift/Kotlin/Gradle projects this tool also has to classify and use the same strengths.
"""

from __future__ import annotations

import re
from typing import List, NamedTuple, Optional, Pattern


class PathSignal(NamedTuple):
    category: str
    strength: str  # "strong" | "medium"
    pattern: Pattern[str]  # searched in the lowercased path
    label: str


class Keyword(NamedTuple):
    category: str
    label: str
    pattern: Pattern[str]  # searched in the added lines only
    tag: Optional[str] = None


def _p(category: str, strength: str, pattern: str, label: str) -> PathSignal:
    return PathSignal(category, strength, re.compile(pattern), label)


# --------------------------------------------------------------------------- paths (Step 4)

PATH_SIGNALS: List[PathSignal] = [
    # scribble
    _p("scribble", "strong", r"\.(md|rst)$|(^|/)docs/|(^|/)(readme|changelog)[^/]*$", "documentation file"),
    # checkpoint
    _p("checkpoint", "strong",
       r"(^|/)(tests?|__tests__|e2e|cypress)/|(^|/)[^/]*_test\.[^/]+$|(^|/)test_[^/]*$|\.test\.|\.spec\.|(^|/)conftest\.py$",
       "test file"),
    _p("checkpoint", "medium", r"(^|/)(pytest\.ini|jest\.config\.[^/]*|\.coveragerc)$|(^|/)(fixtures?|mocks?)/", "test config/fixture"),
    # polish
    _p("polish", "strong", r"\.(css|scss|sass|less)$", "stylesheet"),
    _p("polish", "medium", r"\.(html|svg|jsx|tsx)$|(^|/)(styles|theme)/|tailwind\.config\.|components/ui/", "UI file"),
    _p("polish", "strong", r"view\.swift$|screens?\.kt$|activity\.kt$|\.(storyboard|xib)$", "UI view file (extension)"),
    _p("polish", "strong", r"\.xcassets/|/res/(layout|drawable|mipmap|anim|navigation)[^/]*/", "UI resource (extension)"),
    _p("polish", "strong", r"/res/values[^/]*/(colors|styles|themes|dimens)\.xml$", "style resource (extension)"),
    _p("polish", "medium", r"(^|/)(ui|compose|design)/", "UI directory (extension)"),
    # brainwave
    _p("brainwave", "strong", r"\.ipynb$|(^|/)(models?|ml|training|inference|datasets?|embeddings?)/", "ML file or directory"),
    _p("brainwave", "medium", r"(^|/)(model|train|training|features?|eval(uate|uation)?)[^/]*\.py$", "model/feature code (extension)"),
    # experiment
    _p("experiment", "medium", r"(^|/)[^/]*(poc|prototype|experiment|scratch|spike)[^/]*$", "experimental file name"),
    # blueprint
    _p("blueprint", "strong", r"(^|/)dockerfile|docker-compose|\.tf$|^\.github/workflows/|(^|/)k8s/", "build/CI/infra file"),
    _p("blueprint", "medium", r"(^|/)config/|(^|/)settings\.|(^|/)tsconfig\.json$|(^|/)makefile$", "configuration file"),
    _p("blueprint", "strong", r"\.gradle(\.kts)?$|(^|/)project\.yml$|\.pbxproj$|\.pre-commit-config\.yaml$|(^|/)\.gitignore$", "project/tooling file (extension)"),
    # tune
    _p("tune", "strong", r"(^|/)[^/]*(perf|benchmark|cache)[^/]*$", "perf/benchmark/cache file"),
]

# Manifests: a blueprint signal (extension) unless they gain an ML library (brainwave, Step 4).
MANIFEST = re.compile(r"(^|/)(requirements[^/]*\.txt|package\.json|pyproject\.toml|setup\.(py|cfg))$")
ML_LIBRARIES = re.compile(
    r"\b(torch|tensorflow|keras|scikit-learn|sklearn|transformers|xgboost|lightgbm|onnx\w*|openai|anthropic|langchain)\b", re.I
)

# --------------------------------------------------------------------------- keywords (Step 4)


def _k(category: str, label: str, pattern: str, tag: Optional[str] = None, ci: bool = True) -> Keyword:
    return Keyword(category, label, re.compile(pattern, re.M | (re.I if ci else 0)), tag)


def _words(category: str, tag: Optional[str], *words: str) -> List[Keyword]:
    """One distinct keyword per word, matching the word and its simple inflections."""
    return [_k(category, w, r"\b" + re.escape(w) + r"(s|es|ed|ing)?\b", tag) for w in words]


KEYWORDS: List[Keyword] = [
    # unbreak
    *_words("unbreak", "fixes", "fix", "bug", "error", "exception", "crash", "hotfix", "regression"),
    _k("unbreak", "timeout", r"\btime[_ -]?outs?\b", "fixes"),
    _k("unbreak", "retry", r"\bretr(y|ies|ied|ying)\b", "fixes"),
    _k("unbreak", "null/None guard", r"\bis\s+(not\s+)?none\b|\w\?\.\w|[!=]==?\s*(null|nil|undefined)\b|\bguard\s+let\b", "fixes"),
    _k("unbreak", "new try/except", r"^\s*(try\b|except\b|catch\b|rescue\b)", "fixes"),
    _k("unbreak", "off-by-one", r"off[- ]by[- ]one", "fixes"),
    _k("unbreak", "patch", r"\bpatch(es|ed)?\b", "fixes"),
    _k("unbreak", "workaround", r"\bwork[- ]?arounds?\b", "fixes"),
    # whack
    _k("whack", "new def/class/function",
       r"^\s*(async\s+)?def\s+\w+|^\s*(export\s+)?(abstract\s+|data\s+|sealed\s+)?(class|struct|enum|interface|protocol|object)\s+\w+"
       r"|^\s*(export\s+)?(async\s+)?function\s+\w+|\bfunc\s+\w+|\bfun\s+\w+", "capability"),
    _k("whack", "route/endpoint decorator",
       r"@(app|router|bp|api)\.(route|get|post|put|patch|delete)|\b(router|app)\.(get|post|put|patch|delete)\(|@(Get|Post|Put|Delete)Mapping", "capability"),
    *_words("whack", None, "feature", "implement", "add", "login", "signup"),
    # polish
    *[_k("polish", w, p) for w, p in [
        ("className", r"\bclassName\b"), ("style=", r"\bstyle\s*="), ("padding", r"\bpadding\b"),
        ("margin", r"\bmargin\b"), ("flex", r"\bflex\b"), ("grid", r"\bgrid\b"),
        ("responsive", r"\bresponsive\b"), ("@media", r"@media\b"), ("theme", r"\bthemes?\b"),
        ("animation", r"\banimat\w+"), ("transition", r"\btransitions?\b"), ("aria-", r"\baria-"),
        ("a11y", r"\ba11y\b|\baccessibility\b"), ("tooltip", r"\btooltips?\b"), ("hover", r"\bhover\b"),
    ]],
    # brainwave
    *[_k("brainwave", lib, r"\b(import|from|require)\b[^\n]*\b" + lib + r"\b") for lib in
      ("torch", "tensorflow", "keras", "sklearn", "transformers", "xgboost", "lightgbm", "openai", "anthropic", "langchain")],
    _k("brainwave", ".fit(", r"\.fit\("), _k("brainwave", ".predict(", r"\.predict\("),
    *_words("brainwave", None, "train", "epoch", "embedding", "inference", "prompt", "dataset"),
    _k("brainwave", "fine_tune", r"fine[_ -]?tun\w*"),
    # tune
    *_words("tune", "speed", "cache", "memoize", "batch", "parallel", "lazy", "vectorize", "pool", "debounce", "benchmark"),
    _k("tune", "lru_cache", r"\blru_cache\b", "speed"),
    _k("tune", "index=True", r"\bindex\s*=\s*True\b", "speed"),
    _k("tune", "async/await", r"\b(async|await)\b", "speed"),
    _k("tune", "optimize", r"\boptimi[sz]\w*", "speed"),
    _k("tune", "profil", r"\bprofil\w*", "speed"),
    # blueprint
    *_words("blueprint", None, "refactor", "extract", "abstract", "interface", "restructure", "module"),
    _k("blueprint", "moved", r"\bmoved?\b"), _k("blueprint", "rename", r"\brenam\w*"),
    _k("blueprint", "dependency injection", r"dependency[- ]injection"),
    # checkpoint
    *[_k("checkpoint", w, p) for w, p in [
        ("assert", r"\bassert\w*"), ("expect(", r"\bexpect\("), ("describe(", r"\bdescribe\("),
        ("it(", r"\bit\("), ("@pytest", r"@pytest\b"), ("unittest", r"\bunittest\b"),
        ("mock", r"\bmock\w*"), ("fixture", r"\bfixtures?\b"),
    ]],
    # experiment
    _k("experiment", "experiment", r"\bexperiment\w*"), _k("experiment", "prototype", r"\bprototype\w*"),
    _k("experiment", "poc", r"\bpoc\b"), _k("experiment", "wip", r"\bwip\b"), _k("experiment", "hack", r"\bhack\w*"),
    _k("experiment", "try this", r"try this"), _k("experiment", "TODO: test", r"TODO:\s*test"),
    # scribble
    _k("scribble", "docstrings", r"\"\"\"|'''|/\*\*"),
]

# --------------------------------------------------------------------------- rule-set patterns

ROUTE = re.compile(r"@(app|router|bp|api)\.(route|get|post|put|patch|delete)|\b(app|router)\.(get|post|put|patch|delete)\(|\bpath\(|@(Get|Post|Put|Delete)Mapping")
CLI = re.compile(r"\badd_argument\(|@click\.(command|option|group)|\.command\(|\btyper\.(Option|Argument)\b")
ENV_CONFIG = re.compile(r"\bos\.environ|\bos\.getenv\(|\bprocess\.env\.|\bgetenv\(|System\.getenv|\bconfig\.get\(|\bsettings\.[A-Z_]{3,}")
ISSUE_REF = re.compile(r"\b(fix(es|ed)?|close[sd]?|resolve[sd]?)\s+#\d+", re.I)
GUARD = re.compile(r"\bis\s+(not\s+)?None\b|\w\?\.\w|[!=]==?\s*(null|nil|undefined)\b|\bisinstance\(|\.get\(|\bguard\s+let\b")
TRY_EXCEPT = re.compile(r"^\s*(try\b|except\b|catch\b|rescue\b)|\bonError\b|\.catch\(", re.M)
COMPARATORS = {"<", "<=", ">", ">=", "==", "!=", "===", "!=="}
REGRESSION_TEST = re.compile(r"regression|reproduc|pytest\.raises|assertRaises|toThrow|\braises?\b", re.I)

CACHE = re.compile(r"\bcache\w*|\bmemoi[sz]e\w*|\blru_cache\b|\buseMemo\b|React\.memo\b|\bredis\w*\.(get|set)\(", re.I)
DB = re.compile(
    r"\bindex\s*=\s*True\b|CREATE\s+(UNIQUE\s+)?INDEX|\bselect_related\b|\bprefetch_related\b|\bbulk_create\b|\bbulk_update\b|\bLIMIT\s+\d+|\bjoinedload\b|\bselectinload\b",
    re.I,
)
BATCHING = re.compile(r"\bbatch\w*|\bpaginat\w*|\bchunk\w*|\blazy\b|\bdebounce\w*|\bthrottl\w*|\bpool\w*", re.I)
ASYNC = re.compile(r"\basync\b|\bawait\b|\bPromise\.all\b|\bparallel\w*|\bmultiprocessing\b|\bvectori[sz]\w*|\bThreadPool\w*", re.I)
FOR_LOOP = re.compile(r"^\s*(for\b|\w+\.forEach\()|\bfor\s+\w+\s+in\b")
LOOKUP = re.compile(r"\bset\(|\bdict\(|\{\s*\w+\s*:\s*[^}]*\bfor\b|\bin\s+\w*(set|map|dict|lookup|index|seen|cache)\w*\b|\bnew\s+(Set|Map)\(", re.I)
PERF_TEXT = re.compile(r"\bperf\w*|\bbenchmark\w*|\bprofil\w*|\boptimi[sz]\w*|\bspeed\w*", re.I)
BUNDLE = re.compile(r"code[- ]split\w*|\bimport\(|React\.lazy|splitChunks|\bgzip\b|\bbrotli\b|\bcompression\b|dynamic import", re.I)

MIGRATION_PATH = re.compile(r"(^|/)(migrations?|alembic|versions|db/migrate)/|(^|/)\d{3,}_[^/]*\.(py|sql|rb)$")
MIGRATION_CREATE = re.compile(r"\bcreate_table\b|\bCreateModel\b|\bAddField\b|\badd_column\b|CREATE\s+TABLE|ALTER\s+TABLE[^\n]*\bADD\b", re.I)
MIGRATION_INDEX = re.compile(r"\bcreate_index\b|\bAddIndex\b|CREATE\s+(UNIQUE\s+)?INDEX|\badd_index\b", re.I)

NEW_FILE_DIRS = ("src", "app", "lib", "routes", "api", "services", "controllers", "handlers", "pages", "components")
FEATURE_BRANCH = re.compile(r"(^|/)(feature|feat)/", re.I)
FIX_BRANCH = re.compile(r"^(fix|bugfix|hotfix)[/_-]", re.I)
EXPERIMENT_BRANCH = re.compile(r"^experiment/", re.I)

CODE_EXTENSIONS = frozenset(
    "py js jsx ts tsx mjs cjs kt kts java swift go rs rb php c h cc cpp hpp cs scala dart sh".split()
)

SYMBOL_PATTERNS: List[Pattern[str]] = [
    re.compile(p, re.M)
    for p in (
        r"^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)",
        r"^\s*class\s+([A-Za-z_]\w*)",
        r"\b(?:function|interface|enum)\s+([A-Za-z_$][\w$]*)",
        r"\bexport\s+(?:default\s+)?(?:const|let|var|class|type)\s+([A-Za-z_$][\w$]*)",
        r"\b(?:func|struct|protocol)\s+([A-Za-z_]\w*)",
        r"\bfun\s+(?:<[^>]*>\s*)?(?:\w+\.)?([A-Za-z_]\w*)",
        r"\b(?:class|object)\s+([A-Za-z_]\w*)",
        r"\bfunc\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)",
    )
]
PRIVATE_LINE = re.compile(r"\b(private|fileprivate|internal)\b")

# Lines that are comments (and not preprocessor directives or shebangs).
COMMENT_START = re.compile(r"^\s*(#(?!\s*(include|import|define|if|ifdef|ifndef|endif|pragma|!))|//|/\*|\*|--\s)")
