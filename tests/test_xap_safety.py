"""Host-side safety checks for the Lumia 820 WP 8.0 XAP installer."""
# SPDX-License-Identifier: GPL-2.0-or-later
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from emulator.lumia820 import install_xap as installer


class InstallerSafetyTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve() / "project with spaces"
        self.guest = self.root / "guest"
        self.guest.mkdir(parents=True)
        self.runtime = self.root / "runtime"
        self.runtime.mkdir()
        self.enterContext(patch.object(installer, "ROOT", self.root))
        self.enterContext(patch.object(installer, "RUNTIME", self.runtime))
        self.qemu_img = self.runtime / "qemu-img"
        self.disk = self.runtime / "input.qcow2"
        self.disk.write_bytes(b"input")
        self.output = self.runtime / "new disk.qcow2"

    def test_refuses_existing_files_and_aliases_before_conversion(self):
        base = self.root / "downloads/base.qcow2"
        base.parent.mkdir()
        base.write_bytes(b"original base")
        stock = self.guest / "stock.qcow2"
        stock.symlink_to(base)
        middle = self.runtime / "intermediate.qcow2"
        middle.write_bytes(b"intermediate")
        package = self.root / "input.xap"
        package.write_bytes(b"package")
        broken = self.runtime / "broken.qcow2"
        broken.symlink_to(self.root / "missing")
        loop = self.runtime / "loop.qcow2"
        loop.symlink_to(loop)
        paths = [stock, broken, loop, self.runtime / "missing/../input.qcow2"]
        inputs = (base, middle, self.disk, package)
        originals = [p.read_bytes() for p in inputs]
        for path in inputs:
            link = self.runtime / (path.name + "-symlink.qcow2")
            link.symlink_to(path)
            alias = self.runtime / (path.name + "-hardlink.qcow2")
            os.link(path, alias)
            paths.extend((path, link, alias))
        with patch.object(installer.subprocess, "run") as convert:
            for path in paths:
                with self.subTest(path=path), self.assertRaises(ValueError):
                    installer.publish_overlay(self.qemu_img, self.disk, path, middle, "qcow2")
            convert.assert_not_called()
        self.assertEqual([p.read_bytes() for p in inputs], originals)
        self.assertTrue(stock.is_symlink())
        self.assertTrue(broken.is_symlink())

    def test_rejects_guest_in_both_directions_and_requires_qcow2(self):
        outside = self.guest / "outside"
        outside.symlink_to(self.runtime)
        inside = self.runtime / "inside"
        inside.symlink_to(self.guest)
        for path in (outside / "disk.qcow2", inside / "disk.qcow2", self.guest / "new/disk.qcow2",
                     self.runtime / "dev.raw", self.runtime / "dev.vhd", self.runtime / "dev"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                installer.validate_output(path)
        self.assertFalse((self.guest / "new").exists())
        self.assertEqual(installer.validate_output(self.output), self.output)

    def test_private_conversion_preserves_old_temp_alias_and_backing(self):
        old_temp = self.output.parent / f".{self.output.name}.tmp.{os.getpid()}"
        old_temp.symlink_to(self.disk)
        raw = self.root / "deployment.raw"
        raw.touch()

        def convert(command, check):
            self.assertEqual(command[:-1], [self.qemu_img, "convert", "-f", "raw", "-O", "qcow2",
                                            "-b", self.disk, "-F", "qcow2", raw])
            temporary = command[-1]
            self.assertEqual(temporary.parent.parent, self.output.parent)
            self.assertEqual(temporary.parent.stat().st_mode & 0o077, 0)
            self.assertFalse(os.path.lexists(temporary))
            self.assertFalse(self.output.exists())
            temporary.write_bytes(b"converted")

        with patch.object(installer.subprocess, "run", side_effect=convert):
            installer.publish_overlay(self.qemu_img, raw, self.output, self.disk, "qcow2")
        self.assertEqual(self.output.read_bytes(), b"converted")
        self.assertEqual(self.disk.read_bytes(), b"input")
        self.assertTrue(old_temp.is_symlink())
        self.assertEqual(list(self.runtime.glob(".wp80-xap-*")), [])

    def test_publication_fails_if_another_process_claimed_output(self):
        def convert(command, check):
            command[-1].write_bytes(b"converted")
            self.output.symlink_to(self.disk)

        with patch.object(installer.subprocess, "run", side_effect=convert), self.assertRaises(FileExistsError):
            installer.publish_overlay(self.qemu_img, self.disk, self.output, None, None)
        self.assertTrue(self.output.is_symlink())
        self.assertEqual(self.disk.read_bytes(), b"input")
        self.assertEqual(list(self.runtime.glob(".wp80-xap-*")), [])

    def test_failed_conversion_leaves_no_output(self):
        def convert(command, check):
            command[-1].write_bytes(b"incomplete")
            raise subprocess.CalledProcessError(1, command)

        with patch.object(installer.subprocess, "run", side_effect=convert), self.assertRaises(subprocess.CalledProcessError):
            installer.publish_overlay(self.qemu_img, self.disk, self.output, None, None)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.runtime.glob(".wp80-xap-*")), [])

    def create_dependencies(self, prefix):
        library = prefix / "lib/libhivex.0.dylib"
        library.parent.mkdir(parents=True)
        library.touch()
        tools = prefix / "sbin"
        tools.mkdir()
        for name in ("ntfsfix", "ntfscp", "ntfscat"):
            path = tools / name
            path.touch(mode=0o755)
        return library, tools

    def test_dependencies_ignore_unselected_verification_and_path(self):
        lib, tools = self.create_dependencies(self.root / "verification/old run")
        prefix = self.root / "brew"
        prefix.mkdir()
        (prefix / "lib").symlink_to(lib.parent)
        (prefix / "sbin").symlink_to(tools)
        with patch.object(installer, "INSTALL_PREFIXES", (prefix,)), patch.dict(os.environ, {"PATH": str(tools)}, clear=True):
            with self.assertRaises(ValueError):
                installer.locate_hivex_lib(None)
            with self.assertRaises(ValueError):
                installer.locate_ntfs_tools(None)
            self.assertEqual(installer.locate_hivex_lib(lib), lib)
            self.assertEqual(installer.locate_ntfs_tools(tools)["ntfscp"], tools / "ntfscp")

    def test_selected_dependencies_never_fall_back(self):
        prefix = self.root / "brew"
        lib, tools = self.create_dependencies(prefix)
        self.enterContext(patch.object(installer, "INSTALL_PREFIXES", (prefix,)))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.assertEqual(installer.locate_hivex_lib(None), lib)
        self.assertEqual(installer.locate_ntfs_tools(None)["ntfsfix"], tools / "ntfsfix")
        bad = self.root / "missing"
        for variable, locate, valid in (("WP8_HIVEX_LIB", installer.locate_hivex_lib, lib),
                                        ("WP8_NTFS_BIN", installer.locate_ntfs_tools, tools)):
            with self.subTest(variable=variable):
                os.environ[variable] = str(valid)
                self.assertEqual(locate(None), locate(valid))
                with self.assertRaises(ValueError):
                    locate(bad)
                os.environ[variable] = str(bad)
                with self.assertRaises(ValueError):
                    locate(None)
                self.assertTrue(locate(valid))
        (tools / "ntfscat").chmod(0o644)
        with self.assertRaises(ValueError):
            installer.locate_ntfs_tools(tools)

    def test_input_formats_and_relative_backing_path(self):
        with patch.object(installer.subprocess, "run") as probe:
            probe.return_value.stdout = json.dumps({"format": "raw"})
            self.assertEqual(installer.probe_image_info(self.qemu_img, self.disk), ("raw", None, None))
            backing = self.runtime / "backing.raw"
            probe.return_value.stdout = json.dumps({"format": "qcow2", "backing-filename": backing.name,
                                                     "backing-filename-format": "raw"})
            with self.assertRaises(ValueError):
                installer.probe_image_info(self.qemu_img, self.disk)
            backing.touch()
            self.assertEqual(installer.probe_image_info(self.qemu_img, self.disk), ("qcow2", backing, "raw"))
            for info in ({"format": "vpc"}, {"format": "vmdk"}, {}, []):
                probe.return_value.stdout = json.dumps(info)
                with self.subTest(info=info), self.assertRaises(ValueError):
                    installer.probe_image_info(self.qemu_img, self.disk)

    def test_requires_exact_9903_dsdt_hash(self):
        raw = self.root / "disk.raw"
        size = 0x12F3C
        dsdt = b"DSDT" + size.to_bytes(4, "little") + bytes(size - 8)
        with patch.dict(installer.DSDT_SHA256, {size: sha256(dsdt).hexdigest()}):
            with raw.open("wb") as f:
                f.seek(installer.DSDT_OFFSET)
                f.write(dsdt)
            installer.verify_wp80_disk(raw)
            with raw.open("r+b") as f:
                f.seek(-1, os.SEEK_END)
                f.write(b"X")
            with self.assertRaisesRegex(ValueError, "9903"):
                installer.verify_wp80_disk(raw)

    def test_unsupported_firmware_stops_before_partition_access(self):
        for tool in (self.qemu_img, self.runtime / "qemu-system-arm-wp"):
            tool.touch(mode=0o755)
        lib, tools = self.create_dependencies(self.root / "dependencies")
        args = argparse.Namespace(xap=[self.root / "app.xap"], timeout=60, disk=self.disk, output=self.output,
                                  hivex_lib=lib, ntfs_bin=tools, deployer=None, stage_only=True)
        self.enterContext(patch.object(installer, "ensure_deployer_binary"))
        self.enterContext(patch.object(installer.xap_batch, "prepare_batch"))
        partitions = self.enterContext(patch.object(installer, "parse_gpt_partitions"))
        hivex = self.enterContext(patch.object(installer, "Hivex"))
        cyan_size = 0x131EE
        cyan = b"DSDT" + cyan_size.to_bytes(4, "little") + bytes(cyan_size - 8)
        self.enterContext(patch.dict(installer.DSDT_SHA256, {cyan_size: sha256(cyan).hexdigest()}))

        def fake_qemu_img(command, **kwargs):
            self.assertEqual(command[0], self.qemu_img)
            if command[1] == "info":
                return subprocess.CompletedProcess(command, 0, stdout='{"format": "qcow2"}')
            self.assertEqual(command[1:-1], ["convert", "-f", "qcow2", "-O", "raw", self.disk])
            with command[-1].open("wb") as f:
                f.seek(installer.DSDT_OFFSET)
                f.write(table)

        with patch.object(installer.subprocess, "run", side_effect=fake_qemu_img):
            for name, table in (("Cyan", cyan), ("unknown", b"DSDT"), ("truncated", b"")):
                with self.subTest(firmware=name), self.assertRaisesRegex(ValueError, "9903"):
                    installer.install_xaps(args)
        partitions.assert_not_called()
        hivex.assert_not_called()
        self.assertEqual(self.disk.read_bytes(), b"input")
        self.assertFalse(self.output.exists())
