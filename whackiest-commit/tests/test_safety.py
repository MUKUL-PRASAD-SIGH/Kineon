import random
import re
import string

import pytest

from whackiest_commit.collector import StagedChange, collect
from whackiest_commit.config import Config
from whackiest_commit.safety import (
    is_generated, is_never_send, redact, scan_secrets, shannon_entropy, split_hunks, trim_for_llm,
)

MARK = Config().redaction_marker

# Fake secrets are assembled at runtime so no real-looking token sits in the repo.
AWS = "AKIA" + "IOSFODNN7EXAMPLE"
GITHUB = "gh" + "p_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
SLACK = "xox" + "b-" + "123456789012-abcdefghijklmnop"
SK = "sk-" + "proj-AbCdEfGhIjKlMnOpQrStUvWx"
GOOGLE = "AIza" + "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q"
PEM = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA1234abcd\nzzzz9999\n-----END " + "RSA PRIVATE KEY-----"
_rng = random.Random(7)
RANDOM = "".join(_rng.choice(string.ascii_letters + string.digits) for _ in range(40))


@pytest.mark.parametrize(
    "secret, text",
    [
        (AWS, f"aws_id = '{AWS}'"),
        (AWS, f"+  key: {AWS}"),
        (GITHUB, f"token in url https://x/{GITHUB}"),
        (SLACK, f"hook {SLACK} done"),
        (SK, f"OPENAI={SK}"),
        (GOOGLE, f"url?key={GOOGLE}&x=1"),
        ("MIIEowIBAAKCAQEA1234abcd", f"+{PEM}"),
        ("hunter2hunter2", 'password = "hunter2hunter2"'),
        ("s3cr3tValue99", "DB_SECRET: s3cr3tValue99"),
        ("abcdef123456", 'api_key = "abcdef123456"'),
        ("swordfish99", "postgres://admin:swordfish99@db.internal:5432/app"),
        (RANDOM, f"blob = {RANDOM}"),
        ("tok3nvalue123", '"token": "tok3nvalue123"'),
    ],
)
def test_each_secret_pattern_is_detected_and_replaced(secret, text):
    assert secret in text
    result = redact(text)
    assert result.found and result.kinds
    assert secret not in result.text
    assert MARK in result.text


def test_assignment_keeps_the_key_and_quotes():
    assert redact('password = "hunter2hunter2"').text == f'password = "{MARK}"'
    assert redact("DB_SECRET: s3cr3tValue99").text == f"DB_SECRET: {MARK}"


@pytest.mark.parametrize(
    "clean",
    [
        "def add(a, b):\n    return a + b\n",
        "max_tokens = 1000",
        "password = request.form['password']",
        "token = get_token()",
        'TOKEN_URL = "https://example.com/oauth/token"',
        'secret = "${SECRET_FROM_ENV}"',
        'password = "<your-password>"',
        "sha = 3f786850e387550fdab836ed7e6dc881de23001b",
        "id = 123e4567-e89b-12d3-a456-426614174000",
        "path = /usr/local/share/applications/some-long-directory-name/file",
        "export class TestRunnerConfigurationHandlerFactory {}",
        "see https://github.com/some-org/some-repo-name/pull/1234567",
        'case patientSecret = "patient_secret"',
        "KINEON_MODEL=data/models_synthetic/xgb-fv2-time",
        "let all = \"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_\"",
        "src='data:image/png;base64," + RANDOM + "'",
    ],
)
def test_clean_text_is_unchanged(clean):
    result = redact(clean)
    assert result.text == clean and not result.found


def test_redaction_is_idempotent():
    once = redact(f"x = {AWS}\n").text
    again = redact(once)
    assert again.text == once and not again.found


def test_entropy_helper():
    assert shannon_entropy("aaaa") == 0
    assert shannon_entropy("abcd") == pytest.approx(2.0)


# --- never-send / generated ----------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "package-lock.json", "web/yarn.lock", "poetry.lock", "go.sum", "Cargo.lock", "dist/app.js",
        "src/build/out.js", "static/app.min.js", "app.js.map", ".env", ".env.production", "certs/server.pem",
        "id.key", "config/secrets.yaml", "secrets.json", "credentials", "credentials.json", "logo.png",
        "model.pt", "report.pdf", "node_modules/x/index.js", "id_rsa",
    ],
)
def test_never_send_list(path):
    assert is_never_send(path)


@pytest.mark.parametrize(
    "path", ["src/main.py", "README.md", "env.py", "environment.ts", "docs/secret-santa.md", "builder/run.py"]
)
def test_normal_files_are_sendable(path):
    assert not is_never_send(path)


def test_binary_flag_forces_never_send():
    assert is_never_send("weird.dat", is_binary=True)


def test_is_generated_covers_lockfiles_and_output():
    assert is_generated("a/package-lock.json") and is_generated("dist/x.js") and is_generated("x.map")
    assert not is_generated(".env")


# --- scanning staged changes (drives H7) ---------------------------------------


def test_scan_secrets_flags_files_with_added_secrets(repo):
    repo.write("config.py", f'AWS = "{AWS}"\n')
    repo.write("clean.py", "x = 1\n")
    repo.write("package-lock.json", f'{{"integrity": "sha512-{RANDOM}{RANDOM}"}}\n')
    repo.write(".env", "API_TOKEN=abc123def456ghi789\n")
    repo.stage("config.py", "clean.py", "package-lock.json", ".env")
    found = scan_secrets(collect(repo.path))
    assert set(found) == {"config.py", ".env"}  # lockfile hashes are not secrets
    assert found["config.py"] == ("AWS access key",)


def test_secret_only_in_removed_line_is_not_flagged(repo):
    repo.write("a.py", f'k = "{AWS}"\n')
    repo.stage("a.py")
    repo.commit("c1")
    repo.write("a.py", "k = None\n")
    repo.stage("a.py")
    assert scan_secrets(collect(repo.path)) == {}


# --- trimming for the LLM -------------------------------------------------------


def test_trim_redacts_and_excludes_never_send(repo):
    repo.write("app.py", f'import os\nKEY = "{AWS}"\n')
    repo.write("package-lock.json", '{"name": "lockfile-content-marker"}\n')
    repo.write("logo.png", b"\x89PNG\x00binary")
    repo.write(".env", "TOKEN=zzz999yyy888xxx\n")
    repo.stage("app.py", "package-lock.json", "logo.png", ".env")
    out = trim_for_llm(collect(repo.path))
    assert "### app.py (A)" in out and MARK in out
    assert AWS not in out
    for banned in ("lockfile-content-marker", "logo.png", "package-lock", "zzz999", ".env"):
        assert banned not in out


def test_big_single_file_is_trimmed_under_the_limit_with_summary(repo):
    repo.write("big.py", "".join(f"value_{i} = {i} * 1000  # padding\n" for i in range(2000)))  # ~50k chars
    repo.stage("big.py")
    changes = collect(repo.path)
    assert len(changes[0].patch) > 50_000 - 1000
    out = trim_for_llm(changes)
    assert len(out) <= 12000
    assert "### big.py (A)" in out and "value_0 = 0" in out
    m = re.search(r"\+(\d+) more lines in big\.py", out)
    assert m and 1500 < int(m.group(1)) < 2000


def test_largest_hunks_are_kept_first(repo):
    repo.write("a.py", "".join(f"line {i}\n" for i in range(200)))
    repo.stage("a.py")
    repo.commit("c1")
    lines = [f"line {i}\n" for i in range(200)]
    lines[10] = "SMALL CHANGE\n"
    lines[60:80] = [f"MEDIUM CHANGE {i}\n" for i in range(20)]
    lines[100:140] = [f"BIG CHANGE {i}\n" for i in range(40)]
    repo.write("a.py", "".join(lines))
    repo.stage("a.py")
    changes = collect(repo.path)

    sizes = sorted(len(h) for h in split_hunks(changes[0].patch))
    assert len(sizes) == 3
    # room for the two largest hunks plus headers and the summary line, but not the smallest
    overhead = len("### a.py (M)") + 1 + len("+999999 more lines in a.py") + 1
    cfg = Config(diff_max_chars=sizes[1] + sizes[2] + 2 + overhead + 10)
    out = trim_for_llm(changes, cfg)

    assert len(out) <= cfg.diff_max_chars
    assert "BIG CHANGE 39" in out and "MEDIUM CHANGE 19" in out
    assert "SMALL CHANGE" not in out
    assert "+2 more lines in a.py" in out  # one removed + one added line left out


def test_small_diff_is_untouched_and_has_no_summary(repo):
    repo.write("a.py", "x = 1\n")
    repo.stage("a.py")
    out = trim_for_llm(collect(repo.path))
    assert out == "### a.py (A)\n@@ -0,0 +1 @@\n+x = 1"


def test_rename_header_mentions_both_paths(repo):
    body = "".join(f"row {i}\n" for i in range(20))
    repo.write("old.py", body)
    repo.stage("old.py")
    repo.commit("c1")
    repo.git("mv", "old.py", "new.py")
    out = trim_for_llm(collect(repo.path))
    assert out == "### old.py -> new.py (renamed 100%)"


def test_thousands_of_files_still_respect_the_limit():
    changes = [
        StagedChange(path=f"pkg/module_{i}.py", status="A", lines_added=1, patch="@@ -0,0 +1 @@\n+x = 1")
        for i in range(2000)
    ]
    assert len(trim_for_llm(changes)) <= 12000


def test_split_hunks():
    patch = "@@ -1,2 +1,2 @@\n a\n-b\n+c\n@@ -9 +9 @@\n-x\n+y"
    assert split_hunks(patch) == ["@@ -1,2 +1,2 @@\n a\n-b\n+c", "@@ -9 +9 @@\n-x\n+y"]
    assert split_hunks("") == []
