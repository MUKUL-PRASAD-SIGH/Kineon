"""Project profile from the README (Phase 9, Call D).

The profile says what the project is and what each directory is for, so the scorer can nudge
files towards the right category (`frontend` -> polish, `ml` -> brainwave, `tests` ->
checkpoint, `docs` -> scribble, `infra` -> blueprint, `experiments` -> experiment; `backend`
gives no hint and is only context for Gemini).

Rule-based extraction always runs and needs no key: the README's structure tree, tech stack
and features, the real top-level tree (depth 2) and the manifests. With a Gemini key, Call D
refines it, but name-based roles the rules are sure about (`tests/`, `docs/`, ...) can never
be changed by the model, so text hidden in a README cannot re-label your directories.

The result is saved to `.whackiest/profile.yaml` for you to review, correct and commit. It is
rebuilt only when the README or the top-level tree changes, and entries you edited by hand
always win over regenerated ones.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

import yaml

from .config import Config

PROFILE_PATH = Path(".whackiest") / "profile.yaml"
ROLES = ("frontend", "backend", "ml", "tests", "docs", "infra", "experiments", "data", "scripts", "config", "unknown")
PROJECT_TYPES = ("web_app", "ml_ai", "mobile_app", "library", "cli_tool", "docs_only", "other")
README_CANDIDATES = ("README.md", "README.rst", "README.txt", "README", "docs/index.md")
IGNORED_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".idea", ".vscode", "dist", "build", ".pytest_cache",
                ".mypy_cache", ".gradle", ".build", "DerivedData", ".whackiest"}
SUMMARY_CHARS = 1200  # about 300 tokens

NAME_ROLES: Dict[str, Tuple[str, ...]] = {
    "frontend": ("frontend", "client", "web", "ui", "public", "static", "assets", "components", "pages", "views", "styles",
                 "dashboard", "ios", "android", "mobile", "webapp"),
    "backend": ("backend", "server", "api", "services", "service", "core"),
    "ml": ("ml", "ml_ai", "ai", "models", "model", "training", "notebooks", "notebook", "data_science", "inference",
           "embeddings", "research"),
    "tests": ("tests", "test", "__tests__", "e2e", "spec", "specs"),
    "docs": ("docs", "doc", "documentation"),
    "infra": ("infra", "deploy", "deployment", "k8s", "kubernetes", "terraform", "docker", ".github", "ci", "helm", "ops"),
    "experiments": ("experiments", "experiment", "prototype", "prototypes", "poc", "sandbox", "playground", "scratch", "spike"),
    "data": ("data", "datasets", "dataset", "handover"),
    "scripts": ("scripts", "tools", "bin"),
    "config": ("config", "configs", "settings", "conf", "contracts"),
}
_NAME_TO_ROLE = {name: role for role, names in NAME_ROLES.items() for name in names}

# README prose describing a directory
DESCRIPTION_ROLES: List[Tuple[str, "re.Pattern[str]"]] = [
    ("ml", re.compile(r"\b(machine learning|ml\b|model|models|training|neural|classifier|dataset|notebook|inference|ai\b)", re.I)),
    ("tests", re.compile(r"\b(tests?|pytest|test suite)\b", re.I)),
    ("docs", re.compile(r"\b(docs?|documentation|guides?|voiceover)\b", re.I)),
    ("frontend", re.compile(r"\b(react|vue|svelte|ui\b|frontend|dashboard|css|swift|iphone|android|compose|web app)\b", re.I)),
    ("infra", re.compile(r"\b(deploy|docker|kubernetes|terraform|ci\b|infrastructure)\b", re.I)),
    ("scripts", re.compile(r"\b(scripts?|tooling|utilities)\b", re.I)),
    ("backend", re.compile(r"\b(fastapi|django|flask|express|server|api|backend)\b", re.I)),
]

ML_LIBS = re.compile(r"\b(torch|tensorflow|keras|scikit-learn|sklearn|xgboost|lightgbm|transformers|onnx\w*|numpy|pandas|scipy|jax)\b", re.I)
HEAVY_ML = re.compile(r"\b(torch|tensorflow|keras|scikit-learn|sklearn|xgboost|lightgbm|transformers)\b", re.I)
FRONTEND_LIBS = re.compile(r"\b(react|vue|svelte|next|vite|angular|tailwindcss|webpack)\b", re.I)
KNOWN_STACK = ["react", "vue", "svelte", "next", "vite", "typescript", "tailwindcss", "fastapi", "django", "flask", "express",
               "uvicorn", "sqlalchemy", "pytest", "torch", "tensorflow", "keras", "scikit-learn", "xgboost", "lightgbm",
               "transformers", "onnx", "numpy", "pandas", "pyyaml", "swift", "kotlin", "docker"]


# --------------------------------------------------------------------------- data


@dataclass
class RoleEntry:
    role: str
    confidence: float = 0.5
    auto_role: str = ""  # what the generator chose; a different `role` means a hand edit
    note: str = ""

    def edited_by_hand(self) -> bool:
        return bool(self.auto_role) and self.role != self.auto_role


@dataclass
class Profile:
    project_type: str = "other"
    summary: str = ""
    tech_stack: List[str] = field(default_factory=list)
    features: List[str] = field(default_factory=list)
    roles: Dict[str, RoleEntry] = field(default_factory=dict)
    stale_readme_paths: List[str] = field(default_factory=list)
    source_hash: str = ""
    generated_by: str = "rules"  # rules | gemini
    readme: str = ""  # which file was read, "" if none

    def roles_map(self) -> Dict[str, str]:
        """directory -> role, for the scorer (`unknown` entries carry no hint)."""
        return {d: e.role for d, e in self.roles.items() if e.role != "unknown"}

    def summary_text(self) -> str:
        """A short (about 300 tokens) description sent as context with Calls A and B."""
        lines = [f"{self.project_type}: {self.summary}".strip(": ")]
        if self.tech_stack:
            lines.append("Stack: " + ", ".join(self.tech_stack[:12]))
        grouped: Dict[str, List[str]] = {}
        for d, e in self.roles.items():
            grouped.setdefault(e.role, []).append(d)
        lines += [f"{role}: {', '.join(sorted(dirs)[:8])}" for role, dirs in grouped.items() if role != "unknown"]
        return "\n".join(lines)[:SUMMARY_CHARS]

    def to_dict(self) -> dict:
        return {
            "project_type": self.project_type, "summary": self.summary, "tech_stack": self.tech_stack,
            "features": self.features, "generated_by": self.generated_by, "readme": self.readme,
            "source_hash": self.source_hash, "stale_readme_paths": self.stale_readme_paths,
            "roles": {d: {"role": e.role, "confidence": round(e.confidence, 2), "auto_role": e.auto_role,
                          **({"note": e.note} if e.note else {})} for d, e in sorted(self.roles.items())},
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Profile":
        roles = {}
        for d, e in (data.get("roles") or {}).items():
            if isinstance(e, str):  # hand-written shorthand: `data_science: ml`
                roles[str(d)] = RoleEntry(e if e in ROLES else "unknown", 1.0, "", "set by hand")
            elif isinstance(e, dict):
                role = e.get("role", "unknown")
                roles[str(d)] = RoleEntry(role if role in ROLES else "unknown", float(e.get("confidence", 1.0)),
                                          str(e.get("auto_role", "")), str(e.get("note", "")))
        return cls(
            project_type=data.get("project_type") if data.get("project_type") in PROJECT_TYPES else "other",
            summary=str(data.get("summary", "")), tech_stack=[str(x) for x in data.get("tech_stack") or []],
            features=[str(x) for x in data.get("features") or []], roles=roles,
            stale_readme_paths=[str(x) for x in data.get("stale_readme_paths") or []],
            source_hash=str(data.get("source_hash", "")), generated_by=str(data.get("generated_by", "rules")),
            readme=str(data.get("readme", "")),
        )


# --------------------------------------------------------------------------- README parsing


def find_readme(root: Path) -> Optional[Path]:
    for name in README_CANDIDATES:
        folder, _, leaf = name.rpartition("/")
        base = root / folder if folder else root
        try:
            for p in base.iterdir():
                if p.is_file() and p.name.lower() == leaf.lower():
                    return p
        except OSError:
            continue
    return None


def split_sections(text: str) -> Dict[str, str]:
    """Markdown or rst headings -> body text (lower-cased heading as the key; "" is the intro)."""
    sections: Dict[str, List[str]] = {"": []}
    current = ""
    lines = text.splitlines()
    in_code = False
    for i, line in enumerate(lines):
        if line.strip().startswith("```"):
            in_code = not in_code
        heading = None
        if not in_code:
            m = re.match(r"^#{1,6}\s+(.*?)\s*#*$", line)
            if m:
                heading = m.group(1)
            elif (i + 1 < len(lines) and line.strip() and re.match(r"^(={3,}|-{3,}|~{3,})\s*$", lines[i + 1])
                  and not line.startswith(("-", "*", "|"))):
                heading = line.strip()
        if heading is not None:
            current = re.sub(r"[*_`]", "", heading).lower().strip()
            sections.setdefault(current, [])
        elif not re.match(r"^(={3,}|-{3,}|~{3,})\s*$", line) or in_code:
            sections.setdefault(current, []).append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def _section(sections: Dict[str, str], *patterns: str) -> str:
    for heading, body in sections.items():
        if heading and any(re.search(p, heading) for p in patterns):
            return body
    return ""


def code_blocks(body: str) -> List[str]:
    return re.findall(r"```[^\n]*\n(.*?)```", body, re.S)


_TREE_GLYPHS = re.compile(r"^[\s│├└─|`+\\\-*>]+")


def parse_structure_block(block: str) -> List[Tuple[str, str]]:
    """A directory-tree code block -> [(path, description)]; nesting follows the indentation."""
    entries: List[Tuple[str, str]] = []
    stack: List[Tuple[int, str]] = []
    for raw in block.splitlines():
        if not raw.strip():
            continue
        glyph = _TREE_GLYPHS.match(raw)
        indent = len(glyph.group(0).expandtabs(4)) if glyph else 0
        body = raw[len(glyph.group(0)):] if glyph else raw
        m = re.match(r"^([\w.@~\-/+]+/?)\s*(?:#|--|—|:|\s{2,})?\s*(.*)$", body.strip())
        if not m:
            continue
        token, desc = m.group(1), m.group(2).strip()
        if token in (".", "..") or not re.search(r"[A-Za-z0-9]", token):
            continue
        while stack and stack[-1][0] >= indent:
            stack.pop()
        prefix = stack[-1][1] if stack else ""
        path = (prefix + token).replace("//", "/")
        entries.append((path, desc))
        if token.endswith("/"):
            stack.append((indent, path))
    return entries


def parse_list(body: str, limit: int = 12) -> List[str]:
    items = []
    for line in body.splitlines():
        m = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$", line)
        if m:
            items.append(re.sub(r"[*_`]", "", m.group(1)).strip())
    if not items and body.strip():  # a comma separated sentence
        items = [x.strip(" .") for x in re.split(r"[,;]", re.sub(r"[*_`]", "", body.splitlines()[0])) if x.strip()]
    return items[:limit]


@dataclass
class ReadmeInfo:
    path: str = ""
    text: str = ""
    summary: str = ""
    structure: List[Tuple[str, str]] = field(default_factory=list)  # (path, description)
    tech_stack: List[str] = field(default_factory=list)
    features: List[str] = field(default_factory=list)


def parse_readme(text: str, path: str = "") -> ReadmeInfo:
    sections = split_sections(text)
    info = ReadmeInfo(path=path, text=text)
    structure_body = _section(sections, r"(project|folder|directory|repo(sitory)?|code)\s*(structure|layout)", r"^(structure|layout)$")
    for block in code_blocks(structure_body):
        info.structure += parse_structure_block(block)
    info.tech_stack = parse_list(_section(sections, r"tech(nology)?\s*stack", r"built with", r"technologies"))
    info.features = parse_list(_section(sections, r"^features", r"key features", r"what it does"))
    title = next((v for k, v in sections.items() if k), "")  # the body under the first heading is the intro too
    for chunk in re.split(r"\n\s*\n", sections.get("", "") + "\n\n" + title):
        para = " ".join(ln.strip() for ln in chunk.splitlines()
                        if ln.strip() and not ln.strip().startswith(("!", "[", "<", "```", "|")))
        if len(para) > 20:
            info.summary = para[:300]
            break
    return info


# --------------------------------------------------------------------------- the real tree


def top_level_tree(root: Path, depth: int = 2) -> List[str]:
    """Sorted relative paths (directories end with `/`) down to `depth`, minus noise directories."""
    out: List[str] = []

    def walk(directory: Path, prefix: str, level: int) -> None:
        try:
            children = sorted(directory.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for child in children:
            if child.name in IGNORED_DIRS or child.name.endswith(".egg-info"):
                continue
            rel = prefix + child.name
            if child.is_dir():
                out.append(rel + "/")
                if level < depth:
                    walk(child, rel + "/", level + 1)
            else:
                out.append(rel)

    walk(root, "", 1)
    return out


def compute_source_hash(root: Path) -> str:
    """README bytes plus the depth-2 tree: the only things whose change regenerates the profile."""
    h = hashlib.sha256()
    readme = find_readme(root)
    h.update(readme.read_bytes() if readme else b"")
    h.update(b"\n--tree--\n")
    h.update("\n".join(top_level_tree(root)).encode("utf-8"))
    return h.hexdigest()


def read_manifests(root: Path) -> Dict[str, str]:
    """Small excerpts of the manifests at the root (and one level down for monorepos)."""
    found: Dict[str, str] = {}
    names = ("package.json", "pyproject.toml", "requirements.txt", "Dockerfile", "go.mod", "Cargo.toml", "build.gradle.kts",
             "Package.swift", "project.yml")
    for name in names:
        for p in [root / name, *sorted(root.glob(f"*/{name}"))[:3]]:
            if p.is_file():
                try:
                    found[p.relative_to(root).as_posix()] = p.read_text(encoding="utf-8", errors="replace")[:4000]
                except OSError:
                    pass
    return found


def detect_stack(manifests: Dict[str, str], readme_stack: Sequence[str]) -> List[str]:
    blob = " ".join(manifests.values()).lower()
    stack = [lib for lib in KNOWN_STACK if re.search(r"(?<![\w-])" + re.escape(lib) + r"(?![\w-])", blob)]
    if any(n.endswith("Dockerfile") for n in manifests) and "docker" not in stack:
        stack.append("docker")
    for item in readme_stack:
        if item and item.lower() not in {s.lower() for s in stack}:
            stack.append(item)
    return stack[:20]


# --------------------------------------------------------------------------- rule-based roles


def _content_role(directory: Path) -> Optional[str]:
    counts: Dict[str, int] = {}
    seen = 0
    for p in directory.rglob("*"):
        if seen > 300:
            break
        if any(part in IGNORED_DIRS for part in p.parts) or not p.is_file():
            continue
        seen += 1
        ext = p.suffix.lower()
        key = ("ml" if ext in (".ipynb", ".pt", ".pth", ".onnx", ".h5", ".pkl", ".safetensors") else
               "frontend" if ext in (".tsx", ".jsx", ".vue", ".svelte", ".css", ".scss", ".html", ".swift", ".kt") else
               "tests" if p.name.startswith("test_") or ".test." in p.name or ".spec." in p.name else
               "docs" if ext in (".md", ".rst") else None)
        if key:
            counts[key] = counts.get(key, 0) + 1
    if not counts:
        return None
    role, n = max(counts.items(), key=lambda kv: kv[1])
    return role if n >= max(2, seen // 2) else None


def infer_role(name: str, root: Path, description: str = "") -> RoleEntry:
    """Role for a directory from its name, the README's description of it, then its contents."""
    base = name.strip("/").split("/")[-1].lower()
    if base in _NAME_TO_ROLE:
        return RoleEntry(_NAME_TO_ROLE[base], 0.9, note="by name")
    for role, pattern in DESCRIPTION_ROLES:
        if description and pattern.search(description):
            return RoleEntry(role, 0.7, note="from the README description")
    directory = root / name.strip("/")
    if directory.is_dir():
        role = _content_role(directory)
        if role:
            return RoleEntry(role, 0.6, note="by contents")
    return RoleEntry("unknown", 0.3)


def infer_project_type(roles: Dict[str, RoleEntry], manifests: Dict[str, str], root: Path) -> str:
    present = {e.role for e in roles.values()}
    blob = " ".join(manifests.values())
    heavy_ml = bool(HEAVY_ML.search(blob))
    if (root / "ios").is_dir() or (root / "android").is_dir() or any(n.endswith(("Package.swift", "build.gradle.kts")) for n in manifests):
        if not heavy_ml:
            return "mobile_app"
    if heavy_ml or ("ml" in present and "frontend" not in present):
        return "ml_ai"
    if "frontend" in present or FRONTEND_LIBS.search(blob):
        return "web_app"
    if present and present <= {"docs", "config", "unknown"} and not manifests:
        return "docs_only"
    if (root / "setup.py").exists() or "[project.scripts]" in blob:
        return "cli_tool"
    if "pyproject.toml" in manifests or "package.json" in manifests:
        return "library"
    return "other"


def build_rule_profile(root: Union[str, Path]) -> Profile:
    """The profile from rules alone (no key, no network)."""
    root = Path(root)
    readme_path = find_readme(root)
    text = ""
    if readme_path:
        try:
            text = readme_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
    info = parse_readme(text, readme_path.relative_to(root).as_posix() if readme_path else "")
    descriptions = {p.strip("/"): d for p, d in info.structure}

    tree = top_level_tree(root)
    roles: Dict[str, RoleEntry] = {}
    top_dirs = [p.rstrip("/") for p in tree if p.endswith("/") and p.count("/") == 1]
    for d in top_dirs:
        entry = infer_role(d, root, descriptions.get(d, ""))
        entry.auto_role = entry.role
        roles[d] = entry
    for p in tree:  # depth-2 directories only when they differ from their parent
        if p.endswith("/") and p.count("/") == 2:
            path = p.rstrip("/")
            entry = infer_role(path, root, descriptions.get(path, ""))
            parent = roles.get(path.split("/")[0])
            if entry.role != "unknown" and entry.confidence >= 0.9 and (parent is None or entry.role != parent.role):
                entry.auto_role = entry.role
                roles[path] = entry

    manifests = read_manifests(root)
    stale = []
    for path, _ in info.structure:
        clean = path.strip("/")
        if clean and re.fullmatch(r"[\w.@~+\-/]+", clean) and not (root / clean).exists():
            stale.append(path)
    return Profile(
        project_type=infer_project_type(roles, manifests, root), summary=info.summary,
        tech_stack=detect_stack(manifests, info.tech_stack), features=info.features, roles=roles,
        stale_readme_paths=sorted(set(stale)), source_hash=compute_source_hash(root), generated_by="rules",
        readme=info.path,
    )


# --------------------------------------------------------------------------- Call D merge


def merge_llm(rules: Profile, data: dict, existing_dirs: Sequence[str], min_confidence: float = 0.5) -> Profile:
    """Fold a Call D answer into the rule-based profile, defensively.

    The model may only (a) fill in or change roles the rules were NOT sure about (confidence below 0.9),
    (b) for directories that really exist, (c) with one of the allowed roles; project type and summary
    are validated and length-limited. Anything else in the answer is ignored.
    """
    merged = Profile(**{**rules.__dict__, "roles": {d: RoleEntry(**e.__dict__) for d, e in rules.roles.items()},
                        "tech_stack": list(rules.tech_stack), "features": list(rules.features)})
    ptype = data.get("project_type")
    if ptype in PROJECT_TYPES:
        merged.project_type = ptype
    summary = data.get("summary")
    if isinstance(summary, str) and summary.strip():
        merged.summary = " ".join(summary.split())[:300]
    stack = data.get("tech_stack")
    if isinstance(stack, list):
        extra = [str(x)[:40] for x in stack if isinstance(x, str) and x.strip()]
        merged.tech_stack = (merged.tech_stack + [x for x in extra if x.lower() not in {s.lower() for s in merged.tech_stack}])[:20]
    roles = data.get("roles")
    known = {d.strip("/") for d in existing_dirs}
    if isinstance(roles, dict):
        for directory, item in roles.items():
            if not isinstance(directory, str) or directory.strip("/") not in known or not isinstance(item, dict):
                continue
            role = item.get("role")
            try:
                confidence = max(0.0, min(1.0, float(item.get("confidence", 0))))
            except (TypeError, ValueError):
                continue
            if role not in ROLES or confidence < min_confidence:
                continue
            key = directory.strip("/")
            current = merged.roles.get(key)
            if current is not None and current.confidence >= 0.9:
                continue  # the rules are sure (name-based): the model cannot change it
            merged.roles[key] = RoleEntry(role, confidence, role, "Gemini")
    merged.generated_by = "gemini"
    return merged


# --------------------------------------------------------------------------- saving, regenerating


def profile_file(root: Union[str, Path]) -> Path:
    return Path(root) / PROFILE_PATH


def load_profile(root: Union[str, Path]) -> Optional[Profile]:
    try:
        data = yaml.safe_load(profile_file(root).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    return Profile.from_dict(data) if isinstance(data, dict) else None


def save_profile(root: Union[str, Path], profile: Profile) -> Path:
    path = profile_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = ("# Project profile for wHACKiest Commit. Review it and commit it.\n"
              "# Change a `role` by hand and your choice survives regeneration (it differs from `auto_role`).\n"
              f"# Roles: {', '.join(ROLES)}. Project types: {', '.join(PROJECT_TYPES)}.\n")
    path.write_text(header + yaml.safe_dump(profile.to_dict(), sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def keep_hand_edits(fresh: Profile, previous: Optional[Profile]) -> Profile:
    """Entries the developer changed by hand take priority over regenerated ones."""
    if previous is None:
        return fresh
    for directory, old in previous.roles.items():
        hand_written = old.confidence >= 1.0 and not old.auto_role  # `dir: role` shorthand
        if old.edited_by_hand() or hand_written:
            auto = fresh.roles[directory].auto_role if directory in fresh.roles else (old.auto_role or old.role)
            fresh.roles[directory] = RoleEntry(old.role, 1.0, auto, old.note or "set by hand")
    return fresh


def read_readme_text(root: Path) -> str:
    readme = find_readme(root)
    try:
        return readme.read_text(encoding="utf-8", errors="replace") if readme else ""
    except OSError:
        return ""


def ensure_profile(
    root: Union[str, Path], cfg: Optional[Config] = None, session=None, force: bool = False, save: bool = True
) -> Tuple[Profile, bool]:
    """The current profile and whether it was rebuilt.

    Rebuilt only when the README or the depth-2 tree changed (or `force`); an unchanged repository
    costs no Gemini call. Hand-edited roles are kept.
    """
    root = Path(root)
    cfg = cfg or Config()
    previous = load_profile(root)
    current_hash = compute_source_hash(root)
    if previous is not None and previous.source_hash == current_hash and not force:
        return previous, False
    profile = build_rule_profile(root)
    if session is not None:
        answer = session.build_profile(profile, read_readme_text(root), read_manifests(root), top_level_tree(root))
        if answer:
            dirs = [p.rstrip("/") for p in top_level_tree(root) if p.endswith("/")]
            profile = merge_llm(profile, answer, dirs, cfg.llm_min_confidence)
    profile = keep_hand_edits(profile, previous)
    if save:
        save_profile(root, profile)
    return profile, True


def profile_is_stale(root: Union[str, Path]) -> bool:
    saved = load_profile(Path(root))
    return saved is not None and saved.source_hash != compute_source_hash(Path(root))


def effective_roles(root: Union[str, Path]) -> Tuple[Dict[str, str], Optional[Profile]]:
    """Roles for the scorer: the saved profile, topped up by rules for directories it does not know yet."""
    root = Path(root)
    saved = load_profile(root)
    roles = dict(saved.roles_map()) if saved else {}
    if saved is None or saved.source_hash != compute_source_hash(root):
        for d, e in build_rule_profile(root).roles.items():
            if d not in (saved.roles if saved else {}) and e.role != "unknown":
                roles[d] = e.role
    return roles, saved
