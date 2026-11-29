#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the Lumia 800 Windows CE kernel probe and collect QEMU evidence."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import socket
from struct import unpack_from
import subprocess
from tempfile import TemporaryDirectory, mkdtemp
from time import monotonic, sleep

BASE = Path(__file__).resolve().parents[2]
FIRMWARE = BASE / "guest/firmware/lumia800-wp7"
QEMU = BASE / "runtime/qemu-system-arm-wp"
LEGACY_QEMU = BASE / "runtime/qemu-system-arm-lumia800"
if not QEMU.is_file() and LEGACY_QEMU.is_file():
    QEMU = LEGACY_QEMU
SMEM = 0x00100000
SMEM_SIZE = 0x00100000


def qmp(stream, name, **arguments):
    stream.write((json.dumps({"execute": name, "arguments": arguments}) + "\n").encode())
    while line := stream.readline():
        reply = json.loads(line)
        if "error" in reply:
            raise RuntimeError(f'{name} returned {reply["error"]["desc"]}')
        if "return" in reply:
            return reply["return"]
    raise RuntimeError("QEMU closed the monitor connection")


def channels(memory):
    entries = {}
    for number in range(512):
        active, offset, size, _ = unpack_from("<4I", memory, 0xD0 + 16 * number)
        if active == 1 and size and offset + size <= len(memory):
            entries[number] = memory[offset:offset + size]
    result = []
    table = entries.get(13, b"")
    for offset in range(0, min(len(table), 64 * 32) - 31, 32):
        name, ident, _, refs = unpack_from("<20sIII", table, offset)
        channel = entries.get(14 + ident, b"")
        if not refs or ident >= 64 or len(channel) < 40:
            continue
        app_state, tail, head, modem_state = unpack_from("<I8x3I", channel)
        row = {"name": name.partition(b"\0")[0].decode("ascii", "replace"), "cid": ident,
               "app_state": app_state, "modem_state": modem_state}
        fifo = entries.get(338 + ident, b"")
        half = len(fifo) // 2
        if len(fifo) % 2 == 0 and head < half and tail < half:
            pending = (head - tail) % half
            row["pending_app_bytes"] = pending
            if row["name"].startswith("DAL0") and pending >= 20:
                header = (fifo[tail:half] + fifo[:tail])[:20]
                framing, message, _, _, argument = unpack_from("<5I", header)
                if framing >> 16 & 0xFF == 0x11 and message >> 24 == 1:
                    row["pending_attach_device"] = f"0x{argument:08x}"
        result.append(row)
    return result


def capture(run, seconds):
    trace = run / "tcg.log"
    dump = run / "smem.bin"
    meta = json.loads((FIRMWARE / "image.json").read_text())
    xip = FIRMWARE / "nk.xip"
    if sha256(xip.read_bytes()).hexdigest() != meta["xip"]["sha256"]:
        raise RuntimeError("NK XIP differs from the verified firmware extraction")
    addresses = {"nk.xip": meta["xip"]["load_pa"], "oal-args.bin": "0xff000",
                 "smem.bin": "0x100000", "handoff.bin": "0x3dfe000"}
    with TemporaryDirectory(prefix="wp7-qmp-", dir="/tmp") as socket_directory:
        monitor = Path(socket_directory) / "qmp.sock"
        command = [str(QEMU), "-M", "lumia800", "-accel", "tcg,thread=single",
                   "-display", "none", "-nodefaults", "-nic", "none", "-S",
                   "-no-reboot", "-no-shutdown", "-qmp", f"unix:{monitor},server=on,wait=off",
                   "-D", str(trace), "-d", "in_asm,unimp,guest_errors",
                   "-dfilter", "0x700000..0xb33bff,0x80500000..0x80933bff,"
                   "0x3dfe000..0x3dfe010,0xffff0000..0xffff0040,0xef800000..0xefffffff"]
        for name, address in addresses.items():
            options = f"loader,file={FIRMWARE / name},addr={address},force-raw=on"
            command += ["-device", options + (",cpu-num=0" if name == "handoff.bin" else "")]
        (run / "command.json").write_text(json.dumps(command, indent=2) + "\n")
        with (run / "qemu.log").open("w") as log, socket.socket(socket.AF_UNIX) as sock:
            vm = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            try:
                deadline = monotonic() + 6
                while True:
                    try:
                        sock.connect(str(monitor))
                        break
                    except (FileNotFoundError, ConnectionRefusedError):
                        if vm.poll() is not None or monotonic() >= deadline:
                            raise RuntimeError(f"QMP endpoint unavailable. See {run / 'qemu.log'}") from None
                        sleep(0.025)
                sock.settimeout(6)
                with sock.makefile("rwb", buffering=0) as stream:
                    version = json.loads(stream.readline())["QMP"]["version"]
                    qmp(stream, "qmp_capabilities")
                    qmp(stream, "cont")
                    sleep(seconds)
                    status = qmp(stream, "query-status")
                    qmp(stream, "stop")
                    cpu = qmp(stream, "query-cpus-fast")[0]
                    registers = qmp(stream, "human-monitor-command", **{"command-line": "info registers"})
                    memory_map = qmp(stream, "human-monitor-command", **{"command-line": "info mtree"})
                    qmp(stream, "pmemsave", val=SMEM, size=SMEM_SIZE, filename=str(dump))
                    try:
                        qmp(stream, "screendump", filename=str(run / "screen.png"), format="png")
                        display = {"screenshot": "screen.png"}
                    except RuntimeError as error:
                        display = {"error": str(error)}
                    qmp(stream, "quit")
                    vm.wait(timeout=6)
            finally:
                if vm.poll() is None:
                    vm.kill()
                    vm.wait()
    (run / "registers.txt").write_text(registers)
    (run / "memory-map.txt").write_text(memory_map)
    executed = trace.read_text()
    pcs = {int(pc, 16) for pc in re.findall(r"^0x([0-9a-f]+):", executed, re.MULTILINE)}
    mmio = re.findall(r"msm8255: unhandled (?:read|write) @(0x[0-9a-f]+)", executed)
    return {
        "firmware": meta["firmware"], "xip_sha256": meta["xip"]["sha256"],
        "qemu": version, "cpu": cpu["qom-type"], "wall_clock_seconds": seconds,
        "status_before_capture": status,
        "trace_checkpoints": {"kernel_entry_pa": 0x00700000 in pcs,
                              "kernel_dll_entry_va": 0x805346AC in pcs,
                              "irq_vector_va": 0xFFFF0018 in pcs,
                              "filesys_dll_code": any(0xEFF51000 <= pc < 0xEFF90000 for pc in pcs),
                              "rpc_router_hello": "RPC router hello exchanged" in executed,
                              "npa_requests": sorted(set(map(int, re.findall(r"NPA: completed procedure (\d+)", executed))))},
        "smd_channels": channels(dump.read_bytes()),
        "unhandled_mmio": sorted(set(mmio)),
        "display": display,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=12, help="Guest run duration (default 12)")
    args = parser.parse_args()
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("--seconds must be a finite positive number")
    for path in (QEMU, *(FIRMWARE / name for name in
                         ("image.json", "nk.xip", "oal-args.bin", "smem.bin", "handoff.bin"))):
        if not path.is_file():
            parser.exit(1, f"Missing input / 缺少启动文件 {path} (docs/en/lumia800.md, docs/zh-CN/lumia800.md)\n")
    (BASE / "runs").mkdir(exist_ok=True)
    run = Path(mkdtemp(prefix="wp7-lumia800-", dir=BASE / "runs"))
    print(f"运行记录 {run}", flush=True)
    summary = capture(run, args.seconds)
    (run / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
