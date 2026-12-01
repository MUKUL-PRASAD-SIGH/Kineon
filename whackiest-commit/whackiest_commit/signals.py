"""Signal tables for the scoring engine (Phase 3).

Data only: what to look for. How many points each kind of signal is worth lives in
`config.py`, so Phase 11 tuning of point values needs no code change. To tune a
keyword list, edit the table here.

Every entry carries an evidence `tag` used to disambiguate whack/unbreak/tune:
    fixes       evidence of repairing wrong behaviour       (-> unbreak)
    capability  evidence of adding something new            (-> whack)
    speed       evidence of making existing code faster     (-> tune)
"""

from __future__ import annotations

import re
from typing import List, NamedTuple, Optional, Pattern, Tuple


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


def _k(category: str, label: str, pattern: str, tag: Optional[str] = None, ci: bool = True) -> Keyword:
    return Keyword(category, label, re.compile(pattern, re.M | (re.I if ci else 0)), tag)


# --------------------------------------------------------------------------- paths

PATH_SIGNALS: List[PathSignal] = [
    # whack
    _p("whack", "medium", r"(^|/)(routes?|endpoints?|controllers?|handlers?|api)/", "API/route directory"),
    # unbreak
    _p("unbreak", "medium", r"hotfix|bugfix", "hotfix/bugfix in the path"),
    # polish
    _p("polish", "strong", r"view\.swift$|screens?\.kt$|activity\.kt$|\.(storyboard|xib)$", "UI view file"),
    _p("polish", "strong", r"\.xcassets/|/res/(layout|drawable|mipmap|anim|navigation)[^/]*/", "UI resource"),
    _p("polish", "strong", r"/res/values[^/]*/(colors|styles|themes|dimens)\.xml$", "style resource"),
    _p("polish", "medium", r"(^|/)(ui|theme|compose|design|components?)/", "UI directory"),
    # brainwave
    _p("brainwave", "strong", r"\.ipynb$", "notebook"),
    _p("brainwave", "strong", r"(^|/)(train|training)[^/]*\.py$|(^|/)(notebooks?|training)/", "training code"),
    _p("brainwave", "medium", r"(^|/)(models?|ml|ml_ai|data_science|datasets?)/", "ML directory"),
    _p("brainwave", "medium", r"(^|/)(model|features?|eval(uate|uation)?)[^/]*\.py$", "model/feature code"),
    # experiment
    _p("experiment", "strong", r"(^|/)(scratch|tmp|temp)[^/]*|(^|/)(try|wip|poc)_", "scratch/throwaway name"),
    _p("experiment", "medium", r"(^|/)demo|draft", "demo/draft name"),
    # blueprint
    _p("blueprint", "strong", r"(^|/)dockerfile|docker-compose|^\.github/|\.gitlab-ci|\.tf$|(^|/)makefile$", "build/CI/infra file"),
    _p("blueprint", "strong", r"\.gradle(\.kts)?$|(^|/)project\.yml$|\.pbxproj$|\.pre-commit-config\.yaml$|(^|/)\.gitignore$", "project/tooling file"),
    _p("blueprint", "strong", r"^\.?(k8s|kubernetes|helm|terraform|infra|deploy)/", "infrastructure directory"),
    _p("blueprint", "medium", r"(^|/)(pyproject\.toml|package\.json|setup\.(py|cfg)|requirements[^/]*\.txt)$", "dependency manifest"),
    _p("blueprint", "medium", r"(^|/)tsconfig[^/]*\.json$|(vite|webpack|rollup|eslint|babel)[^/]*config|\.eslintrc|\.(toml|cfg|ini)$|(^|/)config/", "configuration file"),
    # scribble
    _p("scribble", "strong", r"\.(md|rst|adoc)$|(^|/)docs?/", "documentation file"),
    # tune
    _p("tune", "medium", r"(^|/)(benchmarks?|perf|performance)[^/]*|bench(mark)?[^/]*\.\w+$|(^|/)cache[^/]*\.\w+$", "benchmark/cache file"),
    # checkpoint
    _p("checkpoint", "strong", r"(^|/)(fixtures?|mocks?|__mocks__|__snapshots__|testdata|testing)/|\.snap$", "test fixture/mock"),
    _p("checkpoint", "strong", r"(^|/)(mock|fake|stub)[^/]*\.\w+$", "mock/fake file"),
    _p("checkpoint", "medium", r"(^|/)(e2e|cypress|playwright)/", "end-to-end test directory"),
]

# --------------------------------------------------------------------------- keywords

KEYWORDS: List[Keyword] = [
    # --- unbreak: repairing wrong behaviour -------------------------------------
    _k("unbreak", "null/None guard", r"\bis\s+(not\s+)?none\b|[!=]==?\s*(null|nil|undefined)\b|\bguard\s+let\b", "fixes"),
    _k("unbreak", "try/except handling", r"^\s*(try\b|except\b|catch\b|rescue\b|finally\b)", "fixes"),
    _k("unbreak", "fix wording", r"\b(fix(es|ed)?|bug|hotfix|workaround|regression|crash(es|ed)?|broken|incorrect|wrong)\b", "fixes"),
    _k("unbreak", "bounds/empty check", r"\blen\(\w+\)\s*(==|>|<|>=)\s*[01]\b|\.isEmpty\b|\bif\s+not\s+\w+\s*:|\bmax\(0,|\bclamp", "fixes"),
    _k("unbreak", "validation/raise", r"\braise\s+\w*(Error|Exception)|\bthrow\s+(new\s+)?\w*(Error|Exception)|\bprecondition\b|\brequire\(", "fixes"),
    _k("unbreak", "off-by-one", r"\b(index|idx|len|length|count|size)\w*\s*[-+]\s*1\b|[-+]\s*1\s*\]", "fixes"),
    # --- whack: adding a capability ---------------------------------------------
    _k("whack", "new function", r"^\s*(async\s+)?def\s+\w+|^\s*(export\s+)?(async\s+)?function\s+\w+|\bfunc\s+\w+|\bfun\s+\w+", "capability"),
    _k("whack", "new class/type", r"^\s*(export\s+)?(abstract\s+|data\s+|sealed\s+)?(class|struct|enum|interface|protocol|object)\s+\w+", "capability"),
    _k("whack", "route/endpoint", r"@(app|router|bp|api)\.(get|post|put|patch|delete|route)|\b(router|app)\.(get|post|put|patch|delete)\(|@(Get|Post|Put|Delete)Mapping", "capability"),
    _k("whack", "new import", r"^\s*(from\s+[\w.]+\s+import\s+\w|import\s+[\w.]+(\s*,\s*[\w.]+)*\s*$)"),
    _k("whack", "feature wording", r"\b(add(s|ed)?|implement(s|ed)?|introduce[sd]?|support(s|ed)?|new feature|enable[sd]?)\b", "capability"),
    # --- tune: same output, faster ------------------------------------------------
    _k("tune", "cache/memoise", r"\b(cache[sd]?|lru_cache|memoi[sz]\w*|cached_property)\b", "speed"),
    _k("tune", "batching", r"\bbatch(ed|ing|es)?\b|\bchunk(ed|s|ing)?\b|\bbulk\b", "speed"),
    _k("tune", "vectorise/parallelise", r"\bvectori[sz]\w*|\bparallel\w*|\bconcurren\w*|\bThreadPool\w*|asyncio\.gather|\bmultiprocessing", "speed"),
    _k("tune", "lazy/pooling", r"\blazy\b|\blazily\b|\bpool(ed|ing)?\b|\bpreallocat\w*|\breserveCapacity", "speed"),
    _k("tune", "speed wording", r"\b(faster|fast path|speed[- ]?up|optimi[sz]\w*|perf(ormance)?|latency|throughput|profil\w+|benchmark\w*)\b|O\(n|O\(1\)", "speed"),
    _k("tune", "debounce/memo hooks", r"\bdebounce\w*|\bthrottl\w*|\buseMemo\b|\buseCallback\b|React\.memo", "speed"),
    # --- brainwave: ML / AI -----------------------------------------------------------
    _k("brainwave", "ML library", r"\b(import|from)\s+(torch|tensorflow|keras|sklearn|xgboost|lightgbm|onnx\w*|transformers|scipy|numpy|pandas|jax|mlx|CoreML|CreateML)\b"),
    _k("brainwave", "train/predict call", r"\.(fit|predict|predict_proba|train|forward|backward)\(|\bmodel\.\w+\("),
    _k("brainwave", "ML terms", r"\b(epochs?|loss|gradient|optimi[sz]er|learning[_ ]rate|batch_size|embedding\w*|logits?|softmax|tensor\w*|hyperparam\w*)\b"),
    _k("brainwave", "dataset/features", r"\b(dataset|dataloader|train[_ ]test|X_train|y_train|feature[_ ]?(vector|extract\w*|importance|matrix)|FEATURE_VERSION|labels?)\b"),
    _k("brainwave", "metrics", r"\b(accuracy|precision|recall|f1[_ ]?score|auc|roc|confusion[_ ]matrix|cross[_ ]val\w*)\b"),
    _k("brainwave", "model artefact", r"\.(onnx|pt|pth|h5|pkl|safetensors)\b|\bonnxruntime\b|\bxgb\w*|\bmodel_gate\b"),
    # --- polish: look and feel ------------------------------------------------------------
    _k("polish", "colour/theme", r"\b(colou?r\w*|theme\w*|tint|gradient|dark[_ ]?mode|accentColor|foregroundColor|backgroundColor)\b|#[0-9a-f]{6}\b"),
    _k("polish", "spacing/layout", r"\b(padding|margin|spacing|spacer|corner[_ ]?radius|border\w*|alignment|offset|fillMax\w+|Modifier)\b|\.frame\("),
    _k("polish", "typography", r"\b(font\w*|typography|textStyle|lineHeight|letterSpacing)\b"),
    _k("polish", "UI components", r"\b(?:VStack|HStack|ZStack|LazyColumn|Column|Row|Scaffold|Composable|className)\b|\bsome View\b|<(div|span|button)\b|\b(?:Text|Button|Image|Icon|Card)\("),
    _k("polish", "animation/effects", r"\b(animat\w*|transition|opacity|shadow|blur|alpha|scaleEffect|withAnimation|keyframes?)\b"),
    _k("polish", "icon/image resource", r"\b(icons?|images?|logo|assets?|drawable|sfSymbol|systemName|painterResource)\b"),
    _k("polish", "accessibility/responsive", r"\b(accessibility\w*|contentDescription|dynamicType|responsive|breakpoint)\b|@media|prefers-color-scheme"),
    # --- experiment ----------------------------------------------------------------------------
    _k("experiment", "experiment wording", r"\b(experiment\w*|prototype|proof[- ]of[- ]concept|poc|spike|scratch|playground|sandbox)\b"),
    _k("experiment", "hacky/temporary", r"\b(hacky?|temporary|quick and dirty|for now|just trying|try(ing)? (this|out)|not sure)\b"),
    _k("experiment", "debug scaffolding", r"^\s*(print\(|console\.log\(|NSLog\(|println\(|debugger\b|breakpoint\(\))"),
    _k("experiment", "TODO/FIXME", r"\b(TODO|FIXME|XXX)\b"),
    _k("experiment", "commented-out code", r"^\s*(#|//)\s*(def|class|import|return|if|for|let|var|func)\b"),
    # --- blueprint: structure, not behaviour --------------------------------------------------------
    _k("blueprint", "refactor wording", r"\b(refactor\w*|restructur\w*|reorgani[sz]\w*|renam(e|ed|ing)|extract(ed)?|clean(ed)?[- ]?up|deprecat\w*|simplif\w*|consolidat\w*|dedup\w*)\b"),
    _k("blueprint", "abstraction", r"^\s*(abstract\s+class|interface\s+\w+|protocol\s+\w+|class\s+\w+\(\s*(ABC|Protocol)\b|typealias|@abstractmethod)"),
    _k("blueprint", "module wiring", r"^\s*(from\s+\.[\w.]*\s+import|import\s+.*\bas\b|export\s+\*|export\s+\{|module\.exports|__all__)"),
    _k("blueprint", "config/dependencies", r"\b(dependenc(y|ies)|plugins?|registry|workflow|docker|services:)\b|^\s*(FROM|RUN)\s+\w+", ci=False),
    _k("blueprint", "constants/types", r"^\s*(type\s+\w+\s*=|[A-Z][A-Z0-9_]{3,}\s*[:=]|enum\s+\w+)", ci=False),
    # --- scribble: documentation ------------------------------------------------------------------------
    _k("scribble", "doc wording", r"\b(document(s|ed|ation)?|readme|changelog|docstring|explain(s|ed)?|overview|tutorial|guide|usage|example)\b"),
    _k("scribble", "docstring/param tags", r"@param\b|@return\b|:param\s|:returns?:|\bArgs:|\bReturns:|\bRaises:|^\s*///|/\*\*|\"\"\"|'''"),
    _k("scribble", "comment lines", r"^\s*(#|//|\*)\s+\w+"),
    _k("scribble", "typo/wording fix", r"\b(typo|wording|grammar|spelling)\b"),
    _k("scribble", "licence/header", r"\b(copyright|licen[sc]e|SPDX)\b"),
    # --- checkpoint: tests --------------------------------------------------------------------------------------
    _k("checkpoint", "assertion", r"\bassert\w*\b|\bexpect\(|\bXCTAssert\w*|\bshould(Be|Equal|Throw)\w*"),
    _k("checkpoint", "test definition", r"^\s*(def\s+test_|it\(|test\(|describe\(|@Test\b|func\s+test\w+|class\s+Test\w+|@pytest\.)"),
    _k("checkpoint", "mock/stub/fixture", r"\b(mock\w*|stub\w*|fake\w*|fixture\w*|spy\w*)\b|\bpatch\("),
    _k("checkpoint", "test framework", r"\b(pytest|unittest|XCTest|JUnit|jest|vitest|mocha)\b"),
    _k("checkpoint", "synthetic/golden data", r"\b(synth\w*|seeded|deterministic|golden|snapshot)\b"),
]

# --------------------------------------------------------------------------- branch names

BRANCH_HINTS: List[Tuple[Pattern[str], str]] = [
    (re.compile(p, re.I), c)
    for p, c in [
        (r"^(fix|bugfix|hotfix|bug)([/_-]|$)", "unbreak"),
        (r"^(feature|feat|add)([/_-]|$)", "whack"),
        (r"^(experiment|spike|poc|proto(type)?)([/_-]|$)", "experiment"),
        (r"^(perf|optimi[sz]e|speed)([/_-]|$)", "tune"),
        (r"^(refactor|chore|cleanup)([/_-]|$)", "blueprint"),
        (r"^(docs?)([/_-]|$)", "scribble"),
        (r"^(test|tests)([/_-]|$)", "checkpoint"),
        (r"^(ui|style|design)([/_-]|$)", "polish"),
        (r"^(ml|model|train(ing)?)([/_-]|$)", "brainwave"),
    ]
]

# --------------------------------------------------------------------------- symbols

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
