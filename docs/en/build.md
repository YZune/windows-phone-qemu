# Build the ARM emulator on macOS

[Project home](../../README.md) · [简体中文](../zh-CN/build.md)

The ARM guests share one patched QEMU on Apple Silicon. Building QEMU requires Apple Clang and the macOS SDK. Install the Apple command line tools with `xcode-select --install` if needed. The build and firmware extraction scripts require Python 3.11 or newer, and the examples use Homebrew `python@3.12`. The launchers and `qmp.py` also work with the Command Line Tools' `python3`, including Python 3.9. Run the commands from the repository root.

The x86 SDK guest uses a stock QEMU package. [SDK x86 guide](sdk-x86.md)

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

This produces `runtime/pc-bios/qcom-adreno-a2xx.metallib`. To select it, use `./launchers/qcdx-9513-metal.command` or pass `--metal` to either Lumia 820 launcher.

## Verify the build

```sh
runtime/qemu-system-arm-wp --version
python3.12 tests/mdp4.py
python3.12 tests/adreno225.py
python3.12 -m unittest discover -s tests -v
```

The hardware tests use QEMU’s qtest interface without guest firmware. They cover MDP4 display commits, Adreno 225 context switches, vertex offsets, address translation, texture sampling and blending. Set `WP8_TEST_QEMU` to test a build installed elsewhere. The unittest suite checks the launchers, documentation and XAP installer. Install a C compiler to run the guest service tests.

## Start a guest and inspect its screen

The Lumia 800 guide includes the additional CERF build. The other two ARM guests use the QEMU build above. [Lumia 800](lumia800.md) · [FLUID8660 build 9513](qcdx-9513.md) · [Lumia 820](lumia820.md)

The launchers print a session directory containing `qmp.sock`. In a second terminal at the repository root, set `run` to that directory. Use coordinates from `0..479` and `0..799` for the `480 × 800` touchscreen. Give `shot` a filename such as `home.png` to save the screenshot inside `$run`.

On WP8, wait for the guest to initialize the `qcdx` display before taking a screenshot. If QEMU reports that `qcdx` has no console during startup, retry `shot` after the display initializes. The example queries state, saves a screenshot, taps, swipes up, sends an F2 key event and closes the session.

```sh
run="runs/9513-EXAMPLE"
python3 emulator/qmp.py "$run" status
python3 emulator/qmp.py "$run" shot home.png
python3 emulator/qmp.py "$run" tap 120 260
python3 emulator/qmp.py "$run" swipe 240 650 240 180
python3 emulator/qmp.py "$run" key f2
python3 emulator/qmp.py "$run" quit
```

For a windowed or `--headless` Lumia 800 session, set `run` to that session directory. `status`, `tap`, `swipe`, `key` (including `f12` for power) and `quit` work the same way. Select the primary display for screenshots.

```sh
python3 emulator/qmp.py "$run" shot home.png --device primary
```
