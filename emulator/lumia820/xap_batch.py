# SPDX-License-Identifier: GPL-2.0-or-later
"""Build and verify one Lumia 820 XAP deployment request (Python 3.11+)."""

from collections.abc import Sequence
from dataclasses import dataclass
import hashlib
from pathlib import Path, PurePosixPath
import shutil
import struct
import uuid
import xml.etree.ElementTree as ET
import zipfile
import zlib

MAX_XAPS = 32
MAX_MANIFEST_SIZE = 2 * 1024 * 1024

# Keep these layouts in sync with xap_batch.h. The service only accepts the
# request in its own image, never a list supplied through Public Documents.
_MAGIC = b"WP8XAP-BATCH-V1\0"
_HEADER = struct.Struct("<32sI")
_ENTRY = struct.Struct("<16s32s")
DEPLOYER_TEMPLATE = _MAGIC + bytes(_HEADER.size + MAX_XAPS * _ENTRY.size)


@dataclass(frozen=True)
class XapInfo:
    path: Path
    product_id: str
    title: str
    platform_version: str
    stage_name: str
    manifest_name: str
    manifest_digest: bytes


@dataclass(frozen=True)
class XapBatch:
    id: str
    xaps: tuple[XapInfo, ...]
    deployer_path: Path

    @property
    def log_path(self) -> str:
        return f"wp8xap_{self.id}.log"

    @property
    def completion_marker(self) -> bytes:
        return f"DEPLOY_BATCH_COMPLETE={self.id}\n".encode("ascii")

    def verify_log(self, log: bytes | str) -> None:
        """Require one ordered success record per input and a final completion line."""
        if isinstance(log, bytes):
            try:
                log = log.decode("ascii")
            except UnicodeDecodeError as exc:
                raise RuntimeError("Invalid XAP deployment log encoding") from exc
        expected = [f"BATCH={self.id}"]
        for info in self.xaps:
            expected.extend((f"XAP={info.stage_name}", f"PRODUCT_ID={info.product_id}", "STATUS=OK"))
        expected.append(self.completion_marker.decode("ascii").rstrip("\n"))
        if not log.endswith(self.completion_marker.decode("ascii")):
            raise RuntimeError(f"Missing final completion marker for XAP batch {self.id}")
        lines = [line for line in log[:-1].split("\n") if not line.startswith("#")]
        if lines != expected:
            for want, got in zip(expected, lines):
                if got != want:
                    raise RuntimeError(f"XAP batch {self.id}: expected {want!r}, received {got!r}")
            raise RuntimeError(f"Unexpected number of records for XAP batch {self.id}")


def prepare_batch(paths: Sequence[Path], work_dir: Path, deployer_path: Path) -> XapBatch:
    """Snapshot inputs, then bind each parsed ProductID to its exact archive bytes."""
    if not 1 <= len(paths) <= MAX_XAPS:
        raise ValueError(f"Expected 1 to {MAX_XAPS} XAPs per batch")
    template = deployer_path.read_bytes()
    if template.count(DEPLOYER_TEMPLATE) != 1:
        raise ValueError(f"Missing unique, unused XAP batch slot in {deployer_path}. "
                         "Rebuild the service with xap_deployer/build.sh")

    batch_id = uuid.uuid4().hex
    directory = work_dir / f"wp8xap_{batch_id}"
    directory.mkdir(mode=0o700)
    xaps = []
    seen = set()
    request = bytearray(DEPLOYER_TEMPLATE)
    _HEADER.pack_into(request, len(_MAGIC), batch_id.encode("ascii"), len(paths))
    for index, path in enumerate(paths):
        if not path.is_file():
            raise ValueError(f"XAP file not found: {path}")
        snapshot = directory / str(index) / path.name
        snapshot.parent.mkdir()
        shutil.copyfile(path, snapshot)
        info = inspect_xap(snapshot, f"wp8xap_{batch_id}_{index:02d}.xap")
        if info.product_id in seen:
            raise ValueError(f"Duplicate ProductID {info.product_id} in input XAP list")
        seen.add(info.product_id)
        xaps.append(info)
        with snapshot.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").digest()
        offset = len(_MAGIC) + _HEADER.size + index * _ENTRY.size
        _ENTRY.pack_into(request, offset, uuid.UUID(info.product_id).bytes_le, digest)

    bound = directory / "WP8XapDeployer.exe"
    bound.write_bytes(template.replace(DEPLOYER_TEMPLATE, request, 1))
    return XapBatch(batch_id, tuple(xaps), bound)


class _ManifestBuilder(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise ValueError("WMAppManifest.xml must not contain a DTD")


def _read_manifest(path: Path) -> tuple[str, bytes]:
    try:
        with zipfile.ZipFile(path) as archive:
            manifests = []
            for entry in archive.infolist():
                member = PurePosixPath(entry.orig_filename.replace("\\", "/"))
                if "\x00" in entry.orig_filename or member.is_absolute() or ".." in member.parts:
                    raise ValueError(f"{path}: invalid XAP entry {entry.orig_filename!r}")
                name = str(member)
                if name.rstrip(" .").lower() == "wmappmanifest.xml":
                    if entry.is_dir() or name != name.rstrip(" ."):
                        raise ValueError(f"{path}: invalid manifest name {name!r}")
                    manifests.append(entry)
            if len(manifests) != 1:
                raise ValueError(f"{path}: expected exactly one WMAppManifest.xml at the root")
            manifest = manifests[0]
            if manifest.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise ValueError(f"{path}: unsupported WMAppManifest.xml compression")
            if max(manifest.file_size, manifest.compress_size) > MAX_MANIFEST_SIZE:
                raise ValueError(f"{path}: WMAppManifest.xml exceeds 2 MiB")
            name = PurePosixPath(manifest.filename.replace("\\", "/")).name
            return name, archive.read(manifest)
    except (zipfile.BadZipFile, RuntimeError, zlib.error) as exc:
        raise ValueError(f"{path}: invalid XAP archive ({exc})") from exc


def inspect_xap(path: Path, stage_name: str = "") -> XapInfo:
    """Read a single unambiguous App ProductID, including UTF-16 manifests."""
    if not path.is_file():
        raise ValueError(f"XAP file not found: {path}")
    manifest_name, data = _read_manifest(path)
    try:
        root = ET.fromstring(data, parser=ET.XMLParser(target=_ManifestBuilder()))
    except (ET.ParseError, LookupError, ValueError) as exc:
        raise ValueError(f"{path}: invalid WMAppManifest.xml ({exc})") from exc
    apps = [e for e in root.iter() if e.tag.rsplit("}", 1)[-1].lower() == "app"]
    if (root.tag.rsplit("}", 1)[-1] != "Deployment" or len(apps) != 1 or
            apps[0] not in root or apps[0].tag.rsplit("}", 1)[-1] != "App"):
        raise ValueError(f"{path}: expected exactly one <App> under <Deployment>")
    app = apps[0]
    keys = [k for k in app.attrib if k.rsplit("}", 1)[-1].lower() == "productid"]
    if keys != ["ProductID"]:
        raise ValueError(f"{path}: expected exactly one ProductID on <App>")
    raw_pid = app.attrib["ProductID"]
    try:
        product = uuid.UUID(raw_pid)
    except ValueError as exc:
        raise ValueError(f"{path}: invalid ProductID GUID {raw_pid!r}") from exc
    canonical = "{" + str(product).upper() + "}"
    if product.int == 0 or raw_pid.upper() not in (canonical, canonical[1:-1]):
        raise ValueError(f"{path}: invalid ProductID GUID {raw_pid!r}")
    return XapInfo(path.resolve(), canonical, app.get("Title", path.stem),
                   root.get("AppPlatformVersion", "unknown"), stage_name,
                   manifest_name, hashlib.sha256(data).digest())
