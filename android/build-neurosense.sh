#!/usr/bin/env bash
set -euo pipefail

output_dir=$1
target_dir=$2
android_dir=$(cd "$(dirname "$0")" && pwd)
core="$android_dir/../core/neurosense"
ndk="${ANDROID_NDK_HOME:?Set ANDROID_NDK_HOME to an Android NDK r28 or newer}"

case "$(uname -s)" in
    Linux) host=linux-x86_64 ;;
    Darwin) host=darwin-x86_64 ;;
    *) printf '%s\n' 'The native build supports Linux and macOS hosts.' >&2; exit 1 ;;
esac

cc="$ndk/toolchains/llvm/prebuilt/$host/bin/aarch64-linux-android26-clang"
export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$cc"
cargo build --manifest-path "$core/Cargo.toml" --locked --release --lib \
    --target aarch64-linux-android --target-dir "$target_dir"

mkdir -p "$output_dir/arm64-v8a"
"$cc" -O2 -fPIC -shared -Wl,--exclude-libs,ALL -Wl,-z,defs \
    -I "$core/include" "$android_dir/app/src/main/cpp/neurosense_jni.c" \
    "$target_dir/aarch64-linux-android/release/libneurosense.a" -ldl -lm -llog \
    -o "$output_dir/arm64-v8a/libkineon_neurosense.so"
