# AGENTS.md

Apple Silicon macOS emulation stack for Windows Phone 7.5/7.8 (Lumia 800) and Windows Phone 8 (FLUID8660 build 9513, Lumia 820 retail, x86 SDK): ordered QEMU patches, firmware extractors, QMP tooling, and bilingual guides.

## Verification

Run the Python test suite from the repository root after any launcher, script, or documentation change:

```sh
python3.12 -m unittest discover -s tests -v
```

When modifying `emulator/qemu/build.py`, `emulator/qemu/sources.lock`, or `emulator/qemu/patches/`, rebuild into a fresh work directory and pass both qtest hardware checks before finishing:

```sh
(
  wp_qemu_work="$(mktemp -d /tmp/wp-qemu-check.XXXXXX)" &&
  python3.12 emulator/qemu/build.py "$wp_qemu_work" --runtime "$wp_qemu_work/runtime" &&
  export WP8_TEST_QEMU="$wp_qemu_work/runtime/qemu-system-arm-wp" &&
  python3.12 tests/mdp4.py &&
  python3.12 tests/adreno225.py
)
```

## Invariants

- **Paths with spaces**: The checkout path itself may contain spaces (and `tests/test_launchers.py` runs inside `"project with spaces"`). Pass `Path` sequences to `subprocess` and quote every `$var` in POSIX `sh`. Stage `build.py`'s work directory at a space-free, colon-free external path such as `/tmp/wp-qemu-build` (required by QEMU's Meson/Ninja build). Any edit to `build.py`, `sources.lock`, `patches/series`, or a `.patch` file invalidates `.windows-phone-source` and requires a new work directory.
- **Python runtime split**: Build and extraction tools (`emulator/qemu/build.py`, `emulator/lumia800/prepare.py`, `emulator/lumia820/unpack_ffu.py`) require Python 3.11+ (`hashlib.file_digest`; invoke with `python3.12`). Runtime entry points (`launchers/*.command`, `emulator/launch_wp8.py`, `emulator/lumia800/launch.py`, `emulator/lumia800/probe.py`, `emulator/qmp.py`) execute under macOS Command Line Tools `python3`—keep them stdlib-only and Python 3.9-compatible.
- **Patch stack & licensing boundaries**: Patches in `emulator/qemu/patches/series` apply in order with `git apply --whitespace=nowarn` onto the pinned `qemu-alpha` archive in `emulator/qemu/sources.lock` and inherit each target file's upstream license (`GPL-2.0`, `LGPL-2.1-or-later` in `target/arm/`, `MIT` in `ui/cocoa.m`). Keep the Lumia 800 CERF helper (`emulator/lumia800/peripherals/`, **CE Runtime Foundation License 1.1**) isolated across its UNIX socket process boundary, and preserve the exact `Based on CE Runtime Foundation - https://cerf.cx` credit in Cocoa (`WP7_CERF_CREDITS=1`) and CERF-facing docs.
- **Local-only artifacts & read-only base media**: Firmware archives, extracted XIP/FFU/VHD/ACPI files, compiled binaries, and session state belong solely in gitignored directories (`downloads/`, `guest/`, `runtime/`, `runs/`, `build/`, `src/`, `verification/`). Treat `guest/` images as immutable inputs: WP8 launchers create per-session `qcow2` overlays and `nvram.fd` copies under `runs/`, while Lumia 800 locks its per-build eMMC folder (`--fresh` allocates a temporary directory).
- **Bilingual doc parity (`tests/test_docs.py`)**: Update `README.md` + `README.zh-CN.md` and `docs/en/<name>.md` + `docs/zh-CN/<name>.md` together. Every `sh` and `text` code block and `<img>` `src` sequence must match byte-for-byte between English and Chinese; every `docs/screenshots/*.png` must be referenced with non-empty `alt`; every local path and `#heading` fragment must resolve; guest status descriptions must state only observed, verified behavior.

## Context Pointers

- **QEMU build, Metal shader compilation, or QMP automation (`480 × 800` input / screendumps)** → `docs/en/build.md`, `emulator/qemu/build.py`, `emulator/qmp.py`
- **Lumia 800 (WP7.5 Tango `8773` / WP7.8 `8862`, Scorpion TCG, XIP handoff, CERF socket helper)** → `docs/en/lumia800.md`, `emulator/lumia800/`
- **FLUID8660 build 9513 (QCDX UEFI boot, USB tablet, `WP8Navigation.exe` ARMv7 Thumb service)** → `docs/en/qcdx-9513.md`, `emulator/launch_wp8.py`, `emulator/qcdx-9513/`
- **Lumia 820 retail (`8.0.9903.10` FFU unpack, DSDT-to-SSDT `iasl` patch, HID-over-I²C keys, MDP4 / Adreno 225)** → `docs/en/lumia820.md`, `emulator/launch_wp8.py`, `emulator/lumia820/`, `tests/mdp4.py`, `tests/adreno225.py`
- **Windows Phone 8 x86 SDK (`Flash.vhd` on stock `qemu-system-i386`)** → `docs/en/sdk-x86.md`
- **Third-party provenance, copyright notices, and license terms** → `docs/en/third-party.md`, `licenses/`
