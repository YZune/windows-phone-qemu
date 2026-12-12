#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify the uncompressed Lumia 820 FFU and restore its sectors to a new file."""

import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import uuid
import zlib


def read_exact(stream, length):
    data = stream.read(length)
    if len(data) != length:
        raise ValueError(f"Truncated read at {stream.tell()}")
    return data


def align(offset, size):
    return (offset + size - 1) // size * size


def gpt(stream, sector, lba):
    stream.seek(lba * sector)
    header = read_exact(stream, sector)
    if header[:8] != b"EFI PART":
        raise ValueError("Missing GPT header")
    size, checksum = struct.unpack_from("<II", header, 12)
    if not 92 <= size <= sector or zlib.crc32(header[:16] + bytes(4) + header[20:size]) != checksum:
        raise ValueError("Invalid GPT CRC")
    here, other, first, last, identifier, table, count, entry_size, table_crc = struct.unpack_from(
        "<QQQQ16sQIII", header, 24
    )
    if here != lba or not 0 < count <= 1024 or entry_size != 128:
        raise ValueError("Invalid GPT geometry")
    stream.seek(table * sector)
    entries = read_exact(stream, count * entry_size)
    if zlib.crc32(entries) != table_crc:
        raise ValueError("Invalid GPT table CRC")
    parts = []
    for offset in range(0, len(entries), entry_size):
        p = entries[offset:offset + entry_size]
        if not any(p[:16]):
            continue
        start, end, attributes = struct.unpack_from("<QQQ", p, 32)
        if not first <= start <= end <= last:
            raise ValueError("Partition out of GPT bounds")
        parts.append(dict(
            name=p[56:].decode("utf-16-le").rstrip("\0"),
            type=str(uuid.UUID(bytes_le=p[:16])), id=str(uuid.UUID(bytes_le=p[16:32])),
            start_lba=start, end_lba=end, attributes=hex(attributes),
        ))
    return dict(lba=here, other=other, disk_id=str(uuid.UUID(bytes_le=identifier)), partitions=parts)


def unpack(ffu, output):
    with ffu.open("rb") as src:
        size, signature, kib, alg, catalog_size, hash_size = struct.unpack("<I12sIIII", read_exact(src, 32))
        if (size, signature, kib, alg) != (32, b"SignedImage ", 128, 0x800C) or hash_size % 32:
            raise ValueError("Expected the uncompressed SHA-256 signed-image layout")
        chunk = kib * 1024
        catalog = read_exact(src, catalog_size)
        expected = read_exact(src, hash_size)
        image_start = align(src.tell(), chunk)
        if ffu.stat().st_size != image_start + hash_size // 32 * chunk:
            raise ValueError("FFU length disagrees with its hash table")
        src.seek(image_start)
        size, signature, manifest_size, kib2 = struct.unpack("<I12sII", read_exact(src, 24))
        if (size, signature, kib2) != (24, b"ImageFlash  ", kib):
            raise ValueError("Unexpected embedded manifest format")
        manifest = read_exact(src, manifest_size).split(b"\0", 1)[0].decode("utf-8")
        entries = dict(line.split("=", 1) for line in manifest.splitlines() if "=" in line)
        fields = {name.strip(): value.strip() for name, value in entries.items()}
        platform = fields.get("DevicePlatformID", fields.get("DevicePlatformId0"))
        if platform != "Nokia.MSM8960.P5174":
            raise ValueError("Expected Lumia 820 retail platform")
        sector = int(fields["SectorSize"])
        disk_bytes = int(fields["MinSectorCount"]) * sector
        store = align(src.tell(), chunk)
        src.seek(store)
        header = struct.unpack("<IHHHH192s11I", read_exact(src, 248))
        if header[5].split(b"\0", 1)[0] != platform.encode("ascii"):
            raise ValueError("FFU store platform disagrees with the manifest")
        block_size, count, write_len, validate_count, validate_len, *_ = header[6:]
        if block_size != chunk or validate_count or validate_len or disk_bytes % block_size:
            raise ValueError("Unexpected store layout")
        descriptor_end = src.tell() + write_len
        blocks = []
        for _ in range(count):
            locations, block_count = struct.unpack("<II", read_exact(src, 8))
            if not 0 < locations <= 32 or block_count != 1:
                raise ValueError("Unexpected write descriptor")
            positions = []
            for _ in range(locations):
                method, index = struct.unpack("<II", read_exact(src, 8))
                if method == 0:
                    offset = index * block_size
                elif method == 2:
                    offset = disk_bytes - (index + 1) * block_size
                else:
                    raise ValueError(f"Unexpected location method {method}")
                if not 0 <= offset < disk_bytes:
                    raise ValueError("FFU write outside virtual disk")
                positions.append(offset)
            blocks.append(positions)
        if src.tell() != descriptor_end:
            raise ValueError("Unexpected descriptor table length")
        first_data = align(descriptor_end, chunk)
        metadata_chunks = (first_data - image_start) // chunk
        if metadata_chunks + count != hash_size // 32:
            raise ValueError("Chunk count disagrees with write descriptors")
        src.seek(image_start)
        with output.open("xb+") as dst:
            dst.truncate(disk_bytes)
            for idx in range(hash_size // 32):
                data = read_exact(src, chunk)
                if sha256(data).digest() != expected[idx * 32:(idx + 1) * 32]:
                    raise ValueError(f"Bad FFU block hash at index {idx}")
                if idx >= metadata_chunks:
                    for offset in blocks[idx - metadata_chunks]:
                        dst.seek(offset)
                        dst.write(data)
            primary = gpt(dst, sector, 1)
            backup = gpt(dst, sector, disk_bytes // sector - 1)
            if primary["other"] != backup["lba"] or backup["other"] != 1 or primary["disk_id"] != backup["disk_id"]:
                raise ValueError("GPT copies disagree about disk identity")
        src.seek(0)
        return dict(
            input=ffu.name, input_sha256=file_digest(src, "sha256").hexdigest(),
            platform=platform,
            description=next(line.split(":", 1)[1].strip() for line in manifest.splitlines() if line.startswith("Description:")),
            verified_chunk_hashes=hash_size // 32, catalog_sha256=sha256(catalog).hexdigest(),
            logical_disk_bytes=disk_bytes, sector_bytes=sector,
            primary_gpt=primary, backup_gpt=backup,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ffu", type=Path)
    parser.add_argument("disk", type=Path)
    args = parser.parse_args()
    if args.disk.exists():
        parser.exit(1, f"Output exists: {args.disk}\n")
    try:
        args.disk.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.disk.parent) as staging:
            partial = Path(staging) / "disk.raw"
            report = unpack(args.ffu, partial)
            os.chmod(partial, 0o444)
            os.link(partial, args.disk)
    except (OSError, ValueError, struct.error) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, indent=2))
