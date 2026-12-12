# Nokia Lumia 800 (RM-801) · Windows Phone 7.5 and 7.8

[Project home](../../README.md) · [简体中文](../zh-CN/lumia800.md)

QEMU TCG executes the original Windows CE kernel. For an interactive session, a separate CERF process provides the display, touch, interrupts and eMMC. Both tested retail builds reach first-time setup and Start, allow switching to Simplified Chinese and retain the language choice after reboot. Start by building the shared ARM emulator. [Build QEMU](build.md)

| 7.5 Tango · 8773 | 7.8 · 8862 |
| :---: | :---: |
| <a href="../screenshots/lumia800-8773-welcome.png"><img src="../screenshots/lumia800-8773-welcome.png" height="275" alt="Dutch welcome screen with the Windows Phone logo on retail build 8773"></a> | <a href="../screenshots/lumia800-8862-start.png"><img src="../screenshots/lumia800-8862-start.png" height="275" alt="Windows Phone 7.8 Start screen in Simplified Chinese inside a QEMU window"></a> |
| Dutch welcome screen on first boot | Simplified Chinese Start screen after setup |

## Build the peripherals for interactive use

Use CMake 3.25 or later, Ninja, nlohmann-json and libslirp 4.9 or later. The following commands fetch the pinned `libCerfCore` and its submodules, apply the hardware patch and install the helper. Run them from the repository root. [CERF license](../../licenses/CERF-1.1.txt)

If you only want to run the headless 7.8 kernel probe, skip this section; it only needs QEMU and the extracted firmware.

```sh
brew install cmake ninja nlohmann-json libslirp
repo="$PWD"
work=$(mktemp -d /tmp/wp-cerf.XXXXXX)
git clone --no-checkout https://github.com/gweslab/libCerfCore.git "$work/core"
git -C "$work/core" checkout --detach 6961cd1df1135bc08289a799ba8e5d027b42cc07
git -C "$work/core" submodule update --init --recursive
git -C "$work/core" apply "$repo/emulator/lumia800/peripherals/cerf-hardware.patch"
cmake -S "$repo/emulator/lumia800/peripherals" -B "$work/obj" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCERF_SOURCE_DIR="$work/core" \
  -DCMAKE_PREFIX_PATH="$(brew --prefix nlohmann-json);$(brew --prefix libslirp)"
cmake --build "$work/obj"
cmake --install "$work/obj" --prefix "$repo/runtime/wp7-lumia800-peripherals"
```

Two optional tests in the same build directory run without a ROM. The touch test checks a drag that ends before the first payload read, consecutive taps, interleaved contacts and a saturated queue. The graphics test compares the display helper’s row conversions and triangle spans with per-pixel results. It covers cropped rows, channel order, alpha and shared edges.

```sh
cmake --build "$work/obj" --target maxtouch-test lumia800-graphics-test
"$work/obj/maxtouch-test"
"$work/obj/lumia800-graphics-test"
```

Keep `cerf-peripherals` and `db.json` from the same build together. The launcher links each session’s data directory to this installation. The Cocoa window shows the CERF credit under **QEMU → About QEMU**.

## Prepare and launch one firmware version

Run `mkdir -p downloads/retail-wp7` and place your RM-801 retail ZIP there. The extractor checks the archive SHA-1, ESCO CRCs recorded in the Nokia VPL and NK partition bounds, and always writes `userdata-erase.esco` plus the kernel handoff files. Use a new output directory for extraction, and pass `--keep-esco` to retain `boot.esco` for the graphical session.

### Windows Phone 7.8 · France 059M405

The expected ZIP SHA-1 is `c68bf66c8d1f3f509d5a9ed238a48500644078e1` (checked by default; pass `--archive-sha1` for another RM-801 package).

```sh
python3.12 emulator/lumia800/prepare.py \
  downloads/retail-wp7/RM801_059M405_1750.0823.8862.13110_040.zip \
  guest/firmware/lumia800-wp7 --keep-esco
./launchers/lumia800-wp78.command
```

### Windows Phone 7.5 Tango · Netherlands 059N6L4

```sh
python3.12 emulator/lumia800/prepare.py \
  downloads/retail-wp7/RM801_059N6L4_1750.0805.8773.12220_004.zip \
  guest/firmware/lumia800-wp7-8773 \
  --archive-sha1 1ea4bd9897cdb71f7c8bb9638f4d92b7db9f5d57 --keep-esco
./launchers/lumia800-tango.command
```

On an Apple M5 Max, a first Tango boot with a fresh eMMC took about two and a half minutes to reach the Dutch welcome screen.

## Controls and saved sessions

Click or drag on the screen. A two-finger trackpad swipe moves one simulated contact. **Esc** goes back, **F2** or **Home** opens Start, **F3** sends Search, and **F12** presses the power button. If the display is asleep, tap once to wake it, then lift and swipe up. The phone ignores the rest of the wake gesture. Rebuild both QEMU and the external peripherals when upgrading an older installation.

While the screen is on, a pending touch interrupt can wake an idle CPU. If the phone is slow to read the controller during a drag, the controller keeps the press, motion and release separate so the phone can still tell a drag from a tap.

When reopening an existing eMMC image in a window, both 7.5 and 7.8 use `--icount-shift 3`. This gives the guest more CPU instructions between display ticks during a drag. Creating a new eMMC image and running headless still use `--icount-shift 4`. Pass the option explicitly to override the default.

Each launcher reopens and locks its own eMMC directory so only one session uses it at a time: version 7.8 uses `runs/wp7-lumia800-retail/` and Tango uses `runs/wp7-lumia800-retail-8773/`. Add `--fresh` to try first-time setup or run a parallel session on a separate disk, or `--headless` to drive the session over QMP. This headless example saves screenshots at 5 and 30 seconds and then exits. [QMP screen capture and input](build.md#start-a-guest-and-inspect-its-screen)

```sh
./launchers/lumia800-wp78.command --fresh --headless --capture-at 5 30
```

To inspect early kernel boot on 7.8 without CERF or a display, run the standalone probe. It records kernel checkpoints, SMD channels and registers in the printed session directory.

```sh
./launchers/lumia800-probe.command --seconds 6
```

Based on CE Runtime Foundation - [https://cerf.cx](https://cerf.cx)
