# whackiest-commit

Commit classification hook for the nine wHACKiest prefixes. Build plan: `../roadmap.md`.

Status: Phases 0-3 done (package, config, test harness, staged-change collector,
secret redaction, diff trimming, skip rules, hard overrides H1-H9, per-file scoring). Hooks do nothing yet; aggregation starts in Phase 4.

```
uv venv --python 3.12 && uv pip install -e '.[dev]'
.venv/bin/pytest
```
