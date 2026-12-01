# wHACKiest Commit: design (excerpts)

Source: the design conversation shared at <https://claude.ai/share/48c4706f-aa6d-43c5-9df1-ceca606505e7>.
That page is rendered in the browser and cannot be fetched, so these are the parts the team lead
pasted by hand. **They are incomplete**: the hard-override table before H7, the aggregation step
with the worked example, messages, the split flow and the LLM prompts are not included yet.
The text below is verbatim; only the layout (tables) was adapted to Markdown.

`../../roadmap.md` is the build plan that refers to this design.

---

## Excerpt 1: full rule sets for whack, unbreak and tune

### whack (new capability)

| Signal | Points |
|---|---|
| New file under src/ app/ lib/ routes/ api/ services/ controllers/ handlers/ | +5 |
| New route/endpoint (@app.route, @router.get, app.post(, path() | +4 |
| New class, or new public function (not prefixed _) | +3 each, max +6 |
| New CLI command or flag (add_argument, @click.command, .command() | +4 |
| Migration that creates a table or column | +5 |
| New environment variable or config option read in code | +2 |
| Additions outnumber deletions 3:1 and the file existed | +3 |
| New dependency added that no existing file imported before | +2 |
| Commit text or branch contains feature/, feat/, add, implement | +2 |

### unbreak (corrects wrong behaviour)

| Signal | Points |
|---|---|
| Branch starts with fix/, bugfix/, hotfix/ | +3 |
| Diff references an issue: fixes #123, closes #45, resolves | +4 |
| Small diff (< 30 lines), existing file, no new files or public symbols | +3 |
| New guard clause: if x is None, ?., .get( replacing [], isinstance check | +3 |
| New or widened try/except, catch, error handling | +3 |
| Changed comparison or boundary: < to <=, + 1 / - 1, changed constant | +3 |
| Removed lines are replaced by near-identical lines (modification, not addition) | +3 |
| Keywords: fix, bug, crash, timeout, regression, workaround, off-by-one | +2 each, max +6 |
| A test file is also staged and its added lines contain "regression" or reproduce an error | +2 |

### tune (same behaviour, faster or lighter)

| Signal | Points |
|---|---|
| Caching added: cache, memoize, lru_cache, useMemo, React.memo, Redis get/set | +4 |
| DB: index=True, CREATE INDEX, select_related, prefetch_related, bulk_create, LIMIT added, N+1 removal | +5 |
| Batching, pagination, chunk, lazy, debounce, throttle, pool | +3 |
| async/await, Promise.all, parallel, multiprocessing, vectorize added to existing code | +3 |
| Nested loop replaced by dict/set lookup (loop lines removed, in set/dict added) | +4 |
| Filename or text contains perf, benchmark, profil, optimiz, speed | +3 |
| Bundle-size work: code-splitting, dynamic import, compression config | +3 |
| Diff behaviour-neutral: similar added and deleted lines, no new public symbols | +2 |

---

## Excerpt 2: end of the hard overrides, and Step 4 (per-file scoring)

(The excerpt starts in the middle of rule H7.)

> ...block LLM call, warn the developer, ask whether to continue

| # | Rule | Result |
|---|---|---|
| H8 | Binary images and fonts in assets/, static/, public/, ui/ | polish |

### Step 4: Per-file scoring

Each file collects points per category. Highest score wins, but only if it is ≥ 5 points and leads the runner-up by ≥ 2. Otherwise the file is uncertain.

#### Path and extension signals (+10 strong, +5 medium)

| Category | Signals |
|---|---|
| scribble | +10 `*.md`, `*.rst`, `docs/**`, README/CHANGELOG; +5 diff contains only comment or docstring lines |
| checkpoint | +10 `tests/`, `test/`, `__tests__/`, `e2e/`, `cypress/`, `*_test.*`, `test_*.*`, `*.test.*`, `*.spec.*`, `conftest.py`; +5 `pytest.ini`, `jest.config.*`, `.coveragerc`, `fixtures/`, `mocks/` |
| polish | +10 `*.css`, `*.scss`, `*.sass`, `*.less`; +5 `*.html`, `*.svg`, `styles/`, `theme/`, `tailwind.config.*`, `components/ui/`, `*.jsx`/`*.tsx` |
| brainwave | +10 `*.ipynb`, `models/`, `ml/`, `training/`, `inference/`, `datasets/`, `embeddings/`; +5 `requirements*.txt` or `package.json` gaining an ML library |
| experiment | +10 experiment directories; +5 filename contains poc, prototype, experiment, scratch, spike; +3 branch name starts with `experiment/` |
| blueprint | +10 `Dockerfile`, `docker-compose*`, `*.tf`, `.github/workflows/**`, `k8s/`; +5 `config/`, `settings.*`, `tsconfig.json`, `Makefile`; +4 file is a rename with edits |
| tune | +10 filename contains perf, benchmark, cache; +5 migration that only adds an index |
| unbreak | +3 branch name starts with `fix/`, `bugfix/`, `hotfix/`; +3 small diff (< 30 lines) in an existing file with no new files |
| whack | +5 new file under `src/`, `app/`, `lib/`, `routes/`, `api/`, `pages/`, `components/`; +5 migration creating a table; +3 additions outnumber deletions 3:1 |

#### Diff-content keywords (looked up in added lines only, +2 per distinct hit, capped at +6 per category)

| Category | Keywords / patterns |
|---|---|
| unbreak | fix, bug, error, exception, crash, timeout, retry, null/None guard (`if x is None`, `?.`), new try/except, hotfix, regression, off-by-one, patch, workaround |
| whack | new def/class/function, new route/endpoint decorators (`@app.route`, `@router.get`, `app.post(`), feature, implement, add, login, signup |
| polish | className, style=, padding, margin, flex, grid, responsive, @media, theme, animation, transition, aria-, a11y, tooltip, hover |
| brainwave | imports of torch, tensorflow, keras, sklearn, transformers, xgboost, lightgbm, openai, anthropic, langchain; `.fit(`, `.predict(`, train, epoch, embedding, inference, prompt, fine_tune, dataset |
| tune | cache, memoize, lru_cache, index=True, batch, async/await added, parallel, lazy, vectorize, pool, debounce, optimize, benchmark, profil |
| blueprint | refactor, extract, abstract, interface, moved, rename, restructure, module, dependency injection |
| checkpoint | assert, expect(, describe(, it(, @pytest, unittest, mock, fixture |
| experiment | experiment, prototype, poc, wip, hack, try this, TODO: test |
| scribble | docstrings, comment-only changes |

#### Structural signals

- blueprint +4 when added and deleted lines are within 30% of each other and no new public symbols appear (a refactor shape)
- whack +4 when a new file is created and nothing is deleted
- unbreak +2 when the diff is under 10 lines and the file existed before

---

## Implementation notes: how the code reads this design

Written while aligning `scoring.py` / `signals.py` with the excerpts above. Where the excerpts and
`../../roadmap.md` disagree, the roadmap's explicit test rows win.

**Rows listed in both tables fire once.** The unbreak branch (+3), unbreak small diff (+3), whack
new file under a source directory (+5, using the union of both directory lists), whack additions
3:1 (+3) and the migration rows each score once. `tests/test_scoring.py::test_rows_listed_twice_in_the_design_fire_once`
guards this.

**Rows of different kinds stack on purpose.** For example the keyword `cache` (+2, keyword table)
and "caching added" (+4, tune rule set), or "new public symbols" (+3 each) and the keyword
"new def/class/function" (+2). The design lists them separately; the +6 cap applies to keywords only.

**Refinements (deliberate departures):**
- *Small diff / under 10 lines (unbreak +3 / +2)* require at least one removed line and do not apply
  to comment-only edits. Without this a one-line addition to `requirements.txt`, or a reworded
  comment, scores 5 for unbreak and always ties with the real category.
- *Refactor shape (blueprint +4 / tune +2)* needs at least 6 added and 6 removed lines
  (`refactor_min_lines`); a one-line replacement is trivially "within 30%".
- *Additions 3:1 (whack +3)* needs at least 5 added lines.
- *Fix branches* also match `fix-` and `fix_`, not just `fix/`.
- *Caching, DB, batching, async* score when the pattern appears more often in the added lines than
  in the removed lines, so renaming an existing `cached` variable does not count as adding a cache.

**Not used:** the commit message. "Commit text contains add/implement" cannot work in the
`pre-commit` hook (the message does not exist yet) and would leak the label when replaying history
(Phase 11). Only the branch name feeds the `feature/` hint (+2); `fix/` and `experiment/` as in Step 4.
The extra branch hints that an earlier draft had (`docs/`, `perf/`, `refactor/` ...) were removed.

**Cross-file facts** come from `ScoringContext.staged` (a test staged alongside a fix) and
`repo_context.ImportIndex` (one targeted `git grep` at HEAD per module, never a full scan).

**Extensions beyond the web-centric design** (marked `(extension)` in `signals.py`): Swift/Kotlin UI
files and Android resources (polish), Gradle/XcodeGen/pbxproj/pre-commit/.gitignore (blueprint),
dependency manifests without an ML library (blueprint +5), `model*.py`/`train*.py` (brainwave +5).

**H8 (visual assets):** the design excerpt says "in assets/, static/, public/, ui/"; the roadmap
tests `logo.svg` and `font.woff2` at the repository root as `polish`, so overrides match visual
assets by extension anywhere.

**Evidence tags for the whack/unbreak/tune tie-break:** fixes = issue reference, guard, error
handling, boundary change, regression test, repair keywords; capability = new file in a source
directory, route, new symbols, CLI, migration, env var, new dependency; speed = every tune rule
except "behaviour-neutral". Branch names and the "small diff" rows are too weak to count as evidence.

**Still missing from the excerpts** (reconstructed from the roadmap in the sections below as each
phase is built): aggregation text and the worked example (reproduced numerically from the roadmap's
shares, see `tests/test_decision.py`), messages, validator, split flow, prompts, profile.

---

## Reconstructed: messages, validator and hook flow (Phase 5)

*Not in the pasted excerpts; derived from the roadmap and the problem statement
(`wHACKiest.pdf`: nine prefixes with their purposes, format `<prefix>: <description>`).*

**Rule-based message:** `<prefix>: <verb> <what>`. `what` is the first new public symbol of the
group (`export_csv` -> `export csv`), else the file stem (tests lose `test_`/`.spec`, lockfiles
become `dependencies`, `README` stays `readme`), else the deepest informative common directory.
Verbs: whack add, unbreak resolve (`... issue`), polish improve, brainwave update, experiment try,
blueprint refactor, scribble update, tune optimize, checkpoint test; groups made only of new files
use `add` (`checkpoint: add tests for auth`). Cut at a word boundary to 72 characters.

**Validator:** `^(nine prefixes): .+`, first line at most 72, description at least 3 characters,
no trailing period, not a banned word alone (`update changes wip misc stuff fix`). Failure prints the
nine prefixes with the problem statement's meanings and an example. Skipped for merge, squash,
amend, rebase, cherry-pick, `fixup!`, `Revert`, and `WHACKIEST_SKIP=1`.

**Hook flow:** `pre-commit` analyses and writes `.git/whackiest/analysis.json` (keyed by the index
tree hash, so a cache for different staged content is never used) and never blocks. `prepare-commit-msg`
reads the cache (recomputing if stale), writes the suggested first line, a `#` comment block (shares,
verdict, why per file, secret warning) and git's own template. A `-m` message is left alone.
`commit-msg` validates. A bug in the classifier never blocks a commit (the hook reports on stderr and
exits 0); a broken `.whackiest.yaml` does block, with a message naming the bad key.

**MIXED in Phase 5:** the largest group's message is suggested and the groups are printed with a
pointer to `whack split` (Phases 6 and 7 add the menu and the split).

**UNKNOWN:** the heaviest file's best-guess category (`FileScore.leader`) is used and the comment block
says the guess is unconfirmed.

---

## Reconstructed: terminal UI (Phase 6)

**Where it runs:** in `prepare-commit-msg`, only when git is about to open an editor (no `-m`/`-F`).
A message given on the command line is never prompted for, so IDE commit buttons that pass a message
keep working; `commit-msg` still validates it. With `review: off` (config) or `WHACKIEST_REVIEW=off`
nothing prompts and git's own editor flow applies.

**Flow:** MIXED changes first show `[s]plit [o]ne commit [a]bort` with the share table. Then the review
screen: the suggested message, the breakdown with the signals that fired per category, and
`[Enter] accept [e]dit [r]egenerate [p]refix [q]uit`. An invalid message cannot be accepted (the
validator's help is printed and only edit/prefix/quit are offered). `p` lists the nine prefixes and swaps
the prefix, keeping the description. `r` calls the LLM (Phase 8); with rules only it says there is nothing new.
Ctrl+C or `q` abort with exit code 1 and change nothing (only `.git/whackiest/` holds state).

**Terminal access:** the controlling terminal is opened directly because git redirects stdin for hooks and
the `pre-commit` framework captures output. On macOS the real device (`/dev/ttysNNN`, found with `ps`) is
opened instead of `/dev/tty`, because kqueue cannot watch `/dev/tty` and prompt_toolkit then fails with EOF.
Menus read one key without Enter (cbreak); the message line is a prompt_toolkit editor (arrows, backspace,
bracketed paste, unicode). No terminal at all: abort with "Run `git commit` from a terminal, or set
WHACKIEST_SKIP=1".

**`whack-editor`:** the repo-local `core.editor`. After the terminal approval it stores a hash of the
approved first line in `.git/whackiest/approved.json`; the shim skips the editor when the message file still
starts with that line (single use), otherwise it opens `whackiest.fallbackEditor`.

**Windows:** the supported route is WSL or Git Bash (POSIX path above). The `CONIN$`/`CONOUT$` branch exists
but is untested.

---

## Reconstructed: split flow (Phase 7)

**Where:** `whack split [--yes] [--no-push] [--dry-run]` and `[s]plit` in the commit menu. In the hook, the
split runs inside `prepare-commit-msg` and then exits 1, which cancels the original commit; git leaves HEAD
on the new branch and the index clean (verified with a throwaway hook before building).

**Findings that shaped the code**
- `git commit --no-verify` skips `pre-commit` and `commit-msg` but **not** `prepare-commit-msg`; a hook that
  commits would call itself forever. Every nested git command runs with `WHACKIEST_SKIP=1`.
- Hooks run with `GIT_INDEX_FILE` set. For a plain `git commit` it is the real `.git/index` and nested git
  works; for `git commit -a` or with paths it is a temporary index. The inline split refuses that case and
  points to `whack split`.
- `git stash pop` cannot restore unstaged edits to a file that was staged as *new* (add/add conflict against
  the old HEAD). The parked edits are restored as the diff from the stash's index commit (`stash^2`) to the
  stash, applied with `git apply`.
- After `git reset -q`, files staged as new are untracked; a rollback has to remove them before the backup
  can re-add them.

**Protected branches:** the split branch is always new, so `main` is never moved. When the *original* branch
is protected (`main`, `master`) the commits are made but nothing is pushed, and the exact push command is
printed; set `push_from_protected: true` to push the split branch anyway. A protected branch name is never pushed.

**Failure and undo:** any failure after the backup rolls back automatically (backup ref, then
`checkout -f`, `reset --hard`, `stash apply --index`). `whack undo-split` does the same on request, refuses
when files changed since the split or the original branch moved (`--force` overrides), and reports the remote
branch to delete if it was pushed. Metadata lives in `.git/whackiest/splits/*.json`.

**`after_split: return`** goes back to the original branch only when no unstaged edits had to be carried;
otherwise it stays on the split branch rather than risk a conflicting checkout.

---

## Reconstructed: Gemini integration (Phase 8)

**Calls.** A: one batched request that breaks ties for uncertain files (the rule-based top-3 candidates and
their points are given as hints; answers below `llm_min_confidence`, 0.5, leave the file uncertain). B: the
message for each group; it must start with the group's rule-based prefix, so the model writes the wording, the
rules decide the category. C: one repair request after a validation failure, never more. D: the project profile
(Phase 9).

**Safety.** Only `trim_for_llm` output leaves the machine: redacted, trimmed to ~12,000 characters, never
lockfiles, binaries, generated files, `.env`, keys or `secrets*`. The system prompt marks everything inside
`<diff>` as untrusted data, a closing tag inside a diff is neutralised, and the reply is validated regardless:
unknown prefix, wrong prefix for the group, bad JSON, missing field or a failed validation all fall back to the
rule-based message. With secrets found (H7) no request is made until the developer approves in the terminal;
`pre-commit` records `llm: blocked-secrets` and `prepare-commit-msg` asks (`[c]` send the redacted diff,
Enter rules only, `q` quit).

**Failure fallback is silent**: no key, no model, timeout, HTTP error (429/5xx get one retry), bad JSON.
The review screen labels the message `(Gemini)` or `(rules)`.

**Key.** `GEMINI_API_KEY`, then `~/.config/whackiest/env`; sent as the `x-goog-api-key` header, never in a URL.
`WHACKIEST_GEMINI_BASE_URL` redirects the HTTP layer (tests use a local fake). The default model name
`gemini-flash-latest` is an assumption to be confirmed in Google AI Studio (`llm_model`); `GeminiClient.verify()`
(used by setup.sh and `whack doctor`) reports a 404 as "set llm_model".

---

## Reconstructed: project profile (Phase 9)

`whack profile` builds `.whackiest/profile.yaml` from the README and the real tree. **Rules first** (no key
needed): README structure tree, "Tech stack/Built with" and "Features" lists, the depth-2 tree, manifests
(`package.json`, `pyproject.toml`, `requirements.txt`, `Dockerfile`, Gradle, Swift). A directory's role comes
from its name (confidence 0.9), else the README's description of it (0.7), else its contents (0.6). Depth-2
directories get an entry only when their role differs from the parent's. Paths the README lists that are not on
disk go to `stale_readme_paths`.

**Call D** (Gemini) may fill in or change only roles the rules were *not* sure about (confidence below 0.9), only
for directories that exist, only with an allowed role; so text inside a README cannot re-label `tests/`, `docs/`
or `backend/`. Project type, summary and tech stack are validated and length-limited.

**Cache:** `source_hash` = SHA-256 of the README plus the depth-2 tree (noise directories excluded). Unchanged hash:
no rebuild and no Gemini call. **Hand edits:** each entry stores `auto_role`; a `role` that differs (or the
shorthand `dir: role`) is kept on regeneration. The file is meant to be reviewed and committed.

**Use:** the roles reach the scorer as +4 hints (frontend -> polish, ml -> brainwave, tests -> checkpoint,
docs -> scribble, infra -> blueprint, experiments -> experiment; backend and the rest add nothing). A saved profile
is topped up with rule-based roles for directories created since. A short summary (at most 1,200 characters, about
300 tokens) goes to Calls A and B as context.

Types: `web_app ml_ai mobile_app library cli_tool docs_only other`. Roles: `frontend backend ml tests docs infra
experiments data scripts config unknown`.
