# Build the ARM emulator on macOS

[Project home](../../README.md) · [简体中文](../zh-CN/build.md)

The ARM guests share one patched QEMU on Apple Silicon. The builder and firmware extractors require Apple Clang, the macOS SDK and Python 3.11 or newer (the commands below install Homebrew `python@3.12`, since macOS Command Line Tools ships Python 3.9; launchers and `qmp.py` work with `python3`). Install the Apple command line tools with `xcode-select --install` if needed, and run all commands from the repository root.

The x86 SDK guest uses a stock QEMU package instead. [SDK x86 guide](sdk-x86.md)

## Build QEMU and qemu-img

```sh
brew install python@3.12 ninja pkgconf glib pixman libpng libslirp
python3.12 emulator/qemu/build.py /tmp/wp-qemu-build
```

The builder verifies the SHA-256 of five source archives, applies the patches in order and builds the `arm-softmmu` target. It installs `runtime/qemu-system-arm-wp`, `runtime/qemu-img` and `runtime/pc-bios/vgabios-stdvga.bin`. Each launcher selects the hardware for its guest. [Source revisions and hashes](../../emulator/qemu/sources.lock) · [Patch order](../../emulator/qemu/patches/series)

The repository path may contain spaces. Use a dedicated build directory with no spaces or colons. Repeating the command reuses the source tree and Ninja outputs. After changing the builder, source lock or patches, choose a new work directory. Use `--cache DIR` to share archives named `<repository>-<first-ten-commit-characters>.tar.gz` and `--runtime DIR` to change the installation directory. The launchers look in the repository’s `runtime/` directory.

## Optional Metal renderer for Windows Phone 8

Software rendering is the default. To build the experimental Adreno shader, install full Xcode with its Metal Toolchain. If Command Line Tools is the active developer directory, select Xcode for the following commands.

```sh
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer xcrun -sdk macosx --find metal
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer \
  python3.12 emulator/qemu/build.py /tmp/wp-qemu-build --metal
```

This produces `runtime/pc-bios/qcom-adreno-a2xx.metallib`. To select it, use `./launchers/qcdx-9513-metal.command` or `./launchers/lumia820.command --metal`.

## Verify the build

```sh
runtime/qemu-system-arm-wp --version
python3.12 tests/mdp4.py
python3.12 tests/adreno225.py
python3.12 -m unittest discover -s tests
```

The first two Python tests exercise MDP4 display commits and Adreno 225 context switching through QEMU’s qtest interface. They run without guest firmware. Set `WP8_TEST_QEMU` to test an emulator installed elsewhere. The unittest suite checks the launchers and documentation using only Python.

## Start a guest and inspect its screen

The Lumia 800 guide includes the additional CERF build. The other two ARM guests use the QEMU build above. [Lumia 800](lumia800.md) · [FLUID8660 build 9513](qcdx-9513.md) · [Lumia 820](lumia820.md)

The launchers print a session directory containing `qmp.sock`. In a second terminal at the repository root, set `run` to that directory. Coordinates span the `480 × 800` touchscreen (`0..479`, `0..799`), and `shot` accepts a bare `.png` filename saved inside `$run`. For a running WP8 guest, these commands query its state, save a screenshot, tap, swipe up, send a key (`esc`, `f2`, `f3`) and close the session.

```sh
run="runs/9513-EXAMPLE"
python3 emulator/qmp.py "$run" status
python3 emulator/qmp.py "$run" shot home.png
python3 emulator/qmp.py "$run" tap 120 260
python3 emulator/qmp.py "$run" swipe 240 650 240 180
python3 emulator/qmp.py "$run" key f2
python3 emulator/qmp.py "$run" quit
```

For an interactive or `--headless` Lumia 800 session, `status`, `tap`, `swipe`, `key` (including `f12` for power) and `quit` work the same way. Pass `--device primary` when capturing screenshots, since Lumia 800 exposes a single display console rather than WP8’s `qcdx` display ID.

```sh
python3 emulator/qmp.py "$run" shot home.png --device primary
```
