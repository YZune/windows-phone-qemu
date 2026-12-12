#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Build the Windows Phone 8.0 ARMv7 XAP deployment service without a legacy Phone SDK.
set -eu
if [ "${1:-}" = --help ]; then
    echo "Usage: build.sh OUT/WP8XapDeployer.exe (optional: WP8_LLVM_BIN)"
    exit 0
fi
output=${1:?Usage: build.sh OUT/WP8XapDeployer.exe}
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
    echo "Set WP8_LLVM_BIN to the LLVM bin directory. See docs/en/lumia820.md." >&2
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
for dll in kernelbase sechost combase oleaut32 bcrypt; do
    "$dlltool" -m arm -d "$src/$dll.def" -l "$dll.lib"
done
for unit in deployer batch_slot; do
    "$llvm/clang" --target=armv7-pc-windows-msvc -mthumb -Os -ffreestanding -fno-builtin \
        -Wall -Wextra -Werror -fno-stack-protector -I"$src" -c "$src/$unit.c" -o "$unit.obj"
done
"$linker" -timestamp:0 -machine:arm -entry:entry -nodefaultlib -subsystem:windows,6.01 \
    -out:WP8XapDeployer.exe deployer.obj batch_slot.obj kernelbase.lib sechost.lib combase.lib oleaut32.lib bcrypt.lib
cp WP8XapDeployer.exe "$output"
