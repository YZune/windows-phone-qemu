# Nokia Lumia 820 (RM-825) · Windows Phone 8 and 8.1 retail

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
  guest/firmware/rm825-9903-qcdx-panel.aml
./launchers/lumia820.command --fresh
```

The AML from iASL `20260408` had SHA-256 `b3a68604039f57001d9c12936f12065fe183c23edbd6063527f17d720986ca1e`.

If you already have the stock disk, rebuild QEMU and run just the `prepare_ssdt.py` command above. The new table keeps the primary display controller powered while the phone can still blank and lock the panel. The launcher and XAP installer prefer this table. They can still use `rm825-9903-qcdx-input.aml` if it is the only one installed, but a second wake failed with that older table in testing. Cyan uses its own table.

## Boot a configured disk and controls

Offline first-time setup finishes installing bundled apps (`PrepinCompleted=1`) before stopping at the Nokia warranty page. Keep the session’s `disk.qcow2` from a `--fresh` run that reached this page. With the guest stopped, open the overlay’s MainOS NTFS partition in an offline editor. In `Windows\System32\config\SOFTWARE`, set the `SkipOOBE` DWORD under `Microsoft\Shell\Oobe` to `1`. The disk prepared with this setting booted to Start in testing.

Place your configured overlay at `runtime/lumia820-configured.qcow2` and keep its backing disk at the path recorded in the overlay. [Offline disk editing options](qcdx-9513.md#edit-the-overlay-offline)

```sh
./launchers/lumia820.command
```

Click, drag or swipe with two fingers over the `480 × 800` touchscreen. The Cocoa window shows three navigation buttons in both `--fresh` and configured sessions. The buttons use the guest’s built-in HID-over-I²C driver. **Esc** goes back, **F2** opens Start, and **F3** opens Search.

On both retail versions, **F12** (or **Fn+F12**) presses the power button. If the screen goes to sleep, tap once to wake it. Wait for the lock screen, then swipe up with a new gesture. The wake contact is consumed through release. A configured 9903 disk completed three consecutive idle, wake and unlock cycles with the new display table.

In a window, both versions let the host pace the virtual clock during interaction. For configured 9903 disks, `--headless` and the XAP installer retain `-icount shift=2`.

Each launch creates a separate disk layer and NVRAM copy under `runs/`. With `--fresh`, the new layer uses `guest/images/lumia820-stock.raw`. Pass `--disk <path>` to use a custom configured disk or overlay, `--headless` for QMP inspection, or `--metal` to try the experimental renderer after building the shader. [Optional Metal renderer](build.md#optional-metal-renderer-for-windows-phone-8) · [QMP commands](build.md#start-a-guest-and-inspect-its-screen)

## Install self-compiled XAP packages (WP 8.0)

Use a configured Lumia 820 `8.0.9903.10` disk and 1–32 trusted, self-compiled WP 7.1 or WP 8.0 XAPs with distinct ProductIDs. The installer checks the stock 9903 DSDT. It works on a private copy, leaving the input and its backing chain unchanged. Use a **new** `.qcow2` path outside `guest/` for each output. The launcher probes the actual disk format with `qemu-img`.

Install Python 3.11+, LLVM with `lld-link`, `libhivex` and the three NTFS utilities `ntfsfix`, `ntfscp` and `ntfscat`. The installer builds the ARMv7 service in a temporary directory by default. Set `WP8_LLVM_BIN` to select a toolchain or pass `--deployer` with a template built from the current sources. For dependencies outside `/opt/homebrew` and `/usr/local`, specify `--hivex-lib` and `--ntfs-bin` or set `WP8_HIVEX_LIB` and `WP8_NTFS_BIN`. An invalid selection stops the installation.

```sh
python3.12 emulator/lumia820/install_xap.py \
  --disk runtime/lumia820-configured.qcow2 \
  --output runtime/lumia820-dev.qcow2 \
  path/to/MyApp.xap
./launchers/lumia820.command --disk runtime/lumia820-dev.qcow2
```

**Keep the output for offline development.** It has BCD `nointegritychecks` and `testsigning` enabled, `DeveloperUnlockState=1` and a privileged `WP8XapDeployer` service. The host binds each package's manifest ProductID and SHA-256 to one batch. The service verifies the staged copies and only requests those packages from `PacManSvc`. It leaves unrelated XAPs in Documents alone. The batch log prevents a repeat on reboot.

The installer boots the guest headlessly and waits up to 120 seconds. Increase `--timeout` for slower boots or larger batches. Before publishing the disk, it checks the batch log and compares each installed manifest with the input XAP. With `--stage-only`, the disk contains a pending request. Each new session based on that disk processes the request on first boot, without host verification.

In testing on `8.0.9903.10`, both a self-compiled WP 8.0 XAP (`Pocket Counter`) and a WP 7.1 XAP (`Diag Counter`) deployed offline in a single pass, persisted across cold boot, appeared in the app list, launched into their Silverlight UI, and responded to touch input (`0` → `1` → `2`).

<a href="../screenshots/lumia820-9903-xap.png"><img src="../screenshots/lumia820-9903-xap.png" height="300" alt="Self-compiled Pocket Counter XAP running on Lumia 820 WP 8.0 after two button taps showing 2"></a>

## Windows Phone 8.1 Lumia Cyan

Use the Hong Kong RM-825 retail FFU `3051.50009.1424.0007` (product code `059Q862`). The installed OS version is `8.10.12393.890`. The FFU's SHA-256 is `d1e3f1937fed612dfd150e977e438bb3f4b08c40a7c34bb81504ed429998888b`. Build QEMU with the current patch series and use the same QCDX UEFI and NVRAM inputs listed above. [Build QEMU](build.md) · [Microsoft's Lumia Cyan announcement](https://blogs.windows.com/devices/2014/07/15/lumia-cyan-update/)

Run these commands from the repository root after placing the FFU in `downloads/retail-wp81/` and installing `acpica`. The SSDT uses the DSDT from this FFU.

```sh
python3.12 emulator/lumia820/unpack_ffu.py \
  downloads/retail-wp81/RM825_3051.50009.1424.0007_RETAIL_apac_hong_kong_210_07_442716_prd_signed.ffu \
  guest/images/lumia820-wp81-stock.raw
python3.12 emulator/lumia820/prepare_ssdt.py guest/images/lumia820-wp81-stock.raw \
  guest/firmware/rm825-12393-qcdx-input.aml
./launchers/lumia820-wp81.command --fresh
```

The first boot writes a post-flash marker and restarts the VM. In setup, skip Wi-Fi and choose to sign in to a Microsoft account later. Leave the session running until the bundled apps finish installing. At the final mobile-data prompt, choose **No** to reach Start offline.

<a href="../screenshots/lumia820-12393-start.png"><img src="../screenshots/lumia820-12393-start.png" height="300" alt="Traditional Chinese Start tiles after completing Lumia Cyan setup offline"></a>

To reuse that setup, close the guest and copy its `disk.qcow2` to `runtime/lumia820-wp81-configured.qcow2`. Keep the backing disk at the path recorded in the overlay. Then run `./launchers/lumia820-wp81.command` to boot with a new layer over the configured disk. The launcher enables SDHCI DMA and uses real-time TCG for both disk types. Session disk layers and NVRAM copies live under `runs/820-wp81-*/guest/`.

Software rendering and the experimental `--metal` mode both reached Start on a configured disk. In both modes, touch opened the app list and Calculator, where entering `6 × 7` displayed `42`. **Esc** returned to the app list and **F2** returned to Start. **F3** showed the Search loading screen offline.

On a configured Cyan disk the display went dark after about a minute of inactivity. One tap brought up the lock screen. After unlocking, a swipe opened the app list and **F2** returned to Start.
