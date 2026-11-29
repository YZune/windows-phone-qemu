#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Extract the original Sea Ray XIP and create files for a direct kernel handoff."""

import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import shutil
from struct import pack, pack_into, unpack_from
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from zipfile import ZipFile

SECTOR_SIZE = 512
FIRMWARE_SHA1 = "c68bf66c8d1f3f509d5a9ed238a48500644078e1"
WINCE_RAM_VA = 0x80000000
WINCE_RAM_PA = 0x00200000
BOOT_STACK_PA = 0x03E00000
HANDOFF_PA = 0x03DFE000


def smem_seed():
    """Describe the bootloader-provided MSM8255 memory and clock configuration."""
    smem_size = 1 << 20
    heap_info = 0xC0
    heap_toc = 0xD0
    memory = bytearray(smem_size)
    next_offset = 0x2200

    def publish(item, payload):
        nonlocal next_offset
        padded_size = (len(payload) + 7) & ~7
        pack_into("<4I", memory, heap_toc + item * 16, 1, next_offset, padded_size, 0)
        memory[next_offset:next_offset + len(payload)] = payload
        result = next_offset
        next_offset += padded_size
        return result

    bsp = bytearray(20456)
    pack_into("<I", bsp, 0, 0xCCEE0003)
    # Eight performance levels use the same source and voltage record.
    for level in range(8):
        pack_into("<I", bsp, 13104 + 8 * level, 1)
    record = 13168 + 52
    pack_into("<III", bsp, record, 1_401_600_000, 9, 1)
    pack_into("<I", bsp, record + 40, 1250)
    pack_into("<I", bsp, record + 48, 0x01004860)
    pack_into("<I", bsp, 15380, 6)
    pack_into("<I", bsp, 15392, 0x61)
    pack_into("<I", bsp, 20176, 25)
    publish(336, bsp)
    publish(337, pack("<I", 0xCCEE0002).ljust(208, b"\0"))

    # Each entry is start, size, attributes, bank, owner, and memory type.
    partitions = (
        (0x00200000, 0x03C00000, 1, 6, 1, 5),
        (0x07A00000, 0x08600000, 1, 6, 1, 5),
        (0x40000000, 0x10000000, 1, 8, 1, 5),
        (0x80000000, 0x00040000, 1, 5, 1, 5),
        (0x04500000, 0x00200000, 1, 6, 1, 2),
        (0x00100000, smem_size, 0, 6, 3, 0),
    )
    table = bytearray(20 + 32 * 56)
    pack_into("<5I", table, 0, 0x9DA5E0A8, 0xAF9EC4E2, 0, 0, len(partitions))
    for index, partition in enumerate(partitions):
        pack_into("<6I", table, 20 + index * 56 + 16, *partition)
    publish(402, table)

    boot_info = bytearray(100)
    pack_into("<I", boot_info, 72, 1)
    publish(418, boot_info)
    publish(12, pack("<4I", 1, 0, 0, 0))

    dal_start = publish(404, bytes(8192))
    record_offset = (dal_start + 4095) & ~4095
    pack_into("<I", memory, dal_start, record_offset - dal_start)
    for name, length, kind in (
        (b"dalspinlock", 32, 0x20000),
        (b"PMIC_SSBI", 48, 0x10000),
        (b"CODEC_SSBI", 48, 0x10000),
        (b"I2C02000021", 48, 0x20000),
        (b"I2C02000022", 48, 0x20000),
    ):
        pack_into("<I11s", memory, record_offset, length, name)
        pack_into("<I", memory, record_offset + 0x18, kind)
        if kind == 0x10000:
            pack_into("<II", memory, record_offset + 0x20, 2, 1)
        record_offset += length

    pack_into("<I", memory, 0x14, 1)  # Modem proc_comm ready flag.

    pack_into("<4I", memory, heap_info, 1, next_offset, smem_size - next_offset, 0)
    return memory


def read_partition(boot):
    mbr = boot.read(SECTOR_SIZE)
    if mbr[510:512] != b"\x55\xaa" or mbr[450] != 0xEF:
        raise ValueError("boot.img does not start with a Windows Mobile Store")
    table_lba, = unpack_from("<I", mbr, 504)
    boot.seek(table_lba * SECTOR_SIZE)
    directory = boot.read(SECTOR_SIZE)
    count, = unpack_from("<I", directory, 0x58)
    if directory[:8] != b"_wmstore" or not 0 < count <= 32:
        raise ValueError("invalid _wmstore superblock")
    partitions = {}
    for _ in range(count):
        entry = boot.read(SECTOR_SIZE)
        if entry[:8] != b"_wmpart_":
            break
        name = entry[8:72].decode("utf-16le").partition("\0")[0]
        start, size = unpack_from("<QQ", entry, 0x4C)
        partitions[name] = {"relative_lba": start, "sectors": size}
    kernel = partitions["NK"]
    if not 0 < kernel["sectors"] <= 32768:
        raise ValueError("invalid NK partition size")
    boot.seek(kernel["relative_lba"] * SECTOR_SIZE)
    image = boot.read(kernel["sectors"] * SECTOR_SIZE)
    if len(image) != kernel["sectors"] * SECTOR_SIZE or image[64:68] != b"ECEC":
        raise ValueError("NK partition has no Windows CE XIP header")
    toc_pointer, toc_offset = unpack_from("<II", image, 68)
    va = toc_pointer - toc_offset
    rom_first, rom_end = unpack_from("<II", image, toc_offset + 8)
    if va != rom_first or not toc_offset < rom_end - va <= len(image):
        raise ValueError("inconsistent XIP bounds")
    pa = va - WINCE_RAM_VA + WINCE_RAM_PA
    if not WINCE_RAM_PA <= pa < pa + rom_end - va <= HANDOFF_PA:
        raise ValueError("XIP is outside the Lumia 800 kernel RAM range")
    if image[3] != 0xEA:
        raise ValueError("expected the ARM entry branch at the start of XIP")
    return image[:rom_end - va], va, pa, partitions


def prepare(archive_path, output, archive_sha1=FIRMWARE_SHA1, *, keep_esco=False):
    with archive_path.open("rb") as source:
        if file_digest(source, "sha1").hexdigest() != archive_sha1:
            raise ValueError(f"archive SHA-1 differs from the expected digest {archive_sha1}")
        source.seek(0)
        archive_sha256 = file_digest(source, "sha256").hexdigest()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".wp7-", dir=output.parent) as staging:
        root = Path(staging) / "prepared"
        root.mkdir()
        with ZipFile(archive_path) as archive:
            manifest, = (n for n in archive.namelist() if n.endswith(".vpl"))
            variant = ET.fromstring(archive.read(manifest)).find("Variant")
            model = variant.findtext("VariantIdentification/TypeDesignator")
            if model != "RM-801":
                raise ValueError(f"expected Lumia 800 RM-801 firmware, found {model}")
            package, = (f for f in variant.findall("FileList/File")
                        if f.findtext("FileSubType") == "WindowsPhone")
            member = package.findtext("Name")
            if archive.getinfo(member).CRC != int(package.findtext("Crc"), 16):
                raise ValueError("ESCO CRC disagrees with the Nokia variant manifest")
            erase, = (f for f in variant.findall("FileList/File")
                      if f.findtext("FileSubType") == "UserAreaErase")
            erase_member = erase.findtext("Name")
            if archive.getinfo(erase_member).CRC != int(erase.findtext("Crc"), 16):
                raise ValueError("user-area erase ESCO CRC disagrees with the Nokia variant manifest")
            (root / "userdata-erase.esco").write_bytes(archive.read(erase_member))
            esco_path = Path(staging) / "boot.esco"
            with archive.open(member) as source, esco_path.open("wb") as target:
                shutil.copyfileobj(source, target, 4 << 20)
        with ZipFile(esco_path) as esco:
            if esco.testzip() is not None:
                raise ValueError("boot.esco has an invalid ZIP CRC")
            cert = esco.read("boot.img.cert")
            operation, target, drive, image_offset, image_size = unpack_from("<IIIQQ", cert, 0x58)
            if operation != 0 or image_size != esco.getinfo("boot.img").file_size:
                raise ValueError("boot.img certificate record does not describe the payload extent")
            with esco.open("boot.img") as image:
                xip, va, pa, partitions = read_partition(image)
        if keep_esco:
            esco_path.rename(root / "boot.esco")
        (root / "nk.xip").write_bytes(xip)
        (root / "oal-args.bin").write_bytes(pack("<4sHH", b"ARGS", 1, 17))
        # ldr sp,[pc]; ldr pc,[pc]; stack address; original ARM XIP entry.
        (root / "handoff.bin").write_bytes(pack("<4I", 0xE59FD000, 0xE59FF000, BOOT_STACK_PA, pa))
        (root / "smem.bin").write_bytes(smem_seed())
        metadata = {
            "model": model,
            "product_code": variant.findtext("VariantIdentification/ProductCode"),
            "firmware": variant.findtext("SwVersion"),
            "archive": archive_path.name,
            "archive_sha1": archive_sha1,
            "archive_sha256": archive_sha256,
            "esco": member,
            "esco_crc32": package.findtext("Crc"),
            "payload": {"target": target, "drive": drive, "offset": image_offset, "bytes": image_size},
            "partitions": partitions,
            "xip": {"entry_va": hex(va), "load_pa": hex(pa), "size": len(xip),
                    "sha256": sha256(xip).hexdigest()},
        }
        (root / "image.json").write_text(json.dumps(metadata, indent=2) + "\n")
        root.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--archive-sha1", type=str.lower, default=FIRMWARE_SHA1,
                        help="Expected SHA-1 (defaults to that of the 7.8 RM-801 059M405 archive)")
    parser.add_argument("--keep-esco", action="store_true",
                        help="Store the original boot ESCO alongside the handoff files")
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"output already exists: {args.output}")
    try:
        prepare(args.archive, args.output, args.archive_sha1, keep_esco=args.keep_esco)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
