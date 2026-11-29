#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
set -eu

base=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
exec python3 "$base/emulator/launch_wp8.py" 9513 --metal "$@"
