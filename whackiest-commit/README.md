# wHACKiest Commit

A git hook that reads your staged changes, decides which of the nine wHACKiest categories they belong to,
suggests a `<prefix>: <description>` message you can review and edit in the terminal, and splits commits
that mix several kinds of change into one commit per category. It works fully offline with rules; a
Gemini API key is optional and only sharpens uncertain cases and the wording.

Part 1 of the wHACKiest brownie challenge. Build plan: [`../roadmap.md`](../roadmap.md). Design:
[`docs/design.md`](docs/design.md). Evaluation: [`docs/evaluation.md`](docs/evaluation.md).

## Quick start

```
cd your-repository
/path/to/whackiest-commit/setup.sh        # once per clone; Enter skips the Gemini key
git add -A
git commit                                # review the suggestion, press Enter
```

`setup.sh` needs git and Python 3.10+. It installs the tool into `~/.local/share/whackiest/venv` (with
`pre-commit` and `prompt_toolkit`), links the commands into `~/.local/bin`, asks for an optional Gemini key
(verified, stored in `~/.config/whackiest/env` with mode 600), installs the three hooks and the
`whack-editor` shim in the current repository, and adds `.pre-commit-config.yaml` and `.whackiest.yaml` if
they are missing (commit both). Running it again is harmless. On Windows use WSL or Git Bash.

## The nine prefixes

| Prefix | Purpose | Example |
|---|---|---|
| `whack` | New features | `whack: add google login` |
| `unbreak` | Bug fixes | `unbreak: resolve API timeout issue` |
| `polish` | UI/UX improvements | `polish: improve dashboard layout` |
| `brainwave` | AI/ML implementations | `brainwave: implement prediction pipeline` |
| `experiment` | Experiments and prototypes | `experiment: try graph embeddings` |
| `blueprint` | Architecture and refactoring | `blueprint: split auth into modules` |
| `scribble` | Documentation | `scribble: update installation guide` |
| `tune` | Performance improvements | `tune: cache baseline lookups` |
| `checkpoint` | Testing and validation | `checkpoint: add tests for export` |

Rules enforced by the `commit-msg` hook: one of the nine prefixes, then `: ` and a description of at least
3 characters; first line at most 72 characters; no trailing period; not a bare `update`, `changes`, `wip`,
`misc`, `stuff` or `fix`.

## What happens on `git commit`

```
staged changes
   |  collector: paths, renames, added/removed lines (git diff --staged -z)
   |  safety: secrets redacted, lockfiles/binaries/.env never sent anywhere
   v
per file:  hard overrides H1-H9 (docs, tests, experiments, lockfiles, renames, models, assets, frontend)
           otherwise scoring: path +10/+5, keywords +2 (max +6), rule sets, structure, branch, profile role
           winner needs >= 5 points and a lead of >= 2, else "uncertain" (Gemini may break the tie)
   v
commit:    weight per file = 1 + log2(1 + changed lines)  (lockfiles 2.0); shares by weight, not points
           top share >= 70%  -> DOMINANT: one commit
           two or more real groups -> MIXED: [s]plit / [o]ne commit / [a]bort
           tiny groups (< 15% and <= 5 lines) are noise and fold into the largest group
   v
message:   rules ("whack: add export csv") or Gemini, validated, shown for review:
           [Enter] accept  [e]dit  [r]egenerate  [p]refix  [q]uit
```

Points decide what each *file* is; weights decide how much each file counts in the *commit*. A 1000-line
feature and a 20-line fix come out 67% / 33%, so the fix is not drowned. The full signal tables, with the
reasons for every departure from the original design, are in [`docs/design.md`](docs/design.md).

## Splitting mixed changes

Press `s` in the menu (or run `whack split`). The tool backs up your state
(`refs/whackiest/backup-*`), parks unstaged edits, creates `split/<branch>-<YYYYMMDD-HHMM>`, makes one
commit per category in dependency order (blueprint, whack, unbreak, brainwave, tune, polish, experiment,
checkpoint, scribble), restores your unstaged edits, pushes the branch, and cancels the original commit.
`main` is never moved. When you were on a protected branch (`main`, `master`) nothing is pushed unless
`push_from_protected: true`; the exact push command is printed instead. `whack undo-split` restores exactly
what you had before. `git commit -a` cannot be split inside the hook (git uses a temporary index); stage with
`git add` and run `whack split`.

## Commands

| Command | What it does |
|---|---|
| `whack split [--yes] [--no-push] [--dry-run]` | split the staged changes, one commit per category |
| `whack undo-split [--force]` | restore the state from before the last split |
| `whack profile [--force] [--no-llm] [--show]` | build `.whackiest/profile.yaml` from the README (commit it) |
| `whack doctor [--offline]` | check hooks, key, editor shim, terminal, remote, profile; print fixes |
| `whack install [--direct\|--framework]` / `whack uninstall` | hooks and editor shim for this repository |
| `whack replay <repo> [--since N] [--labels CSV] [--json] [--llm]` | score past commits against their labels |

`WHACKIEST_SKIP=1 git commit ...` bypasses the hooks once. Merges, squashes, amends, rebases,
cherry-picks, `fixup!` and `Revert` commits are skipped automatically.

## Configuration (`.whackiest.yaml`)

All optional; unknown names and wrong types are reported, never ignored. Main settings (defaults shown):

| Setting | Default | Meaning |
|---|---|---|
| `review` | `terminal` | `off` never prompts (the suggestion is written into git's editor) |
| `llm_model` | `gemini-flash-latest` | Gemini model; `""` = rules only. Confirm the name in Google AI Studio |
| `llm_min_confidence` | `0.5` | Gemini tie-break answers below this stay uncertain |
| `share_dominant` / `share_mixed` | `0.70` / `0.15` | DOMINANT and MIXED thresholds |
| `noise_max_lines` / `min_group_lines` | `5` / `0` | noise folding; fold groups smaller than N lines |
| `score_min` / `score_lead` | `5` / `2` | a file's winner needs these points and this lead |
| `remote`, `protected_branches`, `after_split`, `push_from_protected` | `origin`, `[main, master]`, `stay`, `false` | split flow |
| `frontend_new_files_as` | `whack` | new frontend components count as features; `polish` keeps them UI work (stylesheets and markup are always polish) |
| `weight_formula` | `log2` | `sqrt` is the alternative tried in Phase 11 |
| `signal_points` | see design | override single signal points, e.g. `{tune.cache: 5}` |

## Privacy: what is sent to Gemini

Nothing, unless a key is set. With a key: the redacted, trimmed diff (about 12,000 characters at most,
largest hunks first), file paths, the branch name and a short project summary. Never sent: lockfiles,
binaries, generated files, `.env*`, `*.pem`, `*.key`, `secrets*`, `credentials*`. When the diff contains
something that looks like a secret, nothing is sent until you press `c` in the terminal (and then only the
redacted version). The key lives in `~/.config/whackiest/env` (mode 600) or `GEMINI_API_KEY`, is sent only
as the `x-goog-api-key` header, and is never written to the repository or to logs. Tool state lives in
`.git/whackiest/` (analysis cache, approvals, split backups) and `.whackiest/profile.yaml` (committed).

## Troubleshooting

- **"no terminal available"**: you committed from an IDE button or CI without `-m`. Commit from a terminal,
  pass `-m "<prefix>: ..."`, set `review: off`, or `WHACKIEST_SKIP=1`.
- **The editor does not open**: the message was approved in the terminal, so `whack-editor` skips it. Your
  own editor is `git config whackiest.fallbackEditor`.
- **Suggestions never say (Gemini)**: run `whack doctor`; it verifies the key and the model name.
- **Something went wrong after a split**: `whack undo-split`.
- **Anything else**: `whack doctor`, then `whack uninstall` to remove everything.

## Known limitations

- Classification is by file; a file that mixes a feature and a fix goes to its dominant category.
- Edits to existing frontend code are always `polish` by rule H9, even when they add a feature (new
  components count as `whack` by default). This is a recurring source of misses (see the evaluation).
- ML work in generic folders such as `scripts/` often reads as `whack`; a profile role for the folder helps.
- The labelled evaluation set has no `tune`, `experiment` or `checkpoint`-only commits, so those are tested
  only by the unit tests.
- The Windows console path is untested; use WSL or Git Bash.

## Development

```
uv venv --python 3.12 && uv pip install -e '.[dev]'
.venv/bin/pytest                     # about 800 tests, no network (HTTP is mocked or a local fake)
```
