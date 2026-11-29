#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Build the fixed-function ARM service without a legacy Phone SDK.
set -eu
if [ "${1:-}" = --help ]; then
    echo "Usage: build.sh OUT/WP8Navigation.exe (optional: WP8_LLVM_BIN)"
    exit 0
fi
output=${1:?Usage: build.sh OUT/WP8Navigation.exe}
case "$output" in /*) ;; *) output="$PWD/$output" ;; esac
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
llvm=${WP8_LLVM_BIN:-}
if [ -z "$llvm" ]; then
    if command -v llvm-dlltool >/dev/null 2>&1; then
        llvm=$(dirname "$(command -v llvm-dlltool)")
    elif command -v brew >/dev/null 2>&1 && [ -x "$(brew --prefix)/opt/llvm/bin/clang" ]; then
        llvm="$(brew --prefix)/opt/llvm/bin"
    else
        llvm=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/native/llvm/bin
    fi
fi
if [ ! -x "$llvm/clang" ]; then
    echo "Set WP8_LLVM_BIN to the LLVM bin directory. See docs/en/qcdx-9513.md." >&2
    exit 1
fi
linker="$llvm/lld-link"
if [ ! -x "$linker" ]; then
    if command -v lld-link >/dev/null 2>&1; then
        linker=$(command -v lld-link)
    elif command -v brew >/dev/null 2>&1; then
        linker="$(brew --prefix)/opt/lld/bin/lld-link"
    fi
fi
mkdir -p "$(dirname "$output")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
if [ -x "$llvm/llvm-dlltool" ]; then
    dlltool=$llvm/llvm-dlltool
else
    ln -s "$llvm/llvm-ar" llvm-dlltool
    dlltool=$PWD/llvm-dlltool
fi
for dll in kernelbase sechost; do
    "$dlltool" -m arm -d "$src/$dll.def" -l "$dll.lib"
done
"$llvm/clang" --target=armv7-pc-windows-msvc -mthumb -Os -ffreestanding \
    -Wall -Wextra -Werror -fno-stack-protector -c "$src/navigation.c" -o navigation.obj
"$linker" /timestamp:0 /machine:arm /entry:entry /nodefaultlib /subsystem:console,6.01 \
    /out:WP8Navigation.exe navigation.obj kernelbase.lib sechost.lib
cp WP8Navigation.exe "$output"
