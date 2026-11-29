# Third-party sources and licenses

[Project home](../../README.md) · [简体中文](../zh-CN/third-party.md)

The project’s original launchers, build and extraction scripts, tests, WP8 navigation service and documentation use the GNU General Public License, version 2 or any later version (**GPL-2.0-or-later**). [GPL text](../../LICENSE)

## QEMU and its build dependencies

The ARM emulator is based on BlueRain-debug’s `qemu-alpha` at `821040b644bf0c78be398bff10cea0d8d243732a`. QEMU as a whole is licensed under GPLv2. Individual files retain their own notices. The patches in `emulator/qemu/patches/` follow the affected files’ licenses. The AArch64 CSSC fix is by Jim MacArthur, and the Lumia 820 HID changes build on BlueRain-debug’s Cypress input work. [Pinned QEMU source](https://github.com/BlueRain-debug/qemu-alpha/tree/821040b644bf0c78be398bff10cea0d8d243732a) · [QEMU licensing](https://www.qemu.org/docs/master/about/license.html)

The Cocoa patches touch Mike Kronenberg’s MIT-licensed display driver. The Lumia 800 patches also touch `target/arm/cpu.h` and `target/arm/tcg/translate-vfp.c`, licensed under LGPL-2.1-or-later and credited to Fabrice Bellard, CodeSourcery, OpenedHand and Linaro. [Cocoa copyright and MIT text](../../licenses/QEMU-Cocoa-MIT.txt) · [LGPL 2.1 text](../../licenses/LGPL-2.1.txt)

The builder fetches DTC, keycodemapdb, Berkeley SoftFloat and TestFloat by commit and verifies their archive hashes. It copies the standard VGA BIOS from the QEMU source archive into the local runtime. Those components and the BIOS retain their upstream licenses. [Source lock](../../emulator/qemu/sources.lock) · [Upstream BIOS notes](https://github.com/BlueRain-debug/qemu-alpha/blob/821040b644bf0c78be398bff10cea0d8d243732a/pc-bios/README)

## CE Runtime Foundation

The optional Lumia 800 peripheral process uses `libCerfCore` at `6961cd1df1135bc08289a799ba8e5d027b42cc07` and its pinned submodules. Its `cerf-hardware.patch`, `peripherals.cpp` and `protocol.h` in `emulator/lumia800/peripherals/` are supplied with that component under CE Runtime Foundation License 1.1. QEMU communicates with it over a local socket. The license defines permitted uses, including noncommercial use, and requires notices when distributing it and credit in the user interface. [CERF 1.1 text and Required Notice](../../licenses/CERF-1.1.txt) · [Pinned source](https://github.com/gweslab/libCerfCore/tree/6961cd1df1135bc08289a799ba8e5d027b42cc07) · [Upstream third-party notices](https://github.com/gweslab/libCerfCore/blob/6961cd1df1135bc08289a799ba8e5d027b42cc07/THIRD_PARTY_NOTICES.md)

Required Notice: Copyright 2019-2026 Yaroslav Kibysh. CE Runtime Foundation - https://cerf.cx

Based on CE Runtime Foundation - [https://cerf.cx](https://cerf.cx)

## Guest images and screenshots

Users supply their own authorized Windows Phone images, Nokia FFU/ESCO files, SDK, QCDX UEFI/NVRAM and ACPI tables derived from firmware. These materials are governed by their respective licenses. The screenshots document emulator sessions. Windows Phone and Nokia interface artwork, names and logos depicted in them belong to their respective rights holders. [Screenshots](../screenshots/)
