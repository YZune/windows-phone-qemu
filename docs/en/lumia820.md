# Nokia Lumia 820 (RM-825) · Windows Phone 8 retail

[Project home](../../README.md) · [简体中文](../zh-CN/lumia820.md)

The Hong Kong retail image (`8.0.9903.10`) boots into first-time setup and stops offline at the Nokia warranty step. The screenshot below shows the Traditional Chinese Start screen on a **previously configured local disk**, where Calculator and the three navigation buttons also ran. Some Adreno drawing operations can still stop the screen from updating.

<a href="../screenshots/lumia820-9903-start.png"><img src="../screenshots/lumia820-9903-start.png" height="300" alt="Traditional Chinese Start tiles and the three navigation buttons on a configured Lumia 820"></a>

## Restore the retail disk

Build the shared ARM emulator and obtain an RM-825 `1232.2109.1242.1001` FFU you have permission to use. The Hong Kong FFU used here has SHA-256 `dd9b599f79f8a042716d4695ec92191d1a0d11293883ef76deafe20361f5902c`. Run `mkdir -p downloads guest/firmware`, place the FFU in `downloads/`, and supply `guest/firmware/QEMU_EFI-qcdx.fd` and `guest/firmware/nvram.fd` from the FLUID8660 / QCDX image set (their SHA-256 digests are the two firmware entries in `guest.sha256`). [Build QEMU](build.md) · [Build 9513 guide](qcdx-9513.md) · [QCDX file hashes](../../emulator/qcdx-9513/guest.sha256)

Run these commands from the repository root. The unpacker verifies the FFU’s block hashes and both GPTs before publishing a read-only sparse disk. The ACPI tool reads and checks the original DSDT, then uses `iasl` to build an SSDT for display, power and touch. Use new output paths for the initial extraction.

```sh
brew install acpica
python3.12 emulator/lumia820/unpack_ffu.py \
  downloads/RM825_1232.2109.1242.1001_RETAIL_apac_hong_kong_280_01_99634_prd_signed.ffu \
  guest/images/lumia820-stock.raw
python3.12 emulator/lumia820/prepare_ssdt.py guest/images/lumia820-stock.raw \
  guest/firmware/rm825-9903-qcdx-input.aml
./launchers/lumia820.command --fresh
```

The AML from iASL `20260408` had SHA-256 `1569ec826a1806641201d6709191be6d19aacc707da668f9cac71f449aa805bd`.

## Boot a configured disk and controls

Offline first-time setup finishes installing bundled apps (`PrepinCompleted=1`) before stopping at the Nokia warranty page. Keep the session’s `disk.qcow2` from a `--fresh` run that reached this page. With the guest stopped, open the overlay’s MainOS NTFS partition in an offline editor. In `Windows\System32\config\SOFTWARE`, set the `SkipOOBE` DWORD under `Microsoft\Shell\Oobe` to `1`. The disk prepared with this setting booted to Start in testing.

Place your configured overlay at `runtime/lumia820-configured.qcow2` and keep its backing disk at the path recorded in the overlay. [Offline disk editing options](qcdx-9513.md#edit-the-overlay-offline)

```sh
./launchers/lumia820.command
```

Use the mouse to tap or drag on the `480 × 800` touchscreen. The Cocoa window shows three navigation buttons in both `--fresh` and configured sessions. The buttons use the guest’s built-in HID-over-I²C driver. **Esc** goes back, **F2** opens Start, and **F3** opens Search.

Each launch creates a separate disk layer and NVRAM copy under `runs/`. With `--fresh`, the new layer uses `guest/images/lumia820-stock.raw`. Add `--headless` for QMP inspection, or `--metal` to try the experimental renderer after building the shader. [Optional Metal renderer](build.md#optional-metal-renderer-for-windows-phone-8) · [QMP commands](build.md#start-a-guest-and-inspect-its-screen)
