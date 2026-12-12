# Windows Phone on QEMU

English · [简体中文](README.zh-CN.md)

Run Nokia Lumia 800 and Lumia 820 retail firmware, or a FLUID8660 development image, on an Apple Silicon Mac. This repository contains the QEMU patches, firmware preparation tools and macOS launchers. Bring a copy of the firmware or SDK image you have permission to use.

| Lumia 800 · Windows Phone 7.8 | FLUID8660 · Windows Phone 8 | Lumia 820 · Windows Phone 8 |
| :---: | :---: | :---: |
| <a href="docs/screenshots/lumia800-8862-start.png"><img src="docs/screenshots/lumia800-8862-start.png" height="225" alt="Lumia 800 with Simplified Chinese Start tiles and the three navigation buttons"></a> | <a href="docs/screenshots/qcdx-9513-calculator.png"><img src="docs/screenshots/qcdx-9513-calculator.png" height="225" alt="Calculator showing 42 after entering 6 × 7 on build 9513"></a> | <a href="docs/screenshots/lumia820-9903-start.png"><img src="docs/screenshots/lumia820-9903-start.png" height="225" alt="Traditional Chinese Start tiles on a configured Hong Kong Lumia 820 disk"></a> |

[Tango first-boot welcome screen](docs/screenshots/lumia800-8773-welcome.png) · [x86 SDK Start screen](docs/screenshots/sdk-x86-9903-start.png)

## Choose a guest

| Guest | Verified on Apple Silicon | Setup |
| --- | --- | --- |
| Lumia 800 RM-801 · 7.5 Tango (8773) and 7.8 (8862) | Both retail kernels reach setup and Start. Touch, navigation keys, Simplified Chinese and reboot with the same eMMC were tested. The graphical session uses a separate CERF process. | [Lumia 800 guide](docs/en/lumia800.md) |
| FLUID8660 / QCDX · 8.0.9513.258 | Start, scrolling the app list and Calculator work. The optional navigation service handles Back and Start. The Shell acknowledges Search, but opening the search page is unverified. | [Build 9513 guide](docs/en/qcdx-9513.md) |
| Lumia 820 RM-825 · 8.0.9903.10 | The stock disk reaches setup and stops offline at Nokia warranty registration. On a disk configured with `SkipOOBE` after bundled apps finished installing, Start, Calculator and all three navigation keys worked in testing. Some Adreno drawing can still freeze the display. | [Lumia 820 guide](docs/en/lumia820.md) |
| Lumia 820 RM-825 · 8.10.12393.890 (Lumia Cyan) | The stock disk completed offline setup and reached Start. A configured disk booted back to Start in Cocoa. The app list, Settings, Calculator and Action Center opened in testing. | [Lumia Cyan guide](docs/en/lumia820.md#windows-phone-81-lumia-cyan) |
| Windows Phone 8 SDK · x86 8.0.9903.10 | The SDK image reaches Start using stock PC emulation. | [SDK x86 guide](docs/en/sdk-x86.md) |

## Quick start

Install the Apple command line tools (`xcode-select --install`) if needed. For the ARM guests, run the following from the repository root. The build downloads five pinned source archives. The hardware tests run without phone firmware or the Lumia 800 helper. [Build options, Metal and QMP](docs/en/build.md)

```sh
brew install python@3.12 ninja pkgconf glib pixman libpng libslirp
python3.12 emulator/qemu/build.py /tmp/wp-qemu-build
python3.12 tests/mdp4.py
python3.12 tests/adreno225.py
python3.12 tests/touch.py
python3.12 tests/lumia800.py
python3.12 tests/tcg.py
```

Follow the guide for your guest to prepare its image. For Lumia 800, also build the external peripherals. Then double-click the matching file in `launchers/` or run it from a terminal. For example, to launch Lumia 800 with Windows Phone 7.8 or FLUID8660 with build 9513, use the corresponding command below.

```sh
./launchers/lumia800-wp78.command
./launchers/qcdx-9513.command
```

## Repository layout

| Location | What you will find |
| --- | --- |
| [launchers/](launchers/) | macOS entry points named by guest, including the Lumia 800 kernel probe and the 9513 Metal launcher |
| [emulator/](emulator/) | QEMU builder and ordered patches in `qemu/`, guest-specific code in `lumia800/`, `lumia820/` and `qcdx-9513/`, plus the shared WP8 launcher and QMP tool |
| [docs/en/](docs/en/) · [docs/zh-CN/](docs/zh-CN/) · [docs/screenshots/](docs/screenshots/) | Build and guest guides in both languages, with original captures from emulator sessions |
| [tests/](tests/) | Launcher tests, documentation checks and QEMU graphics register tests |
| [licenses/](licenses/) | License texts and third-party notices |

Local firmware goes in `guest/`, host executables in `runtime/`, and session disks and logs in `runs/`. When reporting a problem, include the guest build, macOS version, renderer and steps to reproduce. Share just the relevant log excerpt.

## License

Original scripts, tests, the WP8 navigation service and documentation use **GPL-2.0-or-later**. QEMU patches follow the license of each upstream file. The optional Lumia 800 peripheral component is subject to the permitted uses and attribution requirements of the **CE Runtime Foundation License 1.1**. [GPL](LICENSE) · [Third-party sources and licenses](docs/en/third-party.md)

Based on CE Runtime Foundation - [https://cerf.cx](https://cerf.cx)
