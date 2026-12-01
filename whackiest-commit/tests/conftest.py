"""Shared fixtures. Tests never touch real repositories or the real network."""

from __future__ import annotations

import os
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Union

import pytest

from fixture_repos import DOCS_ONLY, ML_PROJECT, WEB_APP


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    """Private HOME and git config; no leaked GIT_*/WHACKIEST_* variables."""
    for key in list(os.environ):
        if key.startswith(("GIT_", "WHACKIEST_", "PRE_COMMIT_")) or key == "GEMINI_API_KEY":
            monkeypatch.delenv(key)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Any internet socket connection or DNS lookup fails the test."""
    real_connect = socket.socket.connect

    def guarded(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            raise RuntimeError(f"network access is blocked in tests (tried {address!r})")
        return real_connect(self, address)

    def blocked(*args, **kwargs):
        raise RuntimeError("network access is blocked in tests (DNS lookup)")

    monkeypatch.setattr(socket.socket, "connect", guarded)
    monkeypatch.setattr(socket.socket, "connect_ex", lambda self, address: guarded(self, address))
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


Content = Union[str, bytes]


@dataclass
class Repo:
    path: Path

    def git(self, *args: str, check: bool = True) -> str:
        proc = subprocess.run(["git", *args], cwd=self.path, capture_output=True, text=True)
        if check and proc.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr}")
        return proc.stdout

    def write(self, rel: str, text: Content) -> Path:
        target = self.path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            target.write_bytes(text)
        else:
            target.write_text(text, encoding="utf-8")
        return target

    def remove(self, rel: str) -> None:
        (self.path / rel).unlink()

    def stage(self, *paths: str) -> None:
        """`git add -A`, so deletions are staged too."""
        self.git("add", "-A", "--", *paths)

    def commit(self, msg: str, verify: bool = False) -> str:
        args = ["commit", "-q", "-m", msg]
        if not verify:
            args.append("--no-verify")
        self.git(*args)
        return self.git("rev-parse", "HEAD").strip()

    def staged_names(self) -> list:
        return [n for n in self.git("diff", "--staged", "--name-only").split("\n") if n]

    def seed(self, files: Dict[str, Content]) -> None:
        for rel, content in files.items():
            self.write(rel, content)
        self.stage(*files)
        self.commit("initial")


@pytest.fixture
def make_repo(tmp_path) -> Callable[..., Repo]:
    """Factory for throwaway git repos with a local user: `make_repo()` or `make_repo('name')`."""

    def factory(name: str = "repo") -> Repo:
        path = tmp_path / name
        path.mkdir()
        repo = Repo(path)
        repo.git("init", "-q", "-b", "main")
        repo.git("config", "user.name", "Test User")
        repo.git("config", "user.email", "test@example.com")
        repo.git("config", "commit.gpgsign", "false")
        return repo

    return factory


@pytest.fixture
def repo(make_repo) -> Repo:
    return make_repo()


def _seeded(make_repo, files) -> Repo:
    r = make_repo()
    r.seed(files)
    return r


@pytest.fixture
def web_app_repo(make_repo) -> Repo:
    return _seeded(make_repo, WEB_APP)


@pytest.fixture
def ml_repo(make_repo) -> Repo:
    return _seeded(make_repo, ML_PROJECT)


@pytest.fixture
def docs_repo(make_repo) -> Repo:
    return _seeded(make_repo, DOCS_ONLY)
