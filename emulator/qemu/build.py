#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the patched ARM emulator and qemu-img on macOS (Python 3.11+)."""

import argparse
import fcntl
import hashlib
from pathlib import Path
import os
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCK = HERE / "sources.lock"
SERIES = HERE / "patches/series"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def source_archive(cache, repo, commit, expected):
    name = f"{repo.split('/')[-1]}-{commit[:10]}.tar.gz"
    archive = cache / name
    if not archive.exists():
        cache.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=cache) as staging:
            temp = Path(staging) / name
            subprocess.run(["curl", "-fL", "--retry", "2", "-o", temp,
                            f"https://codeload.github.com/{repo}/tar.gz/{commit}"], check=True)
            if digest(temp) != expected:
                raise ValueError(f"SHA-256 mismatch for downloaded {name}")
            temp.replace(archive)
    elif digest(archive) != expected:
        raise ValueError(f"SHA-256 mismatch for cached {archive}")
    return archive


def prepare_source(work, cache):
    source = work / "qemu"
    patches = [SERIES.parent / name for name in SERIES.read_text().splitlines() if name]
    stamp = ".windows-phone-source"
    version = hashlib.sha256()
    for path in (Path(__file__), LOCK, SERIES, *patches):
        version.update(path.read_bytes())
    if source.exists():
        if (source / stamp).is_file() and (source / stamp).read_text() == version.hexdigest():
            return source
        raise ValueError(f"{source} contains a different source tree. Choose a new work directory.")

    with TemporaryDirectory(dir=work) as staging:
        tree = Path(staging) / "qemu"
        for line in LOCK.read_text().splitlines():
            if not line or line.startswith("#"):
                continue
            repo, commit, checksum = line.split()
            name = repo.split("/")[-1]
            archive = source_archive(cache, repo, commit, checksum)
            dest = tree if name == "qemu-alpha" else tree / "subprojects" / name
            dest.mkdir()
            subprocess.run(["tar", "-xf", archive, "-C", dest, "--strip-components=1"], check=True)
            overlay = tree / "subprojects/packagefiles" / name
            if overlay.is_dir():
                shutil.copytree(overlay, dest, dirs_exist_ok=True)
        # Keep git apply independent of any enclosing checkout.
        env = os.environ | {"GIT_CEILING_DIRECTORIES": str(tree.parent)}
        for patch in patches:
            subprocess.run(["git", "apply", "--whitespace=nowarn", patch], cwd=tree, env=env, check=True)
        (tree / stamp).write_text(version.hexdigest())
        tree.rename(source)
    return source


def install(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as staging:
        temp = Path(staging) / destination.name
        shutil.copy2(source, temp)
        temp.replace(destination)


def build(args):
    work = args.work.resolve()
    if any(c.isspace() or c == ":" for c in str(work)):
        raise ValueError("QEMU requires a work directory without spaces or colons, e.g. /tmp/wp-qemu")
    work.mkdir(parents=True, exist_ok=True)
    with (work / ".build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        source = prepare_source(work, args.cache.resolve() if args.cache else work / "cache")
        obj = work / "obj"
        obj.mkdir(exist_ok=True)
        subprocess.run([source / "configure", "--target-list=arm-softmmu", f"--python={sys.executable}",
                        "--enable-fdt=internal", "--enable-pixman", "--enable-png", "--enable-slirp",
                        "--enable-cocoa", "--enable-tools", "--disable-docs", "--disable-debug-info",
                        "--disable-werror", "--disable-rust", "--disable-sdl", "--disable-gtk",
                        "--disable-vnc", "--disable-guest-agent"], cwd=obj, check=True)
        subprocess.run(["ninja", "-C", obj, "qemu-system-arm", "qemu-img"], check=True)
        if args.metal:
            shader = source / "hw/display/qcom-adreno-metal.metal"
            air = obj / "qcom-adreno-a2xx.air"
            library = obj / "qcom-adreno-a2xx.metallib"
            subprocess.run(["xcrun", "-sdk", "macosx", "metal", "-fno-fast-math", "-ffp-contract=on",
                            "-c", shader, "-o", air], check=True)
            subprocess.run(["xcrun", "-sdk", "macosx", "metallib", air, "-o", library], check=True)
            install(library, args.runtime / "pc-bios" / library.name)
        install(source / "pc-bios/vgabios-stdvga.bin", args.runtime / "pc-bios/vgabios-stdvga.bin")
        install(obj / "qemu-img", args.runtime / "qemu-img")
        install(obj / "qemu-system-arm", args.runtime / "qemu-system-arm-wp")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="Dedicated source and Ninja build directory")
    parser.add_argument("--cache", type=Path, help="Existing or new cache for the locked source archives")
    parser.add_argument("--runtime", type=Path, default=ROOT / "runtime", help="Install directory")
    parser.add_argument("--metal", action="store_true", help="Also compile the optional Metal shader")
    try:
        build(parser.parse_args())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
