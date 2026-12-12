#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Start a Windows Phone 8 or 8.1 guest in an isolated disk overlay on macOS."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
FIRMWARE = ROOT / "guest/firmware"
IMAGES = ROOT / "guest/images"


def tablet_device(qemu):
    """Keep older navigation binaries usable until QEMU is rebuilt."""
    tablet = "usb-tablet,id=pointer,port=2,msos-desc=off"
    options = subprocess.run([qemu, "-device", "usb-tablet,help"], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT)
    if b"windows-phone=" in options.stdout:
        tablet += ",windows-phone=on"
    return tablet


def launch(args):
    wp81 = args.profile == "820-wp81"
    retail = args.profile in ("820", "820-wp81")
    qemu = RUNTIME / "qemu-system-arm-wp"
    legacy = RUNTIME / ("qemu-system-arm-lumia820" if retail else "qemu-system-arm-navigation")
    if not wp81 and not qemu.is_file() and legacy.is_file():
        qemu = legacy
    qemu_img = RUNTIME / "qemu-img"
    for tool in (qemu, qemu_img):
        if not os.access(tool, os.X_OK) or not tool.is_file():
            raise ValueError(f"Missing executable / 缺少可执行文件 {tool} (docs/en/build.md, docs/zh-CN/build.md)")

    if wp81:
        disk = IMAGES / "lumia820-wp81-stock.raw"
        image_format = "raw"
        overlay = RUNTIME / "lumia820-wp81-configured.qcow2"
        ssdt = FIRMWARE / "rm825-12393-qcdx-input.aml"
        title = "Lumia 820 — WP8.1 Retail 12393"
        clock = "2014-08-15T12:00:00"
    elif retail:
        disk = IMAGES / "lumia820-stock.raw"
        image_format = "raw"
        overlay = RUNTIME / "lumia820-configured.qcow2"
        ssdt = FIRMWARE / "rm825-9903-qcdx-panel.aml"
        if not ssdt.is_file():
            ssdt = FIRMWARE / "rm825-9903-qcdx-input.aml"
        title = "Lumia 820 — WP8 Retail 9903"
        clock = "2012-11-08T12:00:00"
    else:
        disk = IMAGES / "8070-M.vhd"
        image_format = "vpc"
        overlay = RUNTIME / "wp8-9513-navigation-keys.qcow2"
        ssdt = FIRMWARE / "qcdx-8070.aml"
        title = "Windows Phone 8 — build 9513"
        clock = "2011-09-07T12:00:00"
    if args.disk is not None:
        if args.fresh:
            raise ValueError("Cannot combine --disk with --fresh / 不能同时使用 --disk 和 --fresh")
        disk = args.disk.resolve()
        configured = True
    else:
        configured = not args.fresh and overlay.is_file()
        if configured:
            disk, image_format = overlay, "qcow2"
    bios = FIRMWARE / "QEMU_EFI-qcdx.fd"
    nvram = FIRMWARE / "nvram.fd"
    if retail and os.environ.get("WP8_RETAIL_NVRAM"):
        nvram = Path(os.environ["WP8_RETAIL_NVRAM"]).resolve()
    files = [disk, bios, nvram, ssdt, RUNTIME / "pc-bios/vgabios-stdvga.bin"]
    if args.metal:
        files.append(RUNTIME / "pc-bios/qcom-adreno-a2xx.metallib")
        title += " (Metal)"
    for path in files:
        if not path.is_file():
            guide = "lumia820" if retail else "qcdx-9513"
            raise ValueError(f"Missing input / 缺少启动文件 {path} (docs/en/{guide}.md, docs/zh-CN/{guide}.md)")
    if args.disk is not None:
        info = json.loads(subprocess.check_output([qemu_img, "info", "--output=json", disk]))
        image_format = info.get("format") if isinstance(info, dict) else None
        if image_format not in ("raw", "qcow2", "vpc"):
            raise ValueError(f"Unsupported --disk format / 不支持的磁盘格式 {image_format!r} ({disk})")

    runs = ROOT / "runs"
    runs.mkdir(exist_ok=True)
    run = Path(mkdtemp(prefix=f"{args.profile}-", dir=runs))
    # Keep the retail run/guest layout used by existing QMP clients.
    if retail:
        run = run / "guest"
        run.mkdir()
    disk_copy = run / ("disk.qcow2" if retail else "sd.qcow2")
    print(run, flush=True)
    subprocess.run([qemu_img, "create", "-q", "-f", "qcow2", "-F", image_format,
                    "-b", disk, disk_copy], check=True)
    shutil.copyfile(nvram, run / "nvram.fd")
    dma = os.environ.get("WP8_RETAIL_SD_DMA", "on") if retail else os.environ.get("WP8_SD_DMA", "on")
    machine = ("virt,winrt=on,highmem=off,gic-version=2,spcr=off,winrt-sp804=off,"
               f"winrt-qcom-timer=on,winrt-qfprom-probe=on,winrt-sdhci-dma={dma},"
               f"winrt-qcdx-probe=on,winrt-qcdx-ssdt={ssdt}")
    command = [str(qemu), "-L", str(RUNTIME / "pc-bios"), "-name", title]
    if retail:
        machine += ",winrt-qcom-cypress-touch=on"
        # 9903 needs the retail A225 ID for Silverlight. Cyan boots to
        # a black screen with that ID in both software and Metal modes.
        chip_id = "0x02020500" if wp81 else "0x02020005"
        command += ["-global", f"qcom-mdp4-probe.gpu-chip-id={chip_id}"]
        for prop in ("hid-over-i2c=on", "x-offset=0", "y-offset=0", "invert-y=off"):
            command += ["-global", f"qcom-msm8660-input.{prop}"]
        # Use the host-paced virtual clock for interactive drags. Keep the
        # configured 9903 headless clock in sync with the XAP installer.
        if configured and not wp81 and args.headless:
            command += ["-icount", "shift=2"]
        # Cyan's first boot writes the post-flash marker and resets the VM.
        if not wp81:
            command += ["-no-reboot"]
        command += ["-no-shutdown"]
    else:
        command += ["-global", "qcom-mdp4-probe.upload-endian-workaround=on",
                    "-device", "usb-kbd,id=kbd,port=1,msos-desc=off,windows-phone=on",
                    "-device", tablet_device(qemu),
                    "-netdev", "user,id=lan,ipv6=off,restrict=on",
                    "-device", "usb-ax88772,id=axnet,netdev=lan,port=3,mac=52:54:00:88:77:70",
                    "-action", "reboot=shutdown,shutdown=poweroff"]
    if args.metal:
        command += ["-global", "qcom-mdp4-probe.metal=on"]
    cores = os.environ.get("WP8_RETAIL_CORES", "1") if retail else "1"
    command += ["-M", machine, "-cpu", "cortex-a15", "-accel", "tcg,thread=single",
                "-smp", cores, "-m", "1G", "-bios", str(bios),
                "-drive", f"if=pflash,unit=1,format=raw,file={run}/nvram.fd",
                "-rtc", f"base={clock},clock=vm", "-drive", f"if=sd,file={disk_copy},format=qcow2",
                "-device", "VGA,xres=480,yres=800,width-mm=60,height-mm=100",
                "-global", "qcom-mdp4-probe.boot-lcdc=on", "-object", "rng-builtin,id=host-rng",
                "-device", "virtio-rng-device,rng=host-rng", "-nic", "none",
                "-serial", f"file:{run}/serial.log", "-monitor", "none",
                "-display", "none" if args.headless else "cocoa,show-cursor=on",
                "-qmp", f"unix:{run}/qmp.sock,server=on,wait=off", "-pidfile", f"{run}/qemu.pid"]
    env = os.environ.copy()
    for name in ("WP8_COCOA_DISPLAY", "WP8_COCOA_NAVIGATION"):
        env.pop(name, None)
    if not args.headless:
        env["WP8_COCOA_DISPLAY"] = "qcdx"
        if retail or configured:
            env["WP8_COCOA_NAVIGATION"] = "retail" if retail else "1"
            print("窗口底部从左到右为返回（Esc）、开始（F2）、搜索（F3）。", flush=True)
        if retail:
            print("F12 模拟电源键。自动熄屏后轻点亮屏，松手后再上滑解锁。", flush=True)
    with (run / "qemu.log").open("w") as log:
        os.dup2(log.fileno(), 2)
        os.execve(qemu, command, env)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("9513", "820", "820-wp81"))
    parser.add_argument("--fresh", action="store_true", help="Use the original disk as the overlay base")
    parser.add_argument("--disk", type=Path, help="Use a custom raw, qcow2 or VHD disk as the backing image")
    parser.add_argument("--headless", action="store_true", help="Run without the Cocoa window")
    parser.add_argument("--metal", action="store_true", help="Use the experimental Metal renderer")
    try:
        launch(parser.parse_args())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
