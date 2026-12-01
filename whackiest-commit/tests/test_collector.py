import pytest

from whackiest_commit import collector
from whackiest_commit.collector import collect


def by_path(changes):
    return {c.path: c for c in changes}


def test_nothing_staged(repo):
    assert collect(repo.path) == []


def test_added_file_in_a_repo_without_commits(repo):
    repo.write("a.py", "one\ntwo\n")
    repo.stage("a.py")
    [c] = collect(repo.path)
    assert (c.path, c.status, c.old_path, c.similarity) == ("a.py", "A", None, None)
    assert (c.lines_added, c.lines_removed, c.is_binary) == (2, 0, False)
    assert c.added_text == "one\ntwo" and c.removed_text == ""
    assert c.patch.startswith("@@")


def test_modified_file(repo):
    repo.write("a.py", "keep\nold\nkeep2\n")
    repo.stage("a.py")
    repo.commit("c1")
    repo.write("a.py", "keep\nnew1\nnew2\nkeep2\n")
    repo.stage("a.py")
    [c] = collect(repo.path)
    assert (c.status, c.lines_added, c.lines_removed) == ("M", 2, 1)
    assert c.added_text == "new1\nnew2" and c.removed_text == "old"
    assert "+new1" in c.patch and "-old" in c.patch and " keep" in c.patch  # 1 line of context
    assert c.changed_lines == 3 and not c.is_pure_rename


def test_deleted_file(repo):
    repo.write("a.py", "x\ny\n")
    repo.stage("a.py")
    repo.commit("c1")
    repo.remove("a.py")
    repo.stage("a.py")
    [c] = collect(repo.path)
    assert (c.status, c.lines_added, c.lines_removed) == ("D", 0, 2)
    assert c.removed_text == "x\ny" and c.added_text == ""


BODY = "".join(f"line {i} of a reasonably long file\n" for i in range(20))


def test_pure_rename(repo):
    repo.write("old.py", BODY)
    repo.stage("old.py")
    repo.commit("c1")
    repo.git("mv", "old.py", "new.py")
    [c] = collect(repo.path)
    assert (c.status, c.path, c.old_path, c.similarity) == ("R", "new.py", "old.py", 100)
    assert c.changed_lines == 0 and c.is_pure_rename and c.patch == ""


def test_rename_with_edits(repo):
    repo.write("old.py", BODY)
    repo.stage("old.py")
    repo.commit("c1")
    repo.git("mv", "old.py", "new.py")
    repo.write("new.py", BODY.replace("line 3 of", "CHANGED 3 of").replace("line 4 of", "CHANGED 4 of"))
    repo.stage("new.py")
    [c] = collect(repo.path)
    assert (c.status, c.path, c.old_path) == ("R", "new.py", "old.py")
    assert 50 <= c.similarity < 100
    assert (c.lines_added, c.lines_removed) == (2, 2)
    assert "CHANGED 3 of" in c.added_text and "line 3 of" in c.removed_text
    assert not c.is_pure_rename


def test_binary_file(repo):
    repo.write("logo.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00binary\xff\xfe")
    repo.stage("logo.png")
    [c] = collect(repo.path)
    assert c.is_binary and c.status == "A"
    assert (c.lines_added, c.lines_removed, c.added_text, c.patch) == (0, 0, "", "")


def test_filename_with_space(repo):
    repo.write("my notes/read me.txt", "hi\n")
    repo.stage("my notes/read me.txt")
    [c] = collect(repo.path)
    assert c.path == "my notes/read me.txt" and c.added_text == "hi"


def test_non_ascii_filename_and_content(repo):
    repo.write("données/résumé-日本語.md", "café ☕\n")
    repo.stage("données/résumé-日本語.md")
    [c] = collect(repo.path)
    assert c.path == "données/résumé-日本語.md"
    assert c.added_text == "café ☕"


def test_rename_between_odd_names(repo):
    repo.write("a b.py", BODY)
    repo.stage("a b.py")
    repo.commit("c1")
    repo.git("mv", "a b.py", "ü ber.py")
    [c] = collect(repo.path)
    assert (c.old_path, c.path, c.similarity) == ("a b.py", "ü ber.py", 100)


def test_multiple_files_stay_aligned(web_app_repo):
    r = web_app_repo
    r.write("backend/app/auth.py", "def login(user, password):\n    return bool(user)\n")
    r.write("frontend/src/styles.css", "main { margin: 0; }\nbody { color: red; }\n")
    r.write("docs/new.md", "# New\n")
    r.write("logo.png", b"\x89PNG\x00\x01binary")
    r.stage("backend", "frontend", "docs", "logo.png")
    changes = by_path(collect(r.path))
    assert set(changes) == {"backend/app/auth.py", "frontend/src/styles.css", "docs/new.md", "logo.png"}
    assert changes["backend/app/auth.py"].added_text == "    return bool(user)"
    assert changes["frontend/src/styles.css"].added_text == "body { color: red; }"
    assert changes["docs/new.md"].added_text == "# New"
    assert changes["logo.png"].is_binary


def test_content_that_looks_like_a_diff_header_does_not_confuse_the_split(repo):
    repo.write("a.txt", "diff --git a/x b/x\n+++ not a header\n--- nor this\n")
    repo.write("b.txt", "second\n")
    repo.stage("a.txt", "b.txt")
    changes = by_path(collect(repo.path))
    assert changes["a.txt"].added_text == "diff --git a/x b/x\n+++ not a header\n--- nor this"
    assert changes["a.txt"].lines_added == 3
    assert changes["b.txt"].added_text == "second"


def test_fallback_to_per_file_diffs_gives_the_same_result(repo, monkeypatch):
    repo.write("old.py", BODY)
    repo.write("x y.txt", "x\n")
    repo.stage("old.py", "x y.txt")
    repo.commit("c1")
    repo.git("mv", "old.py", "new.py")
    repo.write("x y.txt", "x\nz\n")
    repo.stage("x y.txt")
    expected = collect(repo.path)
    monkeypatch.setattr(collector, "_blocks_from_full_diff", lambda cwd, n: None)
    assert collect(repo.path) == expected


def test_collector_ignores_user_diff_config(repo):
    repo.git("config", "diff.noprefix", "true")
    repo.git("config", "diff.renames", "false")
    repo.write("a.py", "x\n")
    repo.stage("a.py")
    assert collect(repo.path)[0].added_text == "x"


def test_only_staged_part_is_collected(repo):
    repo.write("a.py", "one\n")
    repo.stage("a.py")
    repo.commit("c1")
    repo.write("a.py", "one\ntwo\n")
    repo.stage("a.py")
    repo.write("a.py", "one\ntwo\nunstaged\n")
    [c] = collect(repo.path)
    assert c.added_text == "two"
