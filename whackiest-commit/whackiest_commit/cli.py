"""The `whack` command."""

from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

from . import __version__

_PHASES = {"split": 7, "undo-split": 7, "doctor": 10, "replay": 11}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="whack", description="wHACKiest Commit: classify staged changes into the nine prefixes."
    )
    parser.add_argument("--version", action="version", version=f"whack {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="command")
    sub.add_parser("split", help="split the staged changes into one commit per category")
    sub.add_parser("undo-split", help="restore the state from before the last split")
    sub.add_parser("doctor", help="check hooks, key, editor shim, TTY and remote")
    replay = sub.add_parser("replay", help="score past commits of a repository")
    replay.add_argument("repo")
    replay.add_argument("--since", type=int, default=50, metavar="N")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    print(f"whack {args.command}: not implemented yet (roadmap Phase {_PHASES[args.command]})", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
