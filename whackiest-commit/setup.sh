#!/usr/bin/env bash
# wHACKiest Commit setup. Run it once in each clone you want to use the tool in:
#
#     cd your-repo && /path/to/whackiest-commit/setup.sh
#
# It installs the tool (and pre-commit, prompt_toolkit) into ~/.local/share/whackiest/venv, asks for an
# optional Gemini API key (Enter skips it: rules only), installs the git hooks and the `whack-editor` shim
# in the current repository, and is safe to run again.
#
# Environment (mostly for tests and CI):
#   WHACKIEST_PYTHON        interpreter to use instead of creating the venv
#   WHACKIEST_SKIP_INSTALL  1 = do not pip install (use WHACKIEST_PYTHON as is)
#   WHACKIEST_HOME          where the venv lives (default ~/.local/share/whackiest)
#   WHACKIEST_PIP_ARGS      extra arguments for pip install
#
# Windows: use WSL or Git Bash (the supported route); there is no setup.ps1.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
say() { printf '%s\n' "$*"; }
die() { printf 'setup: %s\n' "$*" >&2; exit 1; }

command -v git >/dev/null 2>&1 || die "git is not installed. Install git and run this again."
git rev-parse --show-toplevel >/dev/null 2>&1 || die "run this inside the git repository you want to set up."

# ---- Python --------------------------------------------------------------------------------------------------
find_python() {
  for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
      command -v "$candidate"; return 0
    fi
  done
  return 1
}

if [ -n "${WHACKIEST_PYTHON:-}" ]; then
  PY="$WHACKIEST_PYTHON"
else
  BASE_PY="$(find_python)" || die "Python 3.10 or newer is required (python3 --version). Install it and run this again."
  WHACKIEST_HOME="${WHACKIEST_HOME:-$HOME/.local/share/whackiest}"
  if [ "${WHACKIEST_SKIP_INSTALL:-0}" != "1" ]; then
    [ -x "$WHACKIEST_HOME/venv/bin/python" ] || { say "Creating $WHACKIEST_HOME/venv ..."; "$BASE_PY" -m venv "$WHACKIEST_HOME/venv"; }
  fi
  PY="$WHACKIEST_HOME/venv/bin/python"
fi
[ -x "$PY" ] || die "interpreter not found: $PY"

if [ "${WHACKIEST_SKIP_INSTALL:-0}" != "1" ]; then
  say "Installing wHACKiest Commit (pip install) ..."
  # shellcheck disable=SC2086
  "$PY" -m pip install --quiet --upgrade ${WHACKIEST_PIP_ARGS:-} "$HERE" || die "pip install failed (see the message above)."
fi

BIN="$(dirname "$PY")"
export PATH="$BIN:$PATH"
# make the console scripts reachable from every shell (the pre-commit framework calls them by name)
if [ "${WHACKIEST_SKIP_INSTALL:-0}" != "1" ]; then
  mkdir -p "$HOME/.local/bin"
  for name in whack whack-editor whackiest-pre-commit whackiest-prepare-commit-msg whackiest-commit-msg; do
    [ -e "$BIN/$name" ] && ln -sf "$BIN/$name" "$HOME/.local/bin/$name"
  done
  case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) say "NOTE: add $HOME/.local/bin to your PATH (e.g. in ~/.zshrc or ~/.bashrc)." ;; esac
fi

# ---- Gemini key (optional) ----------------------------------------------------------------------------------------
KEY_FILE="$HOME/.config/whackiest/env"
ask_key=1
if [ -s "$KEY_FILE" ] && grep -q '^GEMINI_API_KEY=.' "$KEY_FILE" 2>/dev/null; then
  printf 'A Gemini key is already stored in %s. Replace it? [y/N] ' "$KEY_FILE"
  read -r answer || answer=""
  case "$answer" in y|Y|yes|YES) ;; *) ask_key=0; say "Keeping the stored key." ;; esac
fi
if [ "$ask_key" = "1" ]; then
  printf 'Gemini API key (input hidden; press Enter to skip and use rules only): '
  key=""
  read -r -s key || key=""
  printf '\n'
  if [ -z "$key" ]; then
    say "No key: the tool works with rules only. Run ./setup.sh again any time to add one."
  else
    set +e
    detail="$(printf '%s\n' "$key" | "$PY" -m whackiest_commit.cli verify-key)"
    rc=$?
    set -e
    save=0
    case "$rc" in
      0) say "Key verified."; save=1 ;;
      1) say "That key was rejected by Google ($detail). Not saved; continuing with rules only." ;;
      3) say "Key accepted, but: $detail"; save=1 ;;
      *) printf 'Could not verify the key (%s). Save it anyway? [y/N] ' "$detail"
         read -r answer || answer=""
         case "$answer" in y|Y|yes|YES) save=1 ;; esac ;;
    esac
    if [ "$save" = "1" ]; then
      ( umask 077; mkdir -p "$(dirname "$KEY_FILE")"; printf 'GEMINI_API_KEY=%s\n' "$key" > "$KEY_FILE" )
      chmod 600 "$KEY_FILE"
      say "Stored in $KEY_FILE (mode 600, outside any repository)."
    fi
  fi
  key=""
fi

# ---- hooks, editor shim, templates ---------------------------------------------------------------------------------------
"$PY" -m whackiest_commit.cli install || die "installing the hooks failed (see above)."
say
"$PY" -m whackiest_commit.cli doctor --offline || true
say
say "Done. Make a change, 'git add' it and run 'git commit' to try it."
