"""The `whack` command."""

from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

from . import __version__



def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="whack", description="wHACKiest Commit: classify staged changes into the nine prefixes."
    )
    parser.add_argument("--version", action="version", version=f"whack {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="command")
    sp = sub.add_parser("split", help="split the staged changes into one commit per category")
    sp.add_argument("--yes", "-y", action="store_true", help="do not ask for confirmation")
    sp.add_argument("--no-push", action="store_true", help="create the commits but do not push")
    sp.add_argument("--dry-run", action="store_true", help="show the plan and change nothing")
    us = sub.add_parser("undo-split", help="restore the state from before the last split")
    us.add_argument("--force", action="store_true", help="restore even if files changed since the split")
    pr = sub.add_parser("profile", help="build or refresh .whackiest/profile.yaml from the README")
    pr.add_argument("--force", action="store_true", help="rebuild even if the README and tree are unchanged")
    pr.add_argument("--no-llm", action="store_true", help="rules only, even when a Gemini key is set")
    pr.add_argument("--show", action="store_true", help="print the saved profile and change nothing")
    inst = sub.add_parser("install", help="install the hooks and the editor shim in this repository")
    mode = inst.add_mutually_exclusive_group()
    mode.add_argument("--direct", action="store_true", help="plain git hooks instead of the pre-commit framework")
    mode.add_argument("--framework", action="store_true", help="require the pre-commit framework")
    sub.add_parser("uninstall", help="remove the hooks and restore the original editor")
    sub.add_parser("verify-key", help="check a Gemini key read from stdin (used by setup.sh)")
    doc = sub.add_parser("doctor", help="check hooks, key, editor shim, TTY and remote")
    doc.add_argument("--offline", action="store_true", help="do not contact Google or the remote")
    replay = sub.add_parser("replay", help="score past commits of a repository")
    replay.add_argument("repo")
    replay.add_argument("--since", type=int, default=50, metavar="N", help="how many recent commits (default 50)")
    replay.add_argument("--labels", metavar="CSV", help="hand-made labels (commit,label); only those commits are replayed")
    replay.add_argument("--json", action="store_true", help="print the report as JSON")
    replay.add_argument("--llm", action="store_true", help="also use Gemini for uncertain files (needs a key; makes real calls)")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    if args.command == "split":
        return _cmd_split(args)
    if args.command == "undo-split":
        return _cmd_undo(args)
    if args.command == "profile":
        return _cmd_profile(args)
    if args.command == "install":
        return _cmd_install(args)
    if args.command == "uninstall":
        return _cmd_uninstall()
    if args.command == "verify-key":
        return _cmd_verify_key()
    if args.command == "doctor":
        return _cmd_doctor(args)
    if args.command == "replay":
        return _cmd_replay(args)
    parser.print_help()
    return 2


def _cmd_split(args) -> int:
    from .analysis import analyze_staged
    from .config import ConfigError, load_config
    from .split import SplitError, split

    try:
        cfg = load_config()
        analysis = analyze_staged(None, cfg)
    except (ConfigError, OSError) as exc:
        print(f"whack split: {exc}", file=sys.stderr)
        return 1
    if analysis is None:
        print("whack split: nothing is staged. Stage your changes with `git add` first.", file=sys.stderr)
        return 1
    if len(analysis.groups) < 2:
        print(f"whack split: nothing to split ({analysis.verdict}: {analysis.groups[0].category if analysis.groups else 'no groups'}).")
        return 0
    print(f"{analysis.verdict}: {len(analysis.groups)} commits would be created:")
    for g in analysis.groups:
        print(f"  {g.message}   [{', '.join(g.files)}]")
    if args.dry_run:
        return 0
    if not args.yes:
        from . import tui

        try:
            term = tui.open_terminal()
        except tui.NoTty:
            print("whack split: no terminal to confirm on; pass --yes to go ahead.", file=sys.stderr)
            return 1
        try:
            if tui.ask(term, "Split now? [y]es / [n]o:", {"y": "yes", "n": "no", "q": "no", "esc": "no"}) != "yes":
                print("Nothing changed.")
                return 1
        finally:
            term.close()
    try:
        result = split(analysis, cfg, push=not args.no_push)
    except SplitError as exc:
        print(f"whack split: {exc}", file=sys.stderr)
        return 1
    print(result.summary().replace(" Original commit cancelled.", ""))
    return 0


def _cmd_undo(args) -> int:
    from .split import SplitError, undo_split

    try:
        print(undo_split(force=args.force))
    except SplitError as exc:
        print(f"whack undo-split: {exc}", file=sys.stderr)
        return 1
    return 0



def _cmd_profile(args) -> int:
    import yaml

    from .config import ConfigError, load_config
    from .gitutil import GitError, repo_root
    from .llm import make_session
    from .profile import ensure_profile, load_profile, profile_file

    try:
        root = repo_root()
        cfg = load_config(root)
    except (GitError, ConfigError, OSError) as exc:
        print(f"whack profile: {exc}", file=sys.stderr)
        return 1
    if args.show:
        saved = load_profile(root)
        if saved is None:
            print("whack profile: no profile yet; run `whack profile`.", file=sys.stderr)
            return 1
        print(yaml.safe_dump(saved.to_dict(), sort_keys=False))
        return 0
    session = None if args.no_llm else make_session(cfg)
    profile, rebuilt = ensure_profile(root, cfg, session, force=args.force)
    path = profile_file(root).relative_to(root)
    if not rebuilt:
        print(f"{path} is up to date (the README and the top-level tree have not changed).")
        return 0
    print(f"Wrote {path} ({profile.generated_by}): {profile.project_type}, {len(profile.roles)} directories.")
    if profile.stale_readme_paths:
        print("The README mentions paths that do not exist: " + ", ".join(profile.stale_readme_paths))
    print("Review it, then commit it: git add .whackiest/profile.yaml")
    return 0


def _cmd_replay(args) -> int:
    from .config import ConfigError, load_config
    from .gitutil import GitError
    from .replay import load_labels, replay, report_json

    try:
        cfg = load_config(args.repo)
        labels = load_labels(args.labels) if args.labels else None
        resolver_for = None
        if args.llm:
            from .analysis import make_resolver
            from .llm import make_session

            session = make_session(cfg)
            if session is None:
                print("whack replay: --llm needs a Gemini key and llm_model; running rules only.", file=sys.stderr)
            else:
                resolver_for = lambda changes: make_resolver(session)  # noqa: E731
        report = replay(args.repo, since=args.since, labels=labels, cfg=cfg, only_labelled=bool(labels), resolver_for=resolver_for)
    except (GitError, ConfigError, OSError, ValueError) as exc:
        print(f"whack replay: {exc}", file=sys.stderr)
        return 1
    print(report_json(report) if args.json else report.format())
    return 0


def _cmd_install(args) -> int:
    from .gitutil import GitError
    from .install import install_repo

    try:
        report = install_repo(mode="framework" if args.framework else "direct" if args.direct else "auto")
    except (GitError, OSError) as exc:
        print(f"whack install: {exc}", file=sys.stderr)
        return 1
    print(f"Installed the wHACKiest hooks ({report.mode}) and the editor shim.")
    for name in report.created:
        print(f"  created {name} (commit it so your teammates get the same setup)")
    for note in report.notes:
        print(f"  note: {note}")
    return 0 if report.ok else 1


def _cmd_uninstall() -> int:
    from .gitutil import GitError
    from .install import uninstall_repo

    try:
        for line in uninstall_repo():
            print(line)
    except (GitError, OSError) as exc:
        print(f"whack uninstall: {exc}", file=sys.stderr)
        return 1
    return 0


def _cmd_verify_key() -> int:
    """Reads the key from stdin. Exit 0 ok, 1 rejected, 2 could not reach Google, 3 key ok but model not found."""
    from .config import ConfigError, load_config
    from .llm import GeminiClient

    key = sys.stdin.readline().strip()
    try:
        cfg = load_config()
    except ConfigError:
        from .config import Config

        cfg = Config()
    kind, detail = GeminiClient(key, cfg.llm_model or "gemini-flash-latest", cfg.llm_timeout_s, 0).verify_status()
    print(detail)
    return {"ok": 0, "rejected": 1, "unreachable": 2, "model": 3}.get(kind, 2)


def _cmd_doctor(args) -> int:
    from .doctor import FAIL, format_report, run_doctor

    checks = run_doctor(offline=args.offline)
    print(format_report(checks))
    return 1 if any(c.status == FAIL for c in checks) else 0


if __name__ == "__main__":
    sys.exit(main())
