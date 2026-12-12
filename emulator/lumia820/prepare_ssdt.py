#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the QEMU SSDT from a locally restored RM-825 retail disk."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

DSDT_OFFSET = 0x0340A000
DSDT_9903_SIZE = 0x12F3C
DSDT_SHA256 = {
    DSDT_9903_SIZE: "008106bc38108c966438ee483d430be6f635eb1a40aea903795c8b7bbaeffbf2",
    0x131EE: "81d34b5d383cdfa239b3d5759e1dde5051048b4052f2bad2478110cd2c4c61a4",
}


def device(asl, name):
    match = re.search(rf"^        Device \({name}\)\n.*?^        }}$", asl, re.M | re.S)
    if not match:
        raise ValueError(f"Missing DSDT device {name}")
    return match[0]


def replace_once(pattern, replacement, source):
    result, count = re.subn(pattern, replacement, source, flags=re.S)
    if count != 1:
        raise ValueError(f"Unexpected DSDT layout at {pattern}")
    return result


def always_on(gpu, component, following):
    """Keep the first F-state, including its original dependency flags."""
    start = gpu.index(f'"{component}_F_STATES"')
    end = gpu.index(f'"{following}_F_STATES"', start)
    power = gpu[start:end]
    power = replace_once(r'0x0[23],(\s*Zero,\s*Package \()0x0[34](\)\s*\{\s*"FSTATE_SET")',
                         r'One,\g<1>0x02\2', power)
    power = replace_once(r'("ALL_ON",\s*Zero,\s*Zero,\s*0x0[23]\s*\})'
                         r'(?:,\s*Package \(0x06\)\s*\{[^{}]*"CLK_OFF",[^{}]*\})?'
                         r',\s*Package \(0x06\)\s*\{[^{}]*"PWR_OFF",[^{}]*\}', r'\1', power)
    return gpu[:start] + power + gpu[end:]


def display_power_states(gpu, *, wp80):
    gpu = always_on(gpu, "GRAPHICS", "MDPBLT")
    # On 9903 the primary display power domain never resumes a second time.
    # Keep the controller powered. The guest can still blank and lock the
    # panel by switching off the DSI PLL. Cyan handles its own transitions.
    if wp80:
        gpu = always_on(gpu, "PRIMDISPLAY", "HDMI")
    return gpu


def display_device(gpu, *, wp80=False):
    gpu = replace_once(r"Name \(_CLS, 0x0003000000000000\)", "Name (_CLS, Package (3) { 3, 0, 0 })", gpu)
    gpu = replace_once(r"Name \(_DEP, Package \(0x03\)[^{]*\{[^}]*\\_SB\.SMMU[^}]*\}\)",
                       lambda _: r"Name (_DEP, Package (One) { \_SB.SMMU })", gpu)
    gpu = replace_once(r"Name \(_DEP, Package \(0x02\)[^{]*\{[^}]*\\_SB\.VPE[^}]*\}\)", "", gpu)

    # Remove the PMIC GPIO descriptor for the physical DSI panel reset.
    def virtual_resources(match):
        values = re.sub(r"/\*.*?\*/|//[^\n]*", "", match[1])
        data = bytes(int(v, 16) for v in re.findall(r"0x([0-9a-fA-F]{2})\b", values))
        gpio = b"\x8c\x20\x00"
        if len(data) != 0xC1 or data.count(gpio) != 1:
            raise ValueError("Unexpected GPU resource descriptors")
        start = data.index(gpio)
        data = data[:start] + data[start + 3 + 0x20:]
        return "Buffer (%#x) { %s }" % (len(data), ", ".join(f"0x{v:02x}" for v in data))

    gpu = replace_once(r"Buffer \(0xC1\)\s*\{([^}]*)\}", virtual_resources, gpu)
    gpu = replace_once(r"Name \(RINF, Package \(0x11\)", "Name (RINF, Package (0x10)", gpu)
    gpu = replace_once(r'Package \(0x03\)\s*\{\s*"RESOURCE",\s*"DSI_PANEL_RESET",\s*"DISPLAY"\s*\},', "", gpu)

    return display_power_states(gpu, wp80=wp80)


def build(disk, output):
    with disk.open("rb") as source:
        source.seek(DSDT_OFFSET)
        header = source.read(8)
        size = int.from_bytes(header[4:], "little")
        if header[:4] != b"DSDT" or size not in DSDT_SHA256:
            raise ValueError("Expected an RM-825 retail DSDT (9903 or 12393)")
        dsdt = header + source.read(size - len(header))
    if sha256(dsdt).hexdigest() != DSDT_SHA256[size]:
        raise ValueError("RM-825 retail DSDT checksum mismatch")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as name:
        work = Path(name)
        (work / "stock.aml").write_bytes(dsdt)
        subprocess.run(["iasl", "-d", "stock.aml"], cwd=work, check=True)
        stock = (work / "stock.dsl").read_text()
        devices = [device(stock, "GIO0"), device(stock, "I2C3"),
                   Path(__file__).with_name("touch.asl").read_text(),
                   device(stock, "SMMU"),
                   display_device(device(stock, "GPU0"), wp80=size == DSDT_9903_SIZE)]
        asl = 'DefinitionBlock ("", "SSDT", 2, "QEMU", "RM825GPU", 1)\n{\n    Scope (\\_SB)\n    {\n'
        (work / "phone.dsl").write_text(asl + "\n".join(devices) + "\n    }\n}\n")
        subprocess.run(["iasl", "phone.dsl"], cwd=work, check=True)
        os.link(work / "phone.aml", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("disk", type=Path, help="Uncompressed stock raw disk")
    parser.add_argument("output", type=Path, help="New .aml file")
    args = parser.parse_args()
    try:
        build(args.disk, args.output)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
