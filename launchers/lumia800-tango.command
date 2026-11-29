#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
set -eu

base=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
exec python3 "$base/emulator/lumia800/launch.py" "$@" --os-build 8773
