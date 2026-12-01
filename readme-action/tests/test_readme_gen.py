import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import readme_gen as g


def mk(tmp, files):
    for n, t in files.items():
        p = tmp / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t)
    return tmp


def test_ml_repo_gets_ml_sections(tmp_path):
    mk(tmp_path, {"requirements.txt": "torch\nscikit-learn\n", "train.py": "x=1",
                  "notebooks/a.ipynb": "{}", "PROBLEM.md": "Train a classifier on a dataset of images. Report accuracy of the model."})
    g.run(tmp_path, "", False)
    r = (tmp_path / "README.md").read_text()
    assert "AI / ML project" in r and "## Datasets" in r and "## Evaluation metrics" in r
    assert "PyTorch" in r


def test_fintech_repo(tmp_path):
    mk(tmp_path, {"app.py": "x", "requirements.txt": "stripe\n",
                  "PROBLEM.md": "A wallet app for payment and transaction ledger with bank transfer."})
    g.run(tmp_path, "", False)
    r = (tmp_path / "README.md").read_text()
    assert "## Security considerations" in r and "## Transaction workflow" in r


def test_existing_text_preserved_and_idempotent(tmp_path):
    old = "# My app\n\nA dashboard web app for tracking things with a frontend.\n\n## Status\n\nHand written.\n"
    mk(tmp_path, {"README.md": old, "app/main.py": "x", "package.json": '{"dependencies":{"react":"1"},"scripts":{"dev":"vite"}}'})
    g.run(tmp_path, "", False)
    r = (tmp_path / "README.md").read_text()
    assert "## Status\n\nHand written." in r and r.startswith("# My app")
    assert r.count(g.START) == 1
    assert g.run(tmp_path, "", True) == 0           # second run changes nothing
    (tmp_path / "newdir").mkdir()
    (tmp_path / "newdir/a.py").write_text("x")
    g.run(tmp_path, "", False)
    assert (tmp_path / "README.md").read_text().count(g.START) == 1


def test_check_mode_does_not_write(tmp_path):
    mk(tmp_path, {"a.py": "x"})
    assert g.run(tmp_path, "", True) == 1
    assert not (tmp_path / "README.md").exists()


def test_legacy_markers_are_replaced_not_duplicated(tmp_path):
    old = f"# X\n\nIntro paragraph that is long enough to count as an intro.\n\n{g.LEGACY[0]}\nold\n{g.LEGACY[1]}\n\n## Mine\n\nkept\n"
    mk(tmp_path, {"README.md": old, "a.py": "x"})
    g.run(tmp_path, "", False)
    r = (tmp_path / "README.md").read_text()
    assert g.LEGACY[0] not in r and r.count(g.START) == 1 and "## Mine\n\nkept" in r


def test_markers_mentioned_in_prose_are_not_a_block(tmp_path):
    # the README explains the marker lines in a sentence; a run on main deleted that sentence
    old = ("# Demo\n\nIntro.\n\n## How it works\n\nGenerated text sits between the lines " + g.START + " and "
           + g.END + ", so nothing else is touched.\n\n## Data\n\nKeep this section.\n")
    mk(tmp_path, {"README.md": old, "app/main.py": "x"})
    g.run(tmp_path, "", False)
    r = (tmp_path / "README.md").read_text(encoding="utf-8")
    for line in old.splitlines():
        assert line in r                                    # every original line survives
    assert r.count("\n" + g.START + "\n") == 1              # one real block, on its own line
    assert g.run(tmp_path, "", True) == 0                   # a second run is a no-op


def test_long_readme_is_kept_whole(tmp_path):
    # files are scanned with a size cap, but the README is written back and must never be cut (main lost its tail)
    old = "# Big\n\nIntro.\n\n## Notes\n\n" + "".join(f"Line {i} with some words to make it long.\n" for i in range(2000))
    mk(tmp_path, {"README.md": old, "app/main.py": "x"})
    g.run(tmp_path, "", False)
    assert "Line 1999 with some words" in (tmp_path / "README.md").read_text(encoding="utf-8")
