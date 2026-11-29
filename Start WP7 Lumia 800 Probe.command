#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
set -eu
umask 077
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$base/tools/wp7-lumia800/probe.py" "$@"
