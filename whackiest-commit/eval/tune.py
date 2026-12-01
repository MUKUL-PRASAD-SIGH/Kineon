"""Tuning harness for Phase 11: evaluate config variants against the labelled commits, one change at a time.

    python eval/tune.py            # runs the experiment list below and prints accuracy per variant

Changes are judged on both halves of the labelled set (even / odd rows) so a tweak that only helps the
commits it was designed on is not accepted.
"""

import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from whackiest_commit.collector import collect_commit  # noqa: E402
from whackiest_commit.config import Config  # noqa: E402
from whackiest_commit.decision import analyze  # noqa: E402
from whackiest_commit.replay import load_labels, predicted_category  # noqa: E402
from whackiest_commit.repo_context import ImportIndex  # noqa: E402

REPO = Path(__file__).resolve().parent.parent.parent
LABELS = load_labels(Path(__file__).resolve().parent / "labels.csv")
_CACHE = {}
_INDEX = {}  # one ImportIndex per commit: its git-grep answers are reused across variants


def changes_for(rev):
    if rev not in _CACHE:
        _CACHE[rev] = collect_commit(REPO, rev)
    return _CACHE[rev]


def evaluate(cfg):
    hits, total = [0, 0], [0, 0]
    for i, (rev, label) in enumerate(LABELS.items()):
        changes = changes_for(rev)
        if not changes:
            continue
        decision = analyze(changes, cfg, module_known=_INDEX.setdefault(rev, ImportIndex(REPO, f"{rev}^")))
        pred = predicted_category(decision)
        if pred is None and decision.verdicts:
            big = max(zip(changes, decision.verdicts), key=lambda cv: cv[0].changed_lines)[1]
            pred = big.score.leader if big.score else None
        half = i % 2
        total[half] += 1
        hits[half] += pred == label
    return hits, total


def show(name, cfg):
    hits, total = evaluate(cfg)
    all_hits, all_total = sum(hits), sum(total)
    print(f"{name:<44} all {all_hits}/{all_total} = {100 * all_hits / all_total:5.1f}%   even {hits[0]}/{total[0]}   odd {hits[1]}/{total[1]}")


if __name__ == "__main__":
    base = Config()
    show("baseline", base)
    for v in (4, 6):
        show(f"score_min={v}", replace(base, score_min=v))
    for v in (1, 3):
        show(f"score_lead={v}", replace(base, score_lead=v))
    for v in (0.5, 0.6, 0.8):
        show(f"share_dominant={v}", replace(base, share_dominant=v))
    for v in (0.10, 0.20, 0.25):
        show(f"share_mixed={v}", replace(base, share_mixed=v))
    for v in (3, 10, 20):
        show(f"noise_max_lines={v}", replace(base, noise_max_lines=v))
    show("weight_formula=sqrt", replace(base, weight_formula="sqrt"))
    show("frontend_new_files_as=whack", replace(base, frontend_new_files_as="whack"))
    for v in (2, 3):
        show(f"points_keyword={v}", replace(base, points_keyword=v))
    show("points_keyword_cap=4", replace(base, points_keyword_cap=4))
    show("points_keyword_cap=8", replace(base, points_keyword_cap=8))
    for key, v in [("unbreak.small_diff", 2), ("unbreak.small_diff", 1), ("unbreak.small_edit", 1), ("whack.new_file", 6),
                   ("whack.new_file_dir", 8), ("whack.symbol", 4), ("unbreak.guard", 2), ("unbreak.near_identical", 2),
                   ("blueprint.refactor_shape", 3), ("tune.neutral", 1), ("whack.additions_ratio", 2)]:
        show(f"{key}={v}", replace(base, signal_points={**base.signal_points, key: v}))
