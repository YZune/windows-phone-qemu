"""Regression tests for the host/guest XAP batch contract."""
# SPDX-License-Identifier: GPL-2.0-or-later
import ctypes
from contextlib import chdir
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid
import zipfile

from emulator.lumia820 import xap_batch

SERVICE = Path(__file__).resolve().parents[1] / "emulator/lumia820/xap_deployer"
PRODUCT = "{A1B2C3D4-E5F6-4789-ABCD-EF0123456789}"
OTHER = "{11223344-5566-7788-99AA-BBCCDDEEFF00}"


def manifest(product=PRODUCT):
    return (f'<Deployment xmlns="http://schemas.microsoft.com/windowsphone/2012/deployment">'
            f'<!-- <App ProductID="{OTHER}"/> -->'
            f'<App xmlns="" ProductID="{product.lower()}" Title="App"/></Deployment>')


class XapBatchTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "with spaces"
        self.directory.mkdir()
        self.template = self.directory / "service.exe"
        self.template.write_bytes(b"MZ" + xap_batch.DEPLOYER_TEMPLATE + b"end")

    def package(self, name="Example", xml=None, method=zipfile.ZIP_DEFLATED):
        path = self.directory / f"{name}.xap"
        with zipfile.ZipFile(path, "w", method) as archive:
            archive.writestr("WMAppManifest.xml", xml or manifest())
        return path

    def test_manifest_uses_only_the_app_element(self):
        for encoding in ("utf-8", "utf-16"):
            for method in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
                with self.subTest(encoding=encoding, method=method):
                    app = self.package(xml=manifest().encode(encoding), method=method)
                    self.assertEqual(xap_batch.inspect_xap(app).product_id, PRODUCT)

    def test_ambiguous_or_invalid_manifests_fail_before_staging(self):
        invalid = [
            manifest().replace("<App xmlns", "<App productid='other' xmlns"),
            manifest().replace("<App xmlns", "<App xmlns:x='urn:test' x:ProductID='other' xmlns"),
            manifest().replace("</Deployment>", f'<App ProductID="{OTHER}"/></Deployment>'),
            f'<Deployment><Child><App ProductID="{PRODUCT}"/></Child></Deployment>',
            f'<Deployment><!-- <App ProductID="{PRODUCT}"/> --></Deployment>',
            "<!DOCTYPE Deployment>" + manifest(),
            manifest("not-a-guid"), manifest(PRODUCT[:-1]), manifest(PRODUCT.replace("-", "")),
            manifest("{" + PRODUCT + "}"), manifest(str(uuid.UUID(int=0))),
            manifest() + (" " * xap_batch.MAX_MANIFEST_SIZE),
        ]
        for index, xml in enumerate(invalid):
            with self.subTest(index=index), self.assertRaises(ValueError):
                xap_batch.inspect_xap(self.package(xml=xml))
        for alias in ("./wmappmanifest.xml", ".//WMAppManifest.xml", "../WMAppManifest.xml", r".\WmAppManifest.xml",
                      "WMAppManifest.xml.", "WMAppManifest.xml "):
            app = self.package()
            with zipfile.ZipFile(app, "a") as archive:
                archive.writestr(alias, manifest(OTHER))
            with self.subTest(alias=alias), self.assertRaises(ValueError):
                xap_batch.inspect_xap(app)

    def test_bound_template_and_snapshot_are_unique_and_stable(self):
        app = self.package()
        original = app.read_bytes()
        batch = xap_batch.prepare_batch([app], self.directory, self.template)
        again = xap_batch.prepare_batch([app], self.directory, self.template)
        self.assertNotEqual(batch.id, again.id)
        self.assertNotEqual(batch.log_path, again.log_path)
        self.assertRegex(batch.id, r"^[0-9a-f]{32}$")
        self.assertEqual(batch.xaps[0].stage_name, f"wp8xap_{batch.id}_00.xap")
        app.write_bytes(b"changed after validation")
        self.assertEqual(batch.xaps[0].path.read_bytes(), original)
        exe = batch.deployer_path.read_bytes()
        self.assertNotIn(batch.completion_marker, exe)
        self.assertEqual(len(exe), self.template.stat().st_size)
        self.assertEqual(struct.unpack_from("<32sI16s32s", exe, 2 + 16),
                         (batch.id.encode(), 1, uuid.UUID(PRODUCT).bytes_le, hashlib.sha256(original).digest()))
        for template in (batch.deployer_path, self.directory / "old.exe", self.directory / "duplicate.exe"):
            if template != batch.deployer_path:
                template.write_bytes(b"MZ" if template.name == "old.exe" else xap_batch.DEPLOYER_TEMPLATE * 2)
            with self.subTest(template=template.name), self.assertRaisesRegex(ValueError, "Rebuild"):
                xap_batch.prepare_batch([app], self.directory, template)

    def test_limits_and_duplicate_products(self):
        apps = [self.package(str(i), manifest(str(uuid.UUID(int=i + 1)))) for i in range(32)]
        self.assertEqual(len(xap_batch.prepare_batch(apps, self.directory, self.template).xaps), 32)
        for paths, message in (([], "32"), (apps + [apps[0]], "32"), (apps[:1] * 2, "Duplicate ProductID")):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                xap_batch.prepare_batch(paths, self.directory, self.template)

    def test_verify_log_requires_exact_order_once_and_completion(self):
        apps = [self.package(), self.package("Other", manifest(OTHER))]
        batch = xap_batch.prepare_batch(apps, self.directory, self.template)
        first, second = (f"XAP={app.stage_name}\nPRODUCT_ID={app.product_id}\nSTATUS=OK\n" for app in batch.xaps)
        header = f"BATCH={batch.id}\n"
        footer = batch.completion_marker.decode()
        good = header + first + second + footer
        batch.verify_log(good)
        batch.verify_log(good.encode())
        for bad in (good.replace(batch.id, "0" * 32), good.replace(header, ""),
                    good.replace(first, ""), good.replace(second, first), good.replace(first, first * 2),
                    good.replace("STATUS=OK", "STATUS=ERROR"), good.replace("STATUS=OK", "STATUS=OK\nSTATUS=OK"),
                    good.replace(PRODUCT, OTHER), good.replace(batch.xaps[0].stage_name, "other.xap"),
                    header + second + first + footer, good[:-1], good + footer, good + "# trailing\n",
                    good.replace(footer, ""), good.replace(footer, "DEPLOY_BATCH_COMPLETE\n")):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                batch.verify_log(bad)

    def test_service_scope_digest_replay_and_completion(self):
        cc = shutil.which("cc")
        if not cc:
            self.skipTest("C compiler unavailable")
        harness = self.directory / "harness.c"
        harness.write_text(GUEST_HARNESS)
        shared = self.directory / "guest.so"
        subprocess.run([cc, "-dynamiclib" if sys.platform == "darwin" else "-shared", "-fPIC", "-std=c11",
                        "-Wall", "-Werror", f"-I{SERVICE}", harness, SERVICE / "batch_slot.c", "-o", shared],
                       check=True)
        service = ctypes.CDLL(str(shared))
        digest_callback = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p)
        digest = hashlib.sha256()

        @digest_callback
        def hash_data(data, size, output):
            nonlocal digest
            if output:
                ctypes.memmove(output, digest.digest(), 32)
                digest = hashlib.sha256()
            else:
                digest.update(ctypes.string_at(data, size))

        service.deploy.argtypes = [ctypes.c_char_p, digest_callback]
        docs = self.directory / "Users/Public/Documents"
        docs.mkdir(parents=True)
        unrelated = docs / "unrelated.xap"
        unrelated.write_bytes(b"untouched")
        app = self.package()

        with chdir(self.directory):
            for scenario in ("ok", "tampered", "collision", "interrupted", "bad-count", "bad-id"):
                with self.subTest(scenario=scenario):
                    batch = xap_batch.prepare_batch([app], self.directory, self.template)
                    request = bytearray(batch.deployer_path.read_bytes()[2:-3])
                    stage = Path(batch.xaps[0].stage_name)
                    stage.write_bytes(b"wrong content" if scenario == "tampered" else app.read_bytes())
                    active = docs / ("_" + stage.name)
                    log = Path(batch.log_path)
                    if scenario == "collision":
                        active.write_bytes(b"untouched")
                    elif scenario == "interrupted":
                        log.write_bytes(b"existing partial log")
                    elif scenario == "bad-count":
                        struct.pack_into("<I", request, 48, 33)
                    elif scenario == "bad-id":
                        request[16] = ord("\\")
                    self.assertEqual(service.deploy(bytes(request), hash_data), int(scenario == "ok"))
                    self.assertEqual(unrelated.read_bytes(), b"untouched")
                    if scenario.startswith("bad-"):
                        self.assertFalse(log.exists())
                        continue
                    result = log.read_bytes()
                    self.assertEqual(service.deploy(bytes(request), hash_data), 0)
                    self.assertEqual(log.read_bytes(), result)
                    if scenario == "interrupted":
                        self.assertEqual(result, b"existing partial log")
                        continue
                    self.assertTrue(result.endswith(batch.completion_marker))
                    self.assertEqual(result.index(batch.completion_marker) % 512, 0)
                    self.assertGreaterEqual(result.index(batch.completion_marker), 1024)
                    if scenario == "ok":
                        batch.verify_log(result)
                        self.assertFalse(stage.exists())
                    else:
                        with self.assertRaises(RuntimeError):
                            batch.verify_log(result)
                    if scenario == "collision":
                        self.assertEqual(active.read_bytes(), b"untouched")
                    else:
                        self.assertFalse(active.exists())

            apps = [self.package(str(i), manifest(str(uuid.UUID(int=i + 1)))) for i in range(32)]
            batch = xap_batch.prepare_batch(apps, self.directory, self.template)
            for info in batch.xaps:
                shutil.copyfile(info.path, info.stage_name)
            request = batch.deployer_path.read_bytes()[2:-3]
            # A full batch including every deploy/update fallback must fit in
            # the preallocated log without truncating the completion marker.
            self.assertEqual(service.deploy(request, hash_data), 32)
            result = Path(batch.log_path).read_bytes()
            self.assertEqual(result.count(b"STATUS=ERROR\n"), 32)
            self.assertTrue(result.endswith(batch.completion_marker))
            self.assertEqual(service.deploy(request, hash_data), 0)


# Run the actual service control flow with local files, a Python SHA-256
# provider and a synchronous stand-in for PacManSvc. Windows ARM pointers are
# 32-bit, so only the platform-dependent COM size assertion is inapplicable.
GUEST_HARNESS = r"""
#include <stdio.h>
#include "xap_batch.h"

#define __declspec(x)
#define __stdcall
#define _Static_assert(...)
#define memcpy service_memcpy
#define memset service_memset
#include "deployer.c"

static char *local_path(LPCWSTR path) {
    static char name[260];
    unsigned i = 0;
    path += 8; /* C:\Data\ */
    while (*path) {
        name[i++] = *path == '\\' ? '/' : (char)*path;
        path++;
    }
    name[i] = 0;
    return name;
}

HANDLE CreateFileW(LPCWSTR path, DWORD access, DWORD share, void *a, DWORD mode, DWORD flags, HANDLE b) {
    FILE *file = fopen(local_path(path), mode == CREATE_NEW ? "wbx" : "rb");
    return file ? file : INVALID_HANDLE_VALUE;
}
BOOL ReadFile(HANDLE file, void *buf, DWORD count, DWORD *got, void *ctx) {
    *got = (DWORD)fread(buf, 1, count, file);
    return !ferror(file);
}
BOOL WriteFile(HANDLE file, const void *buf, DWORD count, DWORD *put, void *ctx) {
    *put = (DWORD)fwrite(buf, 1, count, file);
    return !ferror(file);
}
DWORD SetFilePointer(HANDLE file, int32_t offset, int32_t *high, DWORD origin) {
    return fseek(file, offset, SEEK_SET) == 0 ? (DWORD)offset : 0xffffffffu;
}
BOOL FlushFileBuffers(HANDLE file) { return fflush(file) == 0; }
BOOL GetVolumeNameForVolumeMountPointW(LPCWSTR path, LPWSTR volume, DWORD n) { return 0; }
BOOL CloseHandle(HANDLE file) { return fclose(file) == 0; }
BOOL DeleteFileW(LPCWSTR name) { return remove(local_path(name)) == 0; }
DWORD GetLastError(void) { return 80; }
void Sleep(DWORD ms) {}
HANDLE RegisterServiceCtrlHandlerExW(LPCWSTR s, LPHANDLER_FUNCTION_EX f, void *ctx) { return 0; }
BOOL SetServiceStatus(HANDLE h, SERVICE_STATUS *s) { return 1; }
BOOL StartServiceCtrlDispatcherW(const SERVICE_TABLE_ENTRYW *t) { return 1; }

typedef void (*Hash)(const BYTE *, DWORD, BYTE *);
static Hash digest;
int32_t BCryptOpenAlgorithmProvider(HANDLE *a, LPCWSTR b, LPCWSTR c, DWORD d) { return 0; }
int32_t BCryptCloseAlgorithmProvider(HANDLE a, DWORD b) { return 0; }
int32_t BCryptCreateHash(HANDLE a, HANDLE *b, BYTE *c, DWORD d, BYTE *e, DWORD f, DWORD g) { return 0; }
int32_t BCryptHashData(HANDLE a, BYTE *buf, DWORD n, DWORD flags) { digest(buf, n, 0); return 0; }
int32_t BCryptFinishHash(HANDLE a, BYTE *buf, DWORD n, DWORD flags) { digest(0, 0, buf); return 0; }
int32_t BCryptDestroyHash(HANDLE a) { return 0; }

static int deployments, fail_all;
static HRESULT begin(IPMDeploymentManager *mgr, const PM_DEPLOY_INFO *info) {
    deployments++;
    return fail_all ? -1 : 0;
}
static HRESULT update(IPMDeploymentManager *mgr, const PM_DEPLOY_INFO *info) { return -1; }
static uint32_t release(IPMDeploymentManager *mgr) { return 0; }
HRESULT CoInitializeEx(void *p, DWORD d) { return 0; }
void CoUninitialize(void) {}
HRESULT CoCreateInstance(const WP8_GUID *g, void *p, DWORD d, const WP8_GUID *i, void **out) {
    static IPMDeploymentManagerVtbl table = {
        .Release=release, .BeginDeployPackage=begin, .BeginUpdateDeployedPackage=update
    };
    static IPMDeploymentManager mgr = {&table};
    *out = &mgr;
    return 0;
}
BSTR SysAllocString(LPCWSTR s) { return (BSTR)s; }
void SysFreeString(BSTR s) {}
DWORD GetFileAttributesW(LPCWSTR s) { return !fail_all && deployments ? 0 : INVALID_FILE_ATTRIBUTES; }
BOOL GetFileTime(HANDLE h, FILETIME *a, FILETIME *b, FILETIME *c) { return 1; }

int deploy(const XapTemplate *request, Hash hash) {
    deployments = log_length = log_failed = 0;
    fail_all = request->batch.count == MAX_XAPS;
    digest = hash;
    run_once(&request->batch);
    return deployments;
}
"""


if __name__ == "__main__":
    unittest.main()
