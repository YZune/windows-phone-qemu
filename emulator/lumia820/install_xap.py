#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Install self-compiled XAP packages onto a Lumia 820 WP 8.0 disk image (Python 3.11+)."""

import argparse
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

if __package__:
    from . import xap_batch
    from .prepare_ssdt import DSDT_OFFSET, DSDT_SHA256
else:
    import xap_batch
    from prepare_ssdt import DSDT_OFFSET, DSDT_SHA256

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "runtime"
FIRMWARE = ROOT / "guest/firmware"
DEPLOYER_BUILD = Path(__file__).resolve().parent / "xap_deployer/build.sh"

# Stock Lumia 820 8.0.9903.10 BCD object GUIDs (globalsettings & Windows Loader).
BCD_OBJECT_GUIDS = (
    "{7ea2e1ac-2e61-4728-aaa3-896d9d0a9f0e}",
    "{7619dcc9-fafe-11d9-b411-000476eba25f}",
)
# BCD elements: 16000048 = nointegritychecks, 16000049 = testsigning.
BCD_ELEMENTS = ("16000048", "16000049")

DEPLOYER_GUEST_PATH_UPPER = r"C:\WINDOWS\SYSTEM32\WP8XAPDEPLOYER.EXE"
DEPLOYER_GUEST_PATH = r"C:\Windows\System32\WP8XapDeployer.exe"

REG_SZ = 1
REG_EXPAND_SZ = 2
REG_BINARY = 3
REG_DWORD = 4
REG_MULTI_SZ = 7


def parse_gpt_partitions(disk_path: Path) -> dict[str, tuple[int, int]]:
    """Return {partition_name: (byte_offset, byte_size)} from a GPT disk image."""
    with disk_path.open("rb") as stream:
        stream.seek(512)
        hdr = stream.read(92)
        if hdr[:8] != b"EFI PART":
            raise ValueError(f"{disk_path}: missing GPT header")
        ent_lba, num_ent, ent_sz = struct.unpack_from("<QII", hdr, 72)
        stream.seek(ent_lba * 512)
        parts: dict[str, tuple[int, int]] = {}
        for _ in range(num_ent):
            entry = stream.read(ent_sz)
            if len(entry) < 128 or entry[:16] == b"\x00" * 16:
                continue
            slba, elba = struct.unpack_from("<QQ", entry, 32)
            name = entry[56:128].decode("utf-16-le", errors="ignore").rstrip("\x00")
            if name:
                parts[name] = (slba * 512, (elba - slba + 1) * 512)
    return parts


class HivexValue(ctypes.Structure):
    _fields_ = [("key", ctypes.c_char_p), ("t", ctypes.c_int), ("len", ctypes.c_size_t), ("value", ctypes.c_char_p)]


class Hivex:
    """Thin ctypes wrapper around libhivex for offline Windows registry hive edits."""

    def __init__(self, lib_path: Path):
        lib = ctypes.CDLL(str(lib_path))
        lib.hivex_open.argtypes = [ctypes.c_char_p, ctypes.c_int]
        lib.hivex_open.restype = ctypes.c_void_p
        lib.hivex_close.argtypes = [ctypes.c_void_p]
        lib.hivex_close.restype = ctypes.c_int
        lib.hivex_commit.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        lib.hivex_commit.restype = ctypes.c_int
        lib.hivex_root.argtypes = [ctypes.c_void_p]
        lib.hivex_root.restype = ctypes.c_size_t
        lib.hivex_node_get_child.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p]
        lib.hivex_node_get_child.restype = ctypes.c_size_t
        lib.hivex_node_add_child.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p]
        lib.hivex_node_add_child.restype = ctypes.c_size_t
        lib.hivex_node_get_value.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p]
        lib.hivex_node_get_value.restype = ctypes.c_size_t
        lib.hivex_value_value.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_size_t)]
        lib.hivex_value_value.restype = ctypes.c_void_p
        lib.hivex_node_set_value.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(HivexValue), ctypes.c_int]
        lib.hivex_node_set_value.restype = ctypes.c_int
        self._lib = lib
        self._libc = ctypes.CDLL(None)
        self._libc.free.argtypes = [ctypes.c_void_p]

    def open(self, path: Path, write: bool = True) -> int:
        handle = self._lib.hivex_open(os.fsencode(path), 4 if write else 0)
        if not handle:
            raise OSError(f"hivex_open failed for {path}")
        return handle

    def close(self, handle: int) -> None:
        self._lib.hivex_close(handle)

    def commit(self, handle: int) -> None:
        if self._lib.hivex_commit(handle, None, 0) != 0:
            raise OSError("hivex_commit failed")

    def ensure_path(self, handle: int, components: list[str]) -> int:
        node = self._lib.hivex_root(handle)
        for comp in components:
            child = self._lib.hivex_node_get_child(handle, node, comp.encode("utf-8"))
            if not child:
                child = self._lib.hivex_node_add_child(handle, node, comp.encode("utf-8"))
                if not child:
                    raise OSError(f"hivex_node_add_child failed for {comp}")
            node = child
        return node

    def get_value(self, handle: int, node: int, name: str) -> tuple[int, bytes] | None:
        val_h = self._lib.hivex_node_get_value(handle, node, name.encode("utf-8"))
        if not val_h:
            return None
        vtype = ctypes.c_int(0)
        vlen = ctypes.c_size_t(0)
        ptr = self._lib.hivex_value_value(handle, val_h, ctypes.byref(vtype), ctypes.byref(vlen))
        if not ptr:
            return None
        try:
            data = ctypes.string_at(ptr, vlen.value)
        finally:
            self._libc.free(ptr)
        return vtype.value, data

    def set_value(self, handle: int, node: int, name: str, vtype: int, data: bytes) -> None:
        buf = ctypes.create_string_buffer(data, len(data))
        val = HivexValue(
            key=name.encode("utf-8"),
            t=vtype,
            len=len(data),
            value=ctypes.cast(buf, ctypes.c_char_p),
        )
        if self._lib.hivex_node_set_value(handle, node, ctypes.byref(val), 0) != 0:
            raise OSError(f"hivex_node_set_value failed for {name}")


class Fat16Image:
    """Minimal FAT16 reader/writer for updating EFIESP /EFI/Microsoft/Boot/BCD."""

    def __init__(self, data: bytearray):
        self.data = data
        self.bps = struct.unpack_from("<H", data, 11)[0]
        self.spc = data[13]
        self.reserved = struct.unpack_from("<H", data, 14)[0]
        self.num_fats = data[16]
        self.root_entries = struct.unpack_from("<H", data, 17)[0]
        total16 = struct.unpack_from("<H", data, 19)[0]
        self.spf = struct.unpack_from("<H", data, 22)[0]
        total32 = struct.unpack_from("<I", data, 32)[0]
        self.total_sectors = total16 or total32
        self.cluster_size = self.bps * self.spc
        self.fat_start = self.reserved * self.bps
        self.root_start = (self.reserved + self.num_fats * self.spf) * self.bps
        self.root_size = self.root_entries * 32
        self.data_start = self.root_start + self.root_size
        self.max_cluster = 2 + (len(data) - self.data_start) // self.cluster_size - 1

    def _fat_get(self, cluster: int) -> int:
        return struct.unpack_from("<H", self.data, self.fat_start + cluster * 2)[0]

    def _fat_set(self, cluster: int, value: int) -> None:
        for fat_idx in range(self.num_fats):
            off = self.fat_start + fat_idx * self.spf * self.bps + cluster * 2
            struct.pack_into("<H", self.data, off, value)

    def _cluster_offset(self, cluster: int) -> int:
        return self.data_start + (cluster - 2) * self.cluster_size

    def _chain(self, first_cluster: int) -> list[int]:
        clusters = []
        cur = first_cluster
        while 2 <= cur < 0xFFF8:
            clusters.append(cur)
            nxt = self._fat_get(cur)
            if nxt == cur or len(clusters) > 65536:
                raise ValueError("Corrupt FAT16 cluster chain")
            cur = nxt
        return clusters

    @staticmethod
    def _parse_dir_entries(buf: bytes) -> list[tuple[str, str, int, int, int, int]]:
        """Return list of (short_name, lfn, attr, first_cluster, size, entry_offset)."""
        entries = []
        lfn_parts: list[str] = []
        for off in range(0, len(buf), 32):
            rec = buf[off:off + 32]
            if rec[0] == 0x00:
                break
            if rec[0] == 0xE5:
                lfn_parts.clear()
                continue
            attr = rec[11]
            if attr == 0x0F:
                chars = rec[1:11] + rec[14:26] + rec[28:32]
                part = chars.decode("utf-16-le", errors="ignore").split("\x00", 1)[0]
                lfn_parts.insert(0, part)
                continue
            if attr & 0x08:
                lfn_parts.clear()
                continue
            base = rec[0:8].decode("ascii", errors="ignore").rstrip()
            ext = rec[8:11].decode("ascii", errors="ignore").rstrip()
            short = f"{base}.{ext}" if ext else base
            lfn = "".join(lfn_parts)
            lfn_parts.clear()
            cluster = struct.unpack_from("<H", rec, 26)[0]
            size = struct.unpack_from("<I", rec, 28)[0]
            entries.append((short, lfn, attr, cluster, size, off))
        return entries

    def _find_entry(self, path_parts: list[str]) -> tuple[int, int, int]:
        """Return (dir_entry_disk_offset, first_cluster, size)."""
        dir_chunks = [(self.root_start, bytes(self.data[self.root_start:self.root_start + self.root_size]))]
        for idx, target in enumerate(path_parts):
            target_l = target.lower()
            combined = b"".join(chunk for _, chunk in dir_chunks)
            found = None
            for short, lfn, attr, cluster, size, off in self._parse_dir_entries(combined):
                if short.lower() == target_l or (lfn and lfn.lower() == target_l):
                    # Map logical offset within directory back to disk offset.
                    rem = off
                    disk_off = None
                    for base_off, chunk in dir_chunks:
                        if rem < len(chunk):
                            disk_off = base_off + rem
                            break
                        rem -= len(chunk)
                    found = (disk_off, attr, cluster, size)
                    break
            if found is None or found[0] is None:
                raise FileNotFoundError(f"FAT16 path not found: {'/'.join(path_parts[:idx + 1])}")
            disk_off, attr, cluster, size = found
            if idx == len(path_parts) - 1:
                return disk_off, cluster, size
            if not (attr & 0x10):
                raise ValueError(f"Expected directory at {'/'.join(path_parts[:idx + 1])}")
            dir_chunks = [
                (self._cluster_offset(c), bytes(self.data[self._cluster_offset(c):self._cluster_offset(c) + self.cluster_size]))
                for c in self._chain(cluster)
            ]
        raise AssertionError("unreachable")

    def read_file(self, path_parts: list[str]) -> bytes:
        _, first_cluster, size = self._find_entry(path_parts)
        chunks = []
        for c in self._chain(first_cluster):
            off = self._cluster_offset(c)
            chunks.append(bytes(self.data[off:off + self.cluster_size]))
        return b"".join(chunks)[:size]

    def write_file(self, path_parts: list[str], content: bytes) -> None:
        entry_off, first_cluster, _ = self._find_entry(path_parts)
        clusters = self._chain(first_cluster)
        need = max(1, (len(content) + self.cluster_size - 1) // self.cluster_size)

        if need > len(clusters):
            extra = need - len(clusters)
            free: list[int] = []
            for c in range(2, self.max_cluster + 1):
                if self._fat_get(c) == 0:
                    free.append(c)
                    if len(free) == extra:
                        break
            if len(free) < extra:
                raise OSError("Not enough free clusters in EFIESP FAT16 volume to grow BCD")
            prev = clusters[-1]
            for c in free:
                self._fat_set(prev, c)
                prev = c
            self._fat_set(prev, 0xFFFF)
            clusters.extend(free)
        elif need < len(clusters):
            for c in clusters[need:]:
                self._fat_set(c, 0)
            self._fat_set(clusters[need - 1], 0xFFFF)
            clusters = clusters[:need]

        for idx, c in enumerate(clusters):
            off = self._cluster_offset(c)
            piece = content[idx * self.cluster_size:(idx + 1) * self.cluster_size]
            padded = piece + b"\x00" * (self.cluster_size - len(piece))
            self.data[off:off + self.cluster_size] = padded

        struct.pack_into("<I", self.data, entry_off + 28, len(content))


# Load native code only from selected paths or the standard macOS installation prefixes.
INSTALL_PREFIXES = (Path("/opt/homebrew"), Path("/usr/local"))


def selected_path(explicit: Path | None, variable: str) -> Path | None:
    if explicit is not None:
        return explicit
    if variable in os.environ:
        if not os.environ[variable]:
            raise ValueError(f"{variable} cannot be empty")
        return Path(os.environ[variable])
    return None


def dependency_path(path: Path, mode: int, *, selected: bool) -> Path | None:
    if not path.is_file() or not os.access(path, mode):
        return None
    resolved = path.resolve(strict=True)
    if selected or any(resolved.is_relative_to(prefix) for prefix in INSTALL_PREFIXES):
        return resolved
    return None


def locate_hivex_lib(explicit: Path | None) -> Path:
    selected = selected_path(explicit, "WP8_HIVEX_LIB")
    candidates = [selected] if selected is not None else [
        prefix / "lib/libhivex.0.dylib" for prefix in INSTALL_PREFIXES
    ]
    for candidate in candidates:
        library = dependency_path(candidate, os.R_OK, selected=selected is not None)
        if library is not None:
            return library
    if selected is not None:
        raise ValueError(f"Cannot read selected libhivex library: {selected}")
    raise ValueError(
        "Could not locate libhivex.0.dylib. Install hivex (e.g. `brew install hivex`) "
        "or pass `--hivex-lib /path/to/libhivex.0.dylib` (or set WP8_HIVEX_LIB)."
    )


def locate_ntfs_tools(explicit_dir: Path | None) -> dict[str, Path]:
    needed = ("ntfsfix", "ntfscp", "ntfscat")
    selected = selected_path(explicit_dir, "WP8_NTFS_BIN")
    search_dirs = [selected] if selected is not None else [
        prefix / folder for prefix in INSTALL_PREFIXES for folder in ("sbin", "bin")
    ]
    for directory in search_dirs:
        paths = {}
        for name in needed:
            tool = dependency_path(directory / name, os.X_OK, selected=selected is not None)
            if tool is None:
                break
            paths[name] = tool
        else:
            return paths
    if selected is not None:
        raise ValueError(f"Expected executable ntfsfix, ntfscp and ntfscat in selected directory: {selected}")
    raise ValueError(
        "Could not locate ntfs-3g utilities (ntfsfix, ntfscp, ntfscat). "
        "Pass `--ntfs-bin /path/to/ntfsprogs` (or set WP8_NTFS_BIN)."
    )


def patch_bcd_hive(hivex: Hivex, bcd_path: Path) -> bool:
    """Idempotently set nointegritychecks + testsigning on WP 8.0 BCD. Returns True if modified."""
    h = hivex.open(bcd_path, write=True)
    changed = False
    try:
        for obj_guid in BCD_OBJECT_GUIDS:
            for elem_id in BCD_ELEMENTS:
                node = hivex.ensure_path(h, ["Objects", obj_guid, "Elements", elem_id])
                existing = hivex.get_value(h, node, "Element")
                if existing != (REG_BINARY, b"\x01"):
                    hivex.set_value(h, node, "Element", REG_BINARY, b"\x01")
                    changed = True
        if changed:
            hivex.commit(h)
    finally:
        hivex.close(h)
    return changed


def patch_software_hive(hivex: Hivex, software_path: Path) -> bool:
    """Enable DeveloperUnlockState=1 and register WP8XapDeployer.exe in PRINCIPAL_CLASS_TCB."""
    h = hivex.open(software_path, write=True)
    changed = False
    try:
        sec_node = hivex.ensure_path(h, ["Microsoft", "SecurityManager"])
        cur_dev = hivex.get_value(h, sec_node, "DeveloperUnlockState")
        if cur_dev != (REG_DWORD, struct.pack("<I", 1)):
            hivex.set_value(h, sec_node, "DeveloperUnlockState", REG_DWORD, struct.pack("<I", 1))
            changed = True

        tcb_node = hivex.ensure_path(h, ["Microsoft", "SecurityManager", "PrincipalClasses", "PRINCIPAL_CLASS_TCB"])
        cur_exec = hivex.get_value(h, tcb_node, "Executables")
        entries: list[str] = []
        if cur_exec and cur_exec[1]:
            decoded = cur_exec[1].decode("utf-16-le", errors="ignore")
            entries = [item for item in decoded.split("\x00") if item]
        if not any(item.upper() == DEPLOYER_GUEST_PATH_UPPER for item in entries):
            entries.append(DEPLOYER_GUEST_PATH_UPPER)
            encoded = ("\x00".join(entries) + "\x00\x00").encode("utf-16-le")
            hivex.set_value(h, tcb_node, "Executables", REG_MULTI_SZ, encoded)
            changed = True

        if changed:
            hivex.commit(h)
    finally:
        hivex.close(h)
    return changed


def patch_system_hive(hivex: Hivex, system_path: Path) -> bool:
    """Register WP8XapDeployer LocalSystem auto-start service."""
    h = hivex.open(system_path, write=True)
    changed = False
    try:
        svc_node = hivex.ensure_path(h, ["ControlSet001", "Services", "WP8XapDeployer"])
        desired = [
            ("Type", REG_DWORD, struct.pack("<I", 0x10)),
            ("Start", REG_DWORD, struct.pack("<I", 2)),
            ("ErrorControl", REG_DWORD, struct.pack("<I", 1)),
            ("ImagePath", REG_EXPAND_SZ, (DEPLOYER_GUEST_PATH + "\x00").encode("utf-16-le")),
            ("ObjectName", REG_SZ, ("LocalSystem\x00").encode("utf-16-le")),
            ("DisplayName", REG_SZ, ("Windows Phone 8 XAP Deployer\x00").encode("utf-16-le")),
        ]
        for name, vtype, data in desired:
            if hivex.get_value(h, svc_node, name) != (vtype, data):
                hivex.set_value(h, svc_node, name, vtype, data)
                changed = True
        if changed:
            hivex.commit(h)
    finally:
        hivex.close(h)
    return changed


def copy_partition_slice(src: Path, offset: int, size: int, dst: Path) -> None:
    with src.open("rb") as rf, dst.open("wb") as wf:
        rf.seek(offset)
        rem = size
        while rem > 0:
            chunk = rf.read(min(rem, 16 * 1024 * 1024))
            if not chunk:
                raise EOFError("Unexpected EOF while extracting partition slice")
            wf.write(chunk)
            rem -= len(chunk)


def write_partition_slice(dst: Path, offset: int, src: Path) -> None:
    with dst.open("r+b") as wf, src.open("rb") as rf:
        wf.seek(offset)
        while True:
            chunk = rf.read(16 * 1024 * 1024)
            if not chunk:
                break
            wf.write(chunk)


def ntfscat_bytes(ntfs_tools: dict[str, Path], part_img: Path, guest_path: str) -> bytes:
    res = subprocess.run(
        [ntfs_tools["ntfscat"], "-f", part_img, guest_path],
        capture_output=True,
        check=True,
    )
    return res.stdout


def probe_image_info(qemu_img: Path, disk: Path) -> tuple[str, Path | None, str | None]:
    res = subprocess.run([qemu_img, "info", "--output=json", disk], capture_output=True, text=True, check=True)
    info = json.loads(res.stdout)
    fmt = info.get("format") if isinstance(info, dict) else None
    if fmt not in ("qcow2", "raw"):
        raise ValueError(f"Expected a qcow2 or raw input disk, got {fmt!r}: {disk}")
    backing = info.get("backing-filename")
    backing_fmt = info.get("backing-filename-format")
    backing_path = None
    if backing:
        backing_path = disk.parent / backing
        if not backing_path.is_file():
            raise ValueError(f"Missing backing file: {backing_path}")
        if backing_fmt not in (None, "qcow2", "raw"):
            raise ValueError(f"Unsupported backing file format: {backing_fmt!r}")
    return fmt, backing_path, backing_fmt


def verify_wp80_disk(raw_disk: Path) -> None:
    # The two retail disks have the same partition names but different stock DSDTs.
    size_9903 = 0x12F3C
    with raw_disk.open("rb") as source:
        source.seek(DSDT_OFFSET)
        dsdt = source.read(size_9903)
    if sha256(dsdt).hexdigest() != DSDT_SHA256[size_9903]:
        raise ValueError("Expected a Lumia 820 WP 8.0.9903.10 disk (RM-825 DSDT mismatch)")


def validate_output(path: Path) -> Path:
    if path.suffix.lower() != ".qcow2":
        raise ValueError(f"--output must name a new .qcow2 file: {path}")
    guest = ROOT / "guest"
    requested = path.absolute()
    # Resolve directories only. Never follow an existing output symlink to its target.
    output = requested.parent.resolve() / requested.name
    # A guest/ entry can link to external storage. samefile also covers
    # differently capitalized paths on case-insensitive macOS volumes.
    if (requested.is_relative_to(guest) or output.is_relative_to(guest.resolve()) or
            (guest.is_dir() and any(p.is_dir() and p.samefile(guest)
                                    for location in (requested, output) for p in location.parents))):
        raise ValueError(f"Refusing to write inside read-only guest/ directory: {path}")
    # Also covers hard links and aliases of any input or backing file, and broken symlinks.
    if os.path.lexists(requested) or os.path.lexists(output):
        raise ValueError(f"Refusing to replace existing output: {path}")
    return output


def publish_overlay(qemu_img: Path, final_raw: Path, output: Path,
                    backing_path: Path | None, backing_fmt: str | None) -> None:
    output = validate_output(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Keep the conversion private and on the destination filesystem. link() is
    # atomic and fails if a file or symlink appeared after validation.
    with TemporaryDirectory(prefix=".wp80-xap-", dir=output.parent) as name:
        temporary = Path(name) / "overlay.qcow2"
        command = [qemu_img, "convert", "-f", "raw", "-O", "qcow2"]
        if backing_path and backing_fmt:
            command.extend(["-b", backing_path, "-F", backing_fmt])
        print(f"Writing output overlay {output}...", flush=True)
        subprocess.run([*command, final_raw, temporary], check=True)
        os.link(temporary, output)


def ensure_deployer_binary(selected: Path | None, work_dir: Path) -> Path:
    if selected is not None:
        if not selected.is_file():
            raise ValueError(f"Missing deployer template: {selected}")
        return selected.resolve()
    # Never silently reuse an older service that scans the Documents folder.
    template = work_dir / "WP8XapDeployer.exe"
    print("Building the ARMv7 deployment service...", flush=True)
    subprocess.run([DEPLOYER_BUILD, template], check=True)
    return template


def has_completion_marker(overlay: Path, marker: bytes) -> bool:
    # The guest writes the batch-specific footer in one aligned sector. Read
    # only the new, uncompressed overlay. This is a wake-up hint, never proof
    # of success: verify the named NTFS log after QEMU has closed the image.
    with overlay.open("rb") as stream:
        while chunk := stream.read(4 * 1024 * 1024):
            if marker in chunk:
                return True
    return False


def wait_for_deployment(proc: subprocess.Popen, overlay: Path, batch: xap_batch.XapBatch,
                        timeout: int) -> None:
    deadline = time.monotonic() + timeout
    while True:
        if proc.poll() is not None:
            raise RuntimeError(f"QEMU exited before batch {batch.id} finished (code {proc.returncode})")
        if has_completion_marker(overlay, batch.completion_marker):
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"Batch {batch.id} did not finish within {timeout}s")
        time.sleep(min(1.0, remaining))


def stop_guest(proc: subprocess.Popen, run_dir: Path) -> None:
    if proc.poll() is not None:
        return
    try:
        subprocess.run([sys.executable, ROOT / "emulator/qmp.py", run_dir, "quit"],
                       capture_output=True, check=True, timeout=15)
        proc.wait(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def run_headless_deploy(qemu: Path, qemu_img: Path, raw_disk: Path, work_dir: Path,
                        batch: xap_batch.XapBatch, timeout: int) -> Path:
    """Boot the staged disk and stop on this batch's completion signal."""
    bios = FIRMWARE / "QEMU_EFI-qcdx.fd"
    nvram = FIRMWARE / "nvram.fd"
    ssdt = FIRMWARE / "rm825-9903-qcdx-panel.aml"
    if not ssdt.is_file():
        ssdt = FIRMWARE / "rm825-9903-qcdx-input.aml"
    vgabios = RUNTIME / "pc-bios/vgabios-stdvga.bin"
    for path in (bios, nvram, ssdt, vgabios):
        if not path.is_file():
            raise ValueError(f"Missing firmware/runtime input: {path}")

    run_dir = work_dir / "deploy-run"
    run_dir.mkdir(exist_ok=True)
    qcow = run_dir / "disk.qcow2"
    subprocess.run([qemu_img, "create", "-q", "-f", "qcow2", "-F", "raw", "-b", raw_disk, qcow], check=True)
    shutil.copyfile(nvram, run_dir / "nvram.fd")

    machine = (
        "virt,winrt=on,highmem=off,gic-version=2,spcr=off,winrt-sp804=off,"
        "winrt-qcom-timer=on,winrt-qfprom-probe=on,winrt-sdhci-dma=on,"
        f"winrt-qcdx-probe=on,winrt-qcdx-ssdt={ssdt},winrt-qcom-cypress-touch=on"
    )
    cmd = [
        str(qemu), "-L", str(RUNTIME / "pc-bios"), "-name", "Lumia 820 XAP Deploy",
        "-global", "qcom-mdp4-probe.gpu-chip-id=0x02020005",
        "-global", "qcom-msm8660-input.hid-over-i2c=on",
        "-global", "qcom-msm8660-input.x-offset=0",
        "-global", "qcom-msm8660-input.y-offset=0",
        "-global", "qcom-msm8660-input.invert-y=off",
        # Exit if WP8 shuts down before deployment, so polling stops too.
        "-no-reboot",
        # Match the configured 9903 launcher's --headless clock.
        "-icount", "shift=2",
        "-M", machine, "-cpu", "cortex-a15", "-accel", "tcg,thread=single",
        "-smp", "1", "-m", "1G", "-bios", str(bios),
        "-drive", f"if=pflash,unit=1,format=raw,file={run_dir / 'nvram.fd'}",
        "-rtc", "base=2012-11-08T12:00:00,clock=vm",
        "-drive", f"if=sd,file={qcow},format=qcow2",
        "-device", "VGA,xres=480,yres=800,width-mm=60,height-mm=100",
        "-global", "qcom-mdp4-probe.boot-lcdc=on",
        "-object", "rng-builtin,id=host-rng",
        "-device", "virtio-rng-device,rng=host-rng",
        "-nic", "none",
        "-serial", f"file:{run_dir / 'serial.log'}", "-monitor", "none",
        "-display", "none",
        "-qmp", f"unix:{run_dir / 'qmp.sock'},server=on,wait=off",
    ]
    print(f"Booting WP 8.0 to deploy {len(batch.xaps)} XAP(s), batch {batch.id} (timeout {timeout}s)...",
          flush=True)
    log = run_dir / "qemu.log"
    with log.open("w") as err_log:
        proc = subprocess.Popen(cmd, stderr=err_log)
    try:
        try:
            wait_for_deployment(proc, qcow, batch, timeout)
        finally:
            stop_guest(proc, run_dir)
        if proc.returncode:
            raise RuntimeError(f"QEMU exited with code {proc.returncode}")
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 2048))
            tail = stream.read().decode(errors="replace").strip()
        raise RuntimeError(f"Deployment failed: {exc}" + (f"\n{tail}" if tail else "")) from exc

    deployed_raw = work_dir / "deployed.raw"
    subprocess.run([qemu_img, "convert", "-f", "qcow2", "-O", "raw", qcow, deployed_raw], check=True)
    return deployed_raw


def verify_deployment(tools: dict[str, Path], data: Path, batch: xap_batch.XapBatch) -> None:
    """Require both the current batch log and the installed manifests on disk."""
    try:
        log = ntfscat_bytes(tools, data, batch.log_path)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"Cannot read the guest deployment log {batch.log_path}") from exc

    try:
        batch.verify_log(log)
        for info in batch.xaps:
            # ntfscat is case-sensitive. The 9903 Data volume uses "programs".
            parent = f"programs/{info.product_id}/Install"
            for name in dict.fromkeys((info.manifest_name, "WMAppManifest.xml")):
                try:
                    installed = ntfscat_bytes(tools, data, f"{parent}/{name}")
                    break
                except subprocess.CalledProcessError:
                    continue
            else:
                raise RuntimeError(f"Installed manifest not found for {info.product_id}")
            if sha256(installed).digest() != info.manifest_digest:
                raise RuntimeError(f"Installed manifest mismatch for {info.product_id}")
    except RuntimeError as exc:
        # Keep guest diagnostics when the scratch disk is removed.
        records = [line.rstrip() for line in log.splitlines() if line.rstrip() != b"#"]
        detail = b"\n".join(records)[-2048:]
        raise RuntimeError(f"{exc}\nGuest log ({len(log)} bytes): {detail!r}") from exc


def install_xaps(args: argparse.Namespace) -> None:
    qemu = RUNTIME / "qemu-system-arm-wp"
    qemu_img = RUNTIME / "qemu-img"
    for tool in (qemu, qemu_img):
        if not tool.is_file() or not os.access(tool, os.X_OK):
            raise ValueError(f"Missing QEMU executable: {tool}")

    disk = args.disk.resolve()
    output = validate_output(args.output)
    if not disk.is_file():
        raise ValueError(f"Input disk not found: {disk}")

    if args.timeout <= 0:
        raise ValueError("--timeout must be positive")
    if not 1 <= len(args.xap) <= xap_batch.MAX_XAPS:
        raise ValueError(f"Expected 1 to {xap_batch.MAX_XAPS} XAPs")

    hivex_lib = locate_hivex_lib(args.hivex_lib)
    ntfs_tools = locate_ntfs_tools(args.ntfs_bin)
    src_fmt, backing_path, backing_fmt = probe_image_info(qemu_img, disk)

    with TemporaryDirectory(prefix="wp80-xap-", dir="/tmp") as td_str:
        td = Path(td_str)
        template = ensure_deployer_binary(args.deployer, td)
        batch = xap_batch.prepare_batch(args.xap, td, template)
        for item in batch.xaps:
            print(f"Validated {item.title!r} ({item.product_id}, WP {item.platform_version})", flush=True)

        work_raw = td / "work.raw"
        print(f"Converting {disk.name} ({src_fmt}) to temporary raw workspace...", flush=True)
        subprocess.run([qemu_img, "convert", "-f", src_fmt, "-O", "raw", disk, work_raw], check=True)

        verify_wp80_disk(work_raw)
        parts = parse_gpt_partitions(work_raw)
        for required in ("EFIESP", "MainOS", "Data"):
            if required not in parts:
                raise ValueError(f"GPT partition {required!r} not found in {disk}")

        hivex = Hivex(hivex_lib)

        # 1. Patch EFIESP FAT16 BCD (nointegritychecks + testsigning).
        efiesp_off, efiesp_sz = parts["EFIESP"]
        with work_raw.open("rb") as rf:
            rf.seek(efiesp_off)
            efiesp_buf = bytearray(rf.read(efiesp_sz))
        fat = Fat16Image(efiesp_buf)
        bcd_path_parts = ["EFI", "Microsoft", "Boot", "BCD"]
        bcd_file = td / "BCD"
        bcd_file.write_bytes(fat.read_file(bcd_path_parts))
        if patch_bcd_hive(hivex, bcd_file):
            fat.write_file(bcd_path_parts, bcd_file.read_bytes())
            with work_raw.open("r+b") as wf:
                wf.seek(efiesp_off)
                wf.write(fat.data)
            print("Patched EFIESP BCD (nointegritychecks + testsigning).", flush=True)
        else:
            print("EFIESP BCD already patched.", flush=True)

        # 2. Patch MainOS registry hives and install WP8XapDeployer.exe.
        mo_off, mo_sz = parts["MainOS"]
        mo_img = td / "MainOS.img"
        copy_partition_slice(work_raw, mo_off, mo_sz, mo_img)
        subprocess.run([ntfs_tools["ntfsfix"], "-d", mo_img], check=True, stdout=subprocess.DEVNULL)

        sw_file = td / "SOFTWARE"
        sys_file = td / "SYSTEM"
        sw_file.write_bytes(ntfscat_bytes(ntfs_tools, mo_img, "Windows/System32/config/SOFTWARE"))
        sys_file.write_bytes(ntfscat_bytes(ntfs_tools, mo_img, "Windows/System32/config/SYSTEM"))

        if patch_software_hive(hivex, sw_file):
            subprocess.run([ntfs_tools["ntfscp"], "-f", mo_img, sw_file, "Windows/System32/config/SOFTWARE"], check=True)
            print("Patched MainOS SOFTWARE (DeveloperUnlockState=1 + TCB).", flush=True)
        else:
            print("MainOS SOFTWARE already patched.", flush=True)

        if patch_system_hive(hivex, sys_file):
            subprocess.run([ntfs_tools["ntfscp"], "-f", mo_img, sys_file, "Windows/System32/config/SYSTEM"], check=True)
            print("Patched MainOS SYSTEM (WP8XapDeployer service).", flush=True)
        else:
            print("MainOS SYSTEM already patched.", flush=True)

        subprocess.run([ntfs_tools["ntfscp"], "-f", mo_img, batch.deployer_path, "Windows/System32/WP8XapDeployer.exe"], check=True)
        write_partition_slice(work_raw, mo_off, mo_img)
        mo_img.unlink()

        # 3. Stage only the private snapshots bound to this batch.
        data_off, data_sz = parts["Data"]
        data_img = td / "Data.img"
        copy_partition_slice(work_raw, data_off, data_sz, data_img)
        subprocess.run([ntfs_tools["ntfsfix"], "-d", data_img], check=True, stdout=subprocess.DEVNULL)
        for info in batch.xaps:
            subprocess.run([ntfs_tools["ntfscp"], "-f", data_img, info.path, info.stage_name], check=True)
            print(f"Staged {info.title!r} as {info.stage_name}", flush=True)
        write_partition_slice(work_raw, data_off, data_img)
        data_img.unlink()

        final_raw = work_raw
        if not args.stage_only:
            final_raw = run_headless_deploy(qemu, qemu_img, work_raw, td, batch, args.timeout)
            verify_img = td / "Data-verify.img"
            copy_partition_slice(final_raw, data_off, data_sz, verify_img)
            verify_deployment(ntfs_tools, verify_img, batch)
            verify_img.unlink()
            for info in batch.xaps:
                print(f"Verified installed: {info.title!r} ({info.product_id})", flush=True)

        publish_overlay(qemu_img, final_raw, output, backing_path, backing_fmt)

    print(f"Done! Launch with: ./launchers/lumia820.command --disk \"{output}\"", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xap", nargs="+", type=Path, help="One or more self-compiled .xap files to install")
    parser.add_argument("--disk", type=Path, default=RUNTIME / "lumia820-configured.qcow2",
                        help="Input Lumia 820 WP 8.0 configured qcow2/raw disk (default: runtime/lumia820-configured.qcow2)")
    parser.add_argument("--output", type=Path, default=RUNTIME / "lumia820-dev.qcow2",
                        help="New .qcow2 path outside guest/ (default: runtime/lumia820-dev.qcow2)")
    parser.add_argument("--deployer", type=Path,
                        help="Use a prebuilt WP8XapDeployer.exe template (default: build from current sources)")
    parser.add_argument("--stage-only", action="store_true",
                        help="Unlock disk and stage XAPs without running headless QEMU deployment")
    parser.add_argument("--timeout", type=int, default=120,
                        help="Maximum seconds to wait for headless deployment pass (default: 120)")
    parser.add_argument("--ntfs-bin", type=Path, help="Directory containing ntfsfix, ntfscp, ntfscat")
    parser.add_argument("--hivex-lib", type=Path, help="Path to libhivex.0.dylib")
    try:
        install_xaps(parser.parse_args())
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    os.umask(0o077)
    main()
