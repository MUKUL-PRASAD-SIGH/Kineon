# whackiest-commit

Commit classification hook for the nine wHACKiest prefixes. Build plan: `../roadmap.md`.

Status: Phases 0 and 1 done (package, config, test harness, staged-change collector,
secret redaction, diff trimming, skip rules). Hooks do nothing yet; classification starts in Phase 2.

```
uv venv --python 3.12 && uv pip install -e '.[dev]'
.venv/bin/pytest
```
