"""Unit tests for the Lumia 820 WP 8.0 XAP installer."""
# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

from emulator.lumia820 import install_xap, xap_batch


def build_minimal_fat16(initial_bcd: bytes) -> bytearray:
    """Create a valid minimal FAT16 volume containing /EFI/Microsoft/Boot/BCD."""
    bps = 512
    spc = 2  # 1024-byte clusters
    reserved = 1
    num_fats = 2
    root_entries = 16  # 1 sector
    spf = 1
    total_sectors = 128
    buf = bytearray(total_sectors * bps)

    struct.pack_into("<H", buf, 11, bps)
    buf[13] = spc
    struct.pack_into("<H", buf, 14, reserved)
    buf[16] = num_fats
    struct.pack_into("<H", buf, 17, root_entries)
    struct.pack_into("<H", buf, 19, total_sectors)
    struct.pack_into("<H", buf, 22, spf)

    fat_start = reserved * bps
    root_start = (reserved + num_fats * spf) * bps
    data_start = root_start + root_entries * 32
    cluster_size = bps * spc

    def set_fat(c, val):
        for f_idx in range(num_fats):
            struct.pack_into("<H", buf, fat_start + f_idx * spf * bps + c * 2, val)

    def write_dir_entry(off, name83: bytes, attr: int, cluster: int, size: int):
        buf[off:off + 11] = name83
        buf[off + 11] = attr
        struct.pack_into("<H", buf, off + 26, cluster)
        struct.pack_into("<I", buf, off + 28, size)

    set_fat(0, 0xFFF8)
    set_fat(1, 0xFFFF)
    # Cluster 2: EFI dir, Cluster 3: MICROSOFT dir, Cluster 4: BOOT dir, Cluster 5+: BCD file
    set_fat(2, 0xFFFF)
    set_fat(3, 0xFFFF)
    set_fat(4, 0xFFFF)

    write_dir_entry(root_start, b"EFI        ", 0x10, 2, 0)
    write_dir_entry(data_start + 0 * cluster_size, b"MICROS~1   ", 0x10, 3, 0)
    # Add an LFN entry for "Microsoft" right before MICROS~1
    lfn = bytearray(32)
    lfn[0] = 0x41
    lfn[11] = 0x0F
    name_u16 = ("Microsoft\x00" + "\uffff" * 4).encode("utf-16-le")
    lfn[1:11] = name_u16[0:10]
    lfn[14:26] = name_u16[10:22]
    lfn[28:32] = name_u16[22:26]
    buf[data_start:data_start + 32] = lfn
    write_dir_entry(data_start + 32, b"MICROS~1   ", 0x10, 3, 0)

    write_dir_entry(data_start + 1 * cluster_size, b"BOOT       ", 0x10, 4, 0)

    bcd_clusters = max(1, (len(initial_bcd) + cluster_size - 1) // cluster_size)
    for i in range(bcd_clusters):
        c = 5 + i
        set_fat(c, 0xFFFF if i == bcd_clusters - 1 else c + 1)
        off = data_start + (c - 2) * cluster_size
        piece = initial_bcd[i * cluster_size:(i + 1) * cluster_size]
        buf[off:off + len(piece)] = piece
    write_dir_entry(data_start + 2 * cluster_size, b"BCD        ", 0x20, 5, len(initial_bcd))
    return buf


class XapInstallerTests(unittest.TestCase):
    def test_inspect_xap_variants_and_errors(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td) / "dir with spaces"
            td_path.mkdir()

            xml_u8 = (
                '<?xml version="1.0" encoding="utf-8"?>'
                '<Deployment AppPlatformVersion="8.0">'
                '<App ProductID="{12345678-9abc-def0-1122-334455667788}" Title="Counter 8" />'
                '</Deployment>'
            ).encode("utf-8")
            xap_u8 = td_path / "app eight.xap"
            with zipfile.ZipFile(xap_u8, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("WMAppManifest.xml", xml_u8)

            info = xap_batch.inspect_xap(xap_u8)
            self.assertEqual(info.product_id, "{12345678-9ABC-DEF0-1122-334455667788}")
            self.assertEqual(info.title, "Counter 8")
            self.assertEqual(info.platform_version, "8.0")

            xml_u16 = (
                '\ufeff<?xml version="1.0" encoding="utf-16"?>'
                '<Deployment AppPlatformVersion="7.1">'
                '<App ProductID="{fedcba98-7654-3210-cafe-babe01234567}" Title="Legacy 7" />'
                '</Deployment>'
            ).encode("utf-16-le")
            xap_u16 = td_path / "legacy.xap"
            with zipfile.ZipFile(xap_u16, "w", zipfile.ZIP_STORED) as zf:
                zf.writestr("./wmappmanifest.xml", xml_u16)

            info16 = xap_batch.inspect_xap(xap_u16)
            self.assertEqual(info16.product_id, "{FEDCBA98-7654-3210-CAFE-BABE01234567}")
            self.assertEqual(info16.platform_version, "7.1")

            bad = td_path / "missing-manifest.xap"
            with zipfile.ZipFile(bad, "w") as zf:
                zf.writestr("App.dll", b"MZ")
            with self.assertRaises(ValueError):
                xap_batch.inspect_xap(bad)

    def test_fat16_bcd_read_and_grow_clusters(self):
        original = b"BCD-ORIG-" + bytes(range(256)) * 6  # 1545 bytes (2 clusters)
        vol = build_minimal_fat16(original)
        fat = install_xap.Fat16Image(vol)
        self.assertEqual(fat.read_file(["EFI", "Microsoft", "Boot", "BCD"]), original)

        grown = b"BCD-GROWN-" + bytes(range(256)) * 20  # 5130 bytes (6 clusters)
        fat.write_file(["EFI", "Microsoft", "Boot", "BCD"], grown)
        fat2 = install_xap.Fat16Image(fat.data)
        self.assertEqual(fat2.read_file(["EFI", "Microsoft", "Boot", "BCD"]), grown)

    def test_timeout_honors_long_budget_and_stops_on_current_batch(self):
        with tempfile.TemporaryDirectory() as directory:
            overlay = Path(directory) / "overlay.qcow2"
            overlay.write_bytes(b"DEPLOY_BATCH_COMPLETE=old\n")
            batch = Mock(id="current", completion_marker=b"DEPLOY_BATCH_COMPLETE=current\n")
            proc = Mock()
            proc.poll.return_value = None
            now = 0

            def tick(seconds):
                nonlocal now
                now += seconds
                if now == 103:
                    overlay.write_bytes(batch.completion_marker)

            with patch.object(install_xap.time, "monotonic", lambda: now), \
                    patch.object(install_xap.time, "sleep", tick):
                with self.assertRaisesRegex(TimeoutError, "within 3s"):
                    install_xap.wait_for_deployment(proc, overlay, batch, 3)
                self.assertEqual(now, 3)
                install_xap.wait_for_deployment(proc, overlay, batch, 600)
                self.assertEqual(now, 103)
                proc.poll.return_value = proc.returncode = 1
                with self.assertRaisesRegex(RuntimeError, "code 1"):
                    install_xap.wait_for_deployment(proc, overlay, batch, 600)

    def test_no_implicit_write_to_user_deployer(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(install_xap.subprocess, "run") as run:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "Missing deployer"):
                install_xap.ensure_deployer_binary(root / "missing.exe", root)
            run.assert_not_called()
            template = install_xap.ensure_deployer_binary(None, root)
            self.assertEqual(template.parent, root)
            run.assert_called_once_with([install_xap.DEPLOYER_BUILD, template], check=True)

    def test_success_log_cannot_replace_an_installed_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            template = work / "deployer.exe"
            template.write_bytes(xap_batch.DEPLOYER_TEMPLATE)
            paths, manifests = [], []
            for i in (1, 2):
                pid = f"{{A002C8D1-99B4-4274-91A5-C02E53F0C11{i}}}"
                xml = f'<Deployment><App ProductID="{pid}"/></Deployment>'.encode()
                path = work / f"app{i}.xap"
                with zipfile.ZipFile(path, "w") as zf:
                    zf.writestr("WMAppManifest.xml", xml)
                paths.append(path)
                manifests.append(xml)
            batch = xap_batch.prepare_batch(paths, work, template)
            records = "".join(f"XAP={app.stage_name}\nPRODUCT_ID={app.product_id}\nSTATUS=OK\n"
                              for app in batch.xaps)
            log = f"BATCH={batch.id}\n{records}".encode() + batch.completion_marker
            image = work / "Data.img"
            with patch.object(install_xap, "ntfscat_bytes", side_effect=[log, *manifests]) as read:
                install_xap.verify_deployment({}, image, batch)
                self.assertEqual([call.args[-1] for call in read.call_args_list],
                                 [batch.log_path] + [f"programs/{app.product_id}/Install/WMAppManifest.xml"
                                                     for app in batch.xaps])
            for problem in (manifests[0], subprocess.CalledProcessError(1, "ntfscat")):
                with self.subTest(problem=problem), patch.object(
                        install_xap, "ntfscat_bytes", side_effect=[log, manifests[0], problem]):
                    with self.assertRaisesRegex(RuntimeError, "Installed manifest"):
                        install_xap.verify_deployment({}, image, batch)
            with patch.object(install_xap, "ntfscat_bytes", return_value=log.replace(batch.id.encode(), b"stale")) as read:
                with self.assertRaisesRegex(RuntimeError, "completion marker"):
                    install_xap.verify_deployment({}, image, batch)
                read.assert_called_once_with({}, image, batch.log_path)


if __name__ == "__main__":
    unittest.main()
