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

Even with Metal enabled, the CPU handles eligible linear restores and one-to-one RGBA8 triangles sampled at texel centers. This avoids staging the full texture and waiting for the GPU on each strip. Fractional offsets still use bilinear filtering.

With a Metal device, the optional check below compares the pixels and GPU dispatch counts for restores, clipped triangles, red/blue swaps and a quarter-pixel shift. It repeats the draws with Metal verification enabled.

```sh
python3.12 tests/metal.py
```

## Verify the build

```sh
runtime/qemu-system-arm-wp --version
python3.12 tests/mdp4.py
python3.12 tests/adreno225.py
python3.12 tests/touch.py
python3.12 tests/lumia800.py
python3.12 tests/tcg.py
python3.12 tests/cocoa.py /tmp/wp-qemu-build
python3.12 -m unittest discover -s tests -v
```

The hardware tests use qtest and QMP without guest firmware. They cover MDP4 display timing, Adreno command processing, indexed vertices, triangles with NaN positions, address translation, texture sampling, blending and RAM copies. The Adreno tests also check partial DOT3 and DOT4 writes, a NaN in the W component alone and filtered texture tiles of different heights.

Input checks cover delayed USB polls on 9513, axis limits on both USB tablets, and touch interrupts and panel wake on the Lumia 820. A simulated peripheral checks when Lumia 800 timer reads must cross the socket. Set `WP8_TEST_QEMU` to test a build installed elsewhere. The unittest suite checks the launchers, documentation, display table and XAP installer. Install a C compiler to run the guest service tests.

`tests/tcg.py` runs a small ARM program under TCG with host time and again with instruction counting. On pages shared by code and data, the CPU can skip a repeated scan of translated blocks only for regions known to contain no code. The test checks that new code in such a region, an unaligned write and updates to both halves of a Thumb instruction take effect.

`tests/cocoa.py` takes the work directory from `build.py`. It compiles the patched view methods and input queue with a simulated guest clock. Without opening a window, it checks short clicks, coalesced drags, reversals, focus changes during a drag, edge scrolling, automatic release and a full queue. It also checks that separate small gestures stay separate and that scroll inertia cannot interrupt a new drag.

If the window loses focus while you drag, the phone continues to receive movement until you release. If the Mac stops sending events for that drag, QEMU releases the contact after 120 ms. A new press cancels the previous timeout.

Two-finger scrolling keeps its starting point if the window loses focus or the pointer leaves the phone display. Each new scroll event extends the timeout. QEMU releases the contact when the gesture ends or, if macOS stops sending events, after 150 ms of inactivity.

If the guest stops reading touch reports long enough to fill a queue, some input can still be lost. The window and phone controllers keep the rest of a drag already in progress and the most recent contact. Under pressure they can discard a whole older gesture that the guest has yet to see. The WP8 hardware tests cover stalled reads, including a new drag after eight queued taps on the 9513 USB tablet and interleaved navigation keys on the Lumia 820.

To check the macOS input path, open an ARM guest in a window. Switch to another app, then click a button on the phone screen once. Try a short tap, a quick horizontal drag in each direction, a held drag across the screen edge and a second tap after releasing. QMP bypasses this window input path.

In the app list, try short two-finger scrolls in both directions, then click a row. The window translates a swipe into one moving contact and leaves inertia to Windows Phone. For precise scrolling without an explicit end event, the window lifts the contact after a short pause. On the Lumia 800, check that a vertical drag followed by a pause stops sooner than a flick.

To reduce accidental taps, the window accumulates small two-finger movements before pressing. A single scroll event needs 112 phone pixels horizontally or 96 vertically. With continued movement the thresholds drop to 60 and 48 pixels. The phone receives the full displacement once the gesture starts. For finer movements, click and drag. The distance thresholds do not apply to clicks or held drags.

When macOS combines several drag updates, the window can insert a position on the last segment of the path so the phone sees the start of a pan. On the Lumia 800, QEMU leaves 20 ms of guest time after the first inserted vertical position to help the list pick up the start of the drag. Test a slow start followed by a quick drag, a change of direction and a short drag that springs back. The window keeps the requested endpoint. Windows Phone decides whether to turn the page.

Try scrolling toward an edge with the pointer near that edge. The window gives the simulated contact room to move before it touches down. The view tests check 114 pixels of movement from 3 and 80 pixels away from each edge, with the same distance delivered in one event or 19 events.

On a configured Lumia, also let the phone turn off its screen. Tap once to wake it, lift your finger, then swipe up on the lock screen. Repeat after the next timeout. The wake gesture should leave the lock screen in place. When updating an existing build, rebuild the [Lumia 800 peripherals](lumia800.md) for WP7 and regenerate the [9903 display table](lumia820.md#restore-the-retail-disk) for WP8.0.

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
