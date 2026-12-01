#!/usr/bin/env bash
# Runs the iPhone NeuroSense wrapper on this Mac against core/neurosense/tests/fixtures/python_scores.jsonl and
# expects the same status, reason, score and frequency as the Python backend (within 0.15).
set -euo pipefail
ios_dir=$(cd "$(dirname "$0")" && pwd)
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
out="$ios_dir/build/check"
mkdir -p "$out"
cargo build -q --manifest-path "$ios_dir/../core/neurosense/Cargo.toml" --locked --release --lib \
    --target aarch64-apple-darwin --target-dir "$out/cargo"
[ -d "$ios_dir/build/neurosense-headers" ] || "$ios_dir/build-neurosense.sh"
xcrun swiftc -O -D ON_DEVICE_DEMO -module-name NSCheck -I "$ios_dir/build/neurosense-headers" \
    -L "$out/cargo/aarch64-apple-darwin/release" -lneurosense \
    "$ios_dir"/TremorKit/Sources/TremorKit/*.swift "$ios_dir/TremorTrack/NeuroSense.swift" \
    "$ios_dir/Checks/NeuroSense/main.swift" -o "$out/neurosense-check"
"$out/neurosense-check" "$ios_dir/../core/neurosense/tests/fixtures/python_scores.jsonl"
