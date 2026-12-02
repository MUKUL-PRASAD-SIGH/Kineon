#!/usr/bin/env bash
# Builds the Rust NeuroSense scorer (core/neurosense) for iPhone and the iOS simulator and packages it as
# build/NeuroSense.xcframework for the TremorTrackPatientDemo target. Twin of android/build-neurosense.sh.
# Needs Rust with the iOS targets:  brew install rustup && rustup default stable
#                                   rustup target add aarch64-apple-ios aarch64-apple-ios-sim x86_64-apple-ios
# x86_64-apple-ios is the Intel simulator slice: Xcode builds it for the watch scheme's iPhone app and on Intel Macs.
# Without it the simulator library is Apple silicon only (a warning, not an error).
set -euo pipefail
ios_dir=$(cd "$(dirname "$0")" && pwd)
core="$ios_dir/../core/neurosense"
out="$ios_dir/build"
target_dir="$out/cargo"
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
if ! command -v cargo >/dev/null; then
    # A Mac without Rust can still build the apps from a framework someone already built here.
    [ -d "$out/NeuroSense.xcframework" ] && { echo "warning: cargo not found, using the existing NeuroSense.xcframework"; exit 0; }
    echo "cargo not found: install Rust (see the top of this script)" >&2; exit 1
fi
# Xcode's environment points the compiler at the app's SDK; cargo picks its own per target.
unset SDKROOT IPHONEOS_DEPLOYMENT_TARGET
export IPHONEOS_DEPLOYMENT_TARGET=26.0

targets="aarch64-apple-ios aarch64-apple-ios-sim"
intel_sim=$(rustup target list --installed 2>/dev/null | grep -x x86_64-apple-ios || true)
[ -n "$intel_sim" ] && targets="$targets x86_64-apple-ios" \
    || echo "warning: rustup target x86_64-apple-ios not installed; the simulator library is arm64 only"
for t in $targets; do
    cargo build --manifest-path "$core/Cargo.toml" --locked --release --lib --target "$t" --target-dir "$target_dir"
done
# One simulator library holding every simulator slice built (xcframework wants one library per platform).
sim="$target_dir/ios-simulator/libneurosense.a"
mkdir -p "$(dirname "$sim")"
if [ -n "$intel_sim" ]; then
    lipo -create "$target_dir/aarch64-apple-ios-sim/release/libneurosense.a" \
        "$target_dir/x86_64-apple-ios/release/libneurosense.a" -output "$sim"
else
    cp "$target_dir/aarch64-apple-ios-sim/release/libneurosense.a" "$sim"
fi

headers="$out/neurosense-headers"
rm -rf "$headers" "$out/NeuroSense.xcframework"
mkdir -p "$headers"
cp "$core/include/neurosense.h" "$headers/"
cat > "$headers/module.modulemap" <<'MAP'
module NeuroSenseFFI {
    header "neurosense.h"
    link "neurosense"
    export *
}
MAP
xcodebuild -create-xcframework \
    -library "$target_dir/aarch64-apple-ios/release/libneurosense.a" -headers "$headers" \
    -library "$sim" -headers "$headers" \
    -output "$out/NeuroSense.xcframework" >/dev/null
echo "built $out/NeuroSense.xcframework"
