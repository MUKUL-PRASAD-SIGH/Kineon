# whackiest-commit

Commit classification hook for the nine wHACKiest prefixes. Build plan: `../roadmap.md`.

Status: Phases 0-2 done (package, config, test harness, staged-change collector,
secret redaction, diff trimming, skip rules, hard overrides H1-H9). Hooks do nothing yet; scoring starts in Phase 3.

```
uv venv --python 3.12 && uv pip install -e '.[dev]'
.venv/bin/pytest
```
