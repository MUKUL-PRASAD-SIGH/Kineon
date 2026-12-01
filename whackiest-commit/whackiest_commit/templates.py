"""Files teammates commit to their repositories. Copies live in `templates/` (a test keeps them identical)."""

def entry_for(script: str) -> str:
    """The pre-commit `entry` for one of our console scripts: PATH first, then setup.sh's install location."""
    return f"sh -c 'p=$(command -v {script}) || p=\"$HOME/.local/share/whackiest/venv/bin/{script}\"; exec \"$p\" \"$@\"' --"


PRE_COMMIT_CONFIG = """\
# wHACKiest Commit hooks for the `pre-commit` framework. Run ./setup.sh once per clone.
# Each entry runs the console script from PATH, or from setup.sh's default install location when
# ~/.local/bin is not on PATH, so this file is the same on every machine.
repos:
  - repo: local
    hooks:
      - id: whackiest-classify
        name: wHACKiest classify staged changes
        entry: sh -c 'p=$(command -v whackiest-pre-commit) || p="$HOME/.local/share/whackiest/venv/bin/whackiest-pre-commit"; exec "$p" "$@"' --
        language: system
        stages: [pre-commit]
        pass_filenames: false
        always_run: true
        verbose: true
      - id: whackiest-prepare-msg
        name: wHACKiest suggest commit message
        entry: sh -c 'p=$(command -v whackiest-prepare-commit-msg) || p="$HOME/.local/share/whackiest/venv/bin/whackiest-prepare-commit-msg"; exec "$p" "$@"' --
        language: system
        stages: [prepare-commit-msg]
        always_run: true
      - id: whackiest-validate-msg
        name: wHACKiest validate commit message
        entry: sh -c 'p=$(command -v whackiest-commit-msg) || p="$HOME/.local/share/whackiest/venv/bin/whackiest-commit-msg"; exec "$p" "$@"' --
        language: system
        stages: [commit-msg]
        always_run: true
"""

# The hooks as an appendable block for an existing `repos:` list.
PRE_COMMIT_BLOCK = PRE_COMMIT_CONFIG.split("repos:\n", 1)[1]

WHACKIEST_YAML = """\
# wHACKiest Commit settings. Everything is optional; the values shown are the defaults.
# Docs: whackiest-commit/README.md. A typo in a setting name is reported, never ignored.

# Terminal review: terminal (prompt before committing) or off (never prompt)
# review: terminal

# Gemini (the API key lives in ~/.config/whackiest/env or $GEMINI_API_KEY, never here)
# llm_model: gemini-flash-latest   # confirm the model name in Google AI Studio; "" = rules only
# llm_min_confidence: 0.5

# Splitting mixed changes
# remote: origin
# protected_branches: [main, master]
# after_split: stay                # stay | return
# push_from_protected: false

# Decision thresholds (shares of the commit by weight, see docs/design.md)
# share_dominant: 0.70
# share_mixed: 0.15
# noise_max_lines: 5
# min_group_lines: 0

# New frontend components (.tsx, .vue, ...): whack (a feature) | polish
# frontend_new_files_as: whack
"""

STAGE_IDS = ("whackiest-classify", "whackiest-prepare-msg", "whackiest-validate-msg")


assert all(entry_for(s) in PRE_COMMIT_CONFIG for s in ("whackiest-pre-commit", "whackiest-prepare-commit-msg", "whackiest-commit-msg"))
