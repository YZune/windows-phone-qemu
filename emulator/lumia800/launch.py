#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Start the Lumia 800 retail OS with QEMU TCG and its external peripherals."""

import argparse
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
from tempfile import TemporaryDirectory, mkdtemp
from time import monotonic, sleep, time_ns

from probe import BASE, FIRMWARE, qmp

QEMU = BASE / "runtime/qemu-system-arm-wp"
LEGACY_QEMU = BASE / "runtime/qemu-system-arm-lumia800-interface"
if not QEMU.is_file() and LEGACY_QEMU.is_file():
    QEMU = LEGACY_QEMU
PERIPHERALS = BASE / "runtime/wp7-lumia800-peripherals"
ROM = FIRMWARE / "boot.esco"
if not ROM.is_file():
    # Older local extractions stored the 8862 boot ESCO beside the ZIP.
    legacy_rom = BASE / "downloads/retail-wp7/RM801_13110_prod_331_06_boot.esco"
    if legacy_rom.is_file():
        ROM = legacy_rom
SHARED_BYTES = (512 << 20) + (256 << 10) + 480 * 800 * 4


@dataclass(frozen=True)
class RetailFirmware:
    title: str
    directory: Path
    rom: Path
    run_name: str
    fresh_prefix: str


TANGO = BASE / "guest/firmware/lumia800-wp7-8773"
RETAIL_FIRMWARES = {
    "8862": RetailFirmware(
        title="Windows Phone 7.8", directory=FIRMWARE, rom=ROM,
        run_name="wp7-lumia800-retail", fresh_prefix="wp7-lumia800-ui-",
    ),
    "8773": RetailFirmware(
        title="Windows Phone 7.5 Tango (8773)", directory=TANGO, rom=TANGO / "boot.esco",
        run_name="wp7-lumia800-retail-8773", fresh_prefix="wp7-lumia800-ui-8773-",
    ),
}


def wait_for_socket(endpoint, process, log_path):
    deadline = monotonic() + 15
    while not endpoint.is_socket():
        if process.poll() is not None or monotonic() >= deadline:
            raise RuntimeError(f"未能启动 {endpoint.name}，日志位于 {log_path}")
        sleep(0.05)


def monitor_screens(endpoint, run, times):
    report = {"checkpoints": []}
    with socket.socket(socket.AF_UNIX) as transport:
        transport.settimeout(15)
        transport.connect(str(endpoint))
        with transport.makefile("rwb", buffering=0) as stream:
            report["qemu"] = json.loads(stream.readline())["QMP"]["version"]
            qmp(stream, "qmp_capabilities")
            report["cpu"] = qmp(stream, "query-cpus-fast")[0]["qom-type"]
            report["pointers"] = qmp(stream, "query-mice")
            qmp(stream, "cont")
            start = monotonic()
            for seconds in times:
                sleep(max(0, start + seconds - monotonic()))
                filename = f"screen-{seconds:03d}s.png"
                qmp(stream, "screendump", format="png", filename=str(run / filename))
                status = qmp(stream, "query-status")
                report["checkpoints"].append({"seconds": seconds, "status": status, "file": filename})
                print(f"{seconds} 秒 {run / filename}", flush=True)
            registers = qmp(stream, "human-monitor-command", **{"command-line": "info registers"})
            (run / "registers.txt").write_text(registers)
            (run / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
            qmp(stream, "quit")


def terminate(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def launch(run, display, shift, captures, trace_boot, firmware):
    endpoint = run / "qmp.sock"
    qemu_log = run / "qemu.log"
    helper_log = run / "peripherals-process.log"
    peripheral_log = run / "peripherals.log"
    peripheral_crash = run / "peripherals.log.crash"
    attach = PERIPHERALS / "devices" / run.name
    attach.parent.mkdir(exist_ok=True)
    if not attach.exists() and not attach.is_symlink():
        attach.symlink_to(run, target_is_directory=True)
    if not attach.is_symlink() or attach.resolve() != run:
        raise RuntimeError(f"外设设备目录已被占用 {attach}")
    config = run / "cerf.json"
    if not config.exists():
        device_config = {
            "board": {"id": "nokia_lumia_800_hw_revision_3"},
            "rom": {
                "primary": str(firmware.rom),
                "lumia800_user_area_erase": str(firmware.directory / "userdata-erase.esco"),
            },
            "storage": {"emmc": "emmc.img"},
            "features": {"guest_additions": False},
        }
        config.write_text(json.dumps(device_config, indent=2) + "\n")

    if endpoint.is_socket():
        endpoint.unlink()
    with TemporaryDirectory(prefix="wp7-hardware-", dir="/tmp") as temp:
        shared = Path(temp) / "memory"
        with shared.open("wb") as target:
            target.truncate(SHARED_BYTES)
        hardware = Path(temp) / "peripherals.sock"

        helper_command = [str(PERIPHERALS / "cerf-peripherals"), str(hardware),
                          str(shared), run.name, str(peripheral_log)]
        display_env = {}
        if display == "cocoa":
            # The guest uses a touchscreen, so keep the host pointer visible.
            display = "cocoa,show-cursor=on"
            display_env["WP8_COCOA_NAVIGATION"] = "retail"
            display_env["WP7_CERF_CREDITS"] = "1"
        command = [str(QEMU), "-name", f"Lumia 800 | {firmware.title}",
                   "-M", f"lumia800,peripheral-socket={hardware},shared-file={shared},memory-backend=ram",
                   "-object", f"memory-backend-file,id=ram,size=512M,share=on,mem-path={shared}",
                   "-accel", "tcg,thread=single", "-icount", f"shift={shift}",
                   "-display", display, "-nodefaults", "-nic", "none",
                   "-qmp", f"unix:{endpoint},server=on,wait=off",
                   "-D", str(run / "tcg.log"), "-d", "unimp,guest_errors",
                   "-device", f"loader,file={firmware.directory / 'handoff.bin'},addr=0x03dfe000,force-raw=on,cpu-num=0"]
        if trace_boot:
            command[command.index("unimp,guest_errors")] = "unimp,guest_errors,in_asm"
            command += ["-dfilter", "0x00700000..0x00700020,0x805346a0..0x805346d0"]
        if captures:
            command.append("-S")
        (run / "commands.json").write_text(json.dumps({
            "qemu": command, "peripherals": helper_command, "display_env": display_env,
        }, indent=2) + "\n")
        with helper_log.open("w") as helper_output, qemu_log.open("w") as emulator_output:
            started_at = time_ns()
            helper = subprocess.Popen(helper_command, stdin=subprocess.DEVNULL,
                                      stdout=helper_output, stderr=subprocess.STDOUT)
            clean_exit = False
            try:
                wait_for_socket(hardware, helper, helper_log)
                emulator = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                             stdout=emulator_output, stderr=subprocess.STDOUT,
                                             env=os.environ | display_env)
                try:
                    wait_for_socket(endpoint, emulator, qemu_log)
                    if captures:
                        monitor_screens(endpoint, run, captures)
                    exit_code = emulator.wait()
                    if exit_code:
                        if peripheral_crash.is_file() and peripheral_crash.stat().st_mtime_ns >= started_at:
                            raise RuntimeError(f"Lumia 800 外设进程异常退出，日志位于 {peripheral_crash}")
                        raise RuntimeError(f"QEMU 异常退出（{exit_code}），日志位于 {qemu_log}")
                    clean_exit = True
                finally:
                    terminate(emulator)
            finally:
                if clean_exit:
                    try:
                        helper.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        pass
                terminate(helper)
                if endpoint.is_socket():
                    endpoint.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--os-build", choices=RETAIL_FIRMWARES, default="8862",
                        help="Select Windows Phone 7.8 (8862, default) or 7.5 Tango (8773)")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--fresh", action="store_true", help="Use a new eMMC image")
    parser.add_argument("--trace-boot", action="store_true")
    parser.add_argument("--icount-shift", type=int,
                        help="Override TCG timing (3 for saved sessions in Cocoa, otherwise 4)")
    parser.add_argument("--capture-at", metavar="SECONDS", type=int, nargs="+")
    args = parser.parse_args()
    if args.capture_at and any(t <= 0 for t in args.capture_at):
        parser.error("--capture-at requires positive seconds")
    firmware = RETAIL_FIRMWARES[args.os_build]
    for required in (QEMU, PERIPHERALS / "cerf-peripherals", PERIPHERALS / "db.json", firmware.rom,
                     firmware.directory / "userdata-erase.esco", firmware.directory / "handoff.bin"):
        if not required.is_file():
            parser.exit(1, f"Missing input / 缺少启动文件 {required} (docs/en/lumia800.md, docs/zh-CN/lumia800.md)\n")

    (BASE / "runs").mkdir(exist_ok=True)
    if args.fresh:
        run = Path(mkdtemp(prefix=firmware.fresh_prefix, dir=BASE / "runs"))
    else:
        run = BASE / "runs" / firmware.run_name
        run.mkdir(exist_ok=True)

    print(f"运行目录 {run}", flush=True)
    print("Based on CE Runtime Foundation - https://cerf.cx", flush=True)
    if not args.headless:
        print("窗口底部从左到右为返回（Esc）、开始（F2 或 Home）、搜索（F3）。", flush=True)
        print("F12 模拟电源键。自动熄屏后轻点亮屏，松手后再上滑解锁。", flush=True)
    with (run / ".lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, f"Lumia 800 已在运行 {run}\n")
        shift = args.icount_shift
        if shift is None:
            # Allow more instructions between display ticks during a drag.
            # Keep the original timing for first boot and headless probes.
            shift = 3 if not args.headless and (run / "emmc.img").is_file() else 4
        try:
            launch(run, "none" if args.headless else "cocoa", shift,
                   sorted(set(args.capture_at or [])), args.trace_boot, firmware)
        except KeyboardInterrupt:
            return
        except (OSError, RuntimeError) as error:
            parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    main()
