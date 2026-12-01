# Hand-off to Part 2 (README generator)

Part 2 (`readme-action/` at the repository root) can import these building blocks from the
`whackiest_commit` package (install it with `pip install ./whackiest-commit`):

| Module | Use it for |
|---|---|
| `whackiest_commit.profile` | `build_rule_profile(root)`: project type, tech stack, features, directory roles and stale README paths, with no key. `parse_readme(text)`, `split_sections`, `parse_structure_block`, `read_manifests`, `top_level_tree`, `compute_source_hash` (skip work when nothing relevant changed). |
| `whackiest_commit.llm` | `GeminiClient` (JSON-mode `generateContent`, 5 s timeout, one retry, injectable transport for tests), `load_api_key`, `parse_json_object`, `GeminiClient.verify_status()`. The prompt-injection pattern: wrap repository text in tags, say it is untrusted data, validate every answer. |
| `whackiest_commit.safety` | `redact(text)` before anything leaves the machine; `is_never_send(path)` for lockfiles, binaries and secret files; `trim_for_llm` for size limits. |
| `whackiest_commit.config` | the `.whackiest.yaml` loader pattern (typed, typo-reporting) if Part 2 wants its own settings file. |

Nothing in Part 1 depends on Part 2, and these modules have no dependency on the git hooks.
