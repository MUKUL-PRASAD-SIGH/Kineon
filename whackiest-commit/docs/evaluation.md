# Evaluation on real commits (Phase 11)

## The labelled set

[`eval/labels.csv`](../eval/labels.csv): 68 non-merge commits from this repository's history, each given the
prefix a careful reviewer would choose, by reading the subject *and* the changed files. The labels were written
by the assistant that built the tool and have not been reviewed by a second person yet; please spot-check them.
Distribution: whack 28, scribble 16, brainwave 14, unbreak 4, blueprint 3, polish 3. There are no `tune`,
`experiment` or tests-only commits in this history, so those categories are covered by unit tests only.

The classifier never sees the commit message (it would leak the label); `whack replay` gives it exactly what the
hook would have seen: the diff, and the repository as it was before the commit (for the new-dependency check).

```
whack replay .. --labels eval/labels.csv          # from whackiest-commit/
whack replay <any repo> --since 50                 # labels from wHACKiest or conventional-commit prefixes
```

## Results

| Mode | Accuracy |
|---|---|
| Rules only, roadmap defaults | **61.8%** (42/68) |
| Rules only, tuned (`frontend_new_files_as: whack`) | **66.2%** (45/68) |
| Hybrid (Gemini tie-break) | not measured yet: needs the API key (`--llm`) |

Verdicts after tuning: 32 DOMINANT, 36 MIXED (split rate 52.9%), 0 UNKNOWN. Half the commits in this
repository mix kinds of change, which is what the split flow is for.

Confusion after tuning (rows: label, columns: predicted):

```
             whack unbrea polish brainw bluepr scribb checkp
whack           21      4      3      0      0      0      0
unbreak          0      0      0      3      0      0      1
polish           0      0      2      0      0      0      1
brainwave        7      1      0      4      0      2      0
blueprint        0      0      0      1      2      0      0
scribble         0      0      0      0      0     16      0
```

## Tuning (one change at a time, `eval/tune.py`)

Each variant was scored on both halves of the set (even and odd rows); a change was kept only if it did not
hurt either half and helped overall.

| Step | Variants tried | Result |
|---|---|---|
| Point values and keywords | keyword +3, cap 4/8; small-diff +1/+2; new file +6; new file in a source dir +8; symbol +4; guard +2; near-identical +2; refactor shape +3; neutral +1; additions 3:1 +2 | no change helps both halves (best +1 on one half only): **kept** |
| 5-point threshold, 2-point lead | min 4/6, lead 1/3 | equal or worse: **kept 5 and 2** |
| 15% and 70% shares, noise | dominant 0.5/0.6/0.8, mixed 0.10/0.20/0.25, noise 3/10/20 lines | no effect on the predicted category (they change the verdict, not the winner): **kept** |
| Weight formula | `sqrt(lines)` | 60.3%, worse: **kept log2** |
| New frontend components | `frontend_new_files_as: whack` (stylesheets and markup stay polish) | 66.2%, better on both halves: **adopted as the default** |

## The worst-confused pair: brainwave predicted as whack (7 commits)

These are data and model-evaluation scripts in `scripts/` (PADS import, alert export, alignment checks). Their
diffs look like features: new functions, CLI flags, a new file under a source folder. Nothing in a generic
`scripts/` folder says "ML" except a few keywords, which are capped at +6. **Known limitation**, with a
workaround: in an ML-heavy repository give the folder a role in `.whackiest/profile.yaml` (`scripts: ml`), which
adds +4 brainwave to every file in it.

Other recurring misses: modified (not new) frontend files that add a feature are `polish` by rule H9; notebook
fixes are `brainwave` because the `.ipynb` path is a strong ML signal; commits that are mostly tests are
predicted `checkpoint` because tests carry the most weight.

## Regression guard

`tests/test_replay.py::test_accuracy_on_the_labelled_set_does_not_drop_below_the_baseline` replays the labelled
set and fails if accuracy falls below `eval/baseline.json` (`rules_only.accuracy`). It is skipped in a shallow
clone that lacks the commits.
