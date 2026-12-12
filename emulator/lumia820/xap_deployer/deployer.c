/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Windows Phone 8.0 ARMv7 Thumb deployment service. The host fills in a
 * read-only request in a private copy of the executable.
 */
#include "xap_batch.h"

extern const XapTemplate request;

typedef uint16_t WCHAR;
typedef uint32_t DWORD;
typedef int32_t HRESULT;
typedef int32_t BOOL;
typedef void *HANDLE;
typedef const WCHAR *LPCWSTR;
typedef WCHAR *LPWSTR;
typedef WCHAR *BSTR;
typedef uint8_t BYTE;

typedef struct {
    DWORD dwLowDateTime;
    DWORD dwHighDateTime;
} FILETIME;

typedef struct {
    DWORD dwServiceType;
    DWORD dwCurrentState;
    DWORD dwControlsAccepted;
    DWORD dwWin32ExitCode;
    DWORD dwServiceSpecificExitCode;
    DWORD dwCheckPoint;
    DWORD dwWaitHint;
} SERVICE_STATUS;

typedef void (__stdcall *LPSERVICE_MAIN_FUNCTIONW)(DWORD, LPWSTR *);
typedef DWORD (__stdcall *LPHANDLER_FUNCTION_EX)(DWORD, DWORD, void *, void *);

typedef struct {
    LPWSTR lpServiceName;
    LPSERVICE_MAIN_FUNCTIONW lpServiceProc;
} SERVICE_TABLE_ENTRYW;

__declspec(dllimport) HANDLE __stdcall CreateFileW(LPCWSTR, DWORD, DWORD, void *, DWORD, DWORD, HANDLE);
__declspec(dllimport) BOOL __stdcall ReadFile(HANDLE, void *, DWORD, DWORD *, void *);
__declspec(dllimport) BOOL __stdcall WriteFile(HANDLE, const void *, DWORD, DWORD *, void *);
__declspec(dllimport) DWORD __stdcall SetFilePointer(HANDLE, int32_t, int32_t *, DWORD);
__declspec(dllimport) BOOL __stdcall FlushFileBuffers(HANDLE);
__declspec(dllimport) BOOL __stdcall GetVolumeNameForVolumeMountPointW(LPCWSTR, LPWSTR, DWORD);
__declspec(dllimport) BOOL __stdcall CloseHandle(HANDLE);
__declspec(dllimport) BOOL __stdcall DeleteFileW(LPCWSTR);
__declspec(dllimport) DWORD __stdcall GetFileAttributesW(LPCWSTR);
__declspec(dllimport) BOOL __stdcall GetFileTime(HANDLE, FILETIME *, FILETIME *, FILETIME *);
__declspec(dllimport) void __stdcall Sleep(DWORD);
__declspec(dllimport) DWORD __stdcall GetLastError(void);

__declspec(dllimport) HANDLE __stdcall RegisterServiceCtrlHandlerExW(LPCWSTR, LPHANDLER_FUNCTION_EX, void *);
__declspec(dllimport) BOOL __stdcall SetServiceStatus(HANDLE, SERVICE_STATUS *);
__declspec(dllimport) BOOL __stdcall StartServiceCtrlDispatcherW(const SERVICE_TABLE_ENTRYW *);

__declspec(dllimport) HRESULT __stdcall CoInitializeEx(void *, DWORD);
__declspec(dllimport) void __stdcall CoUninitialize(void);
__declspec(dllimport) HRESULT __stdcall CoCreateInstance(const WP8_GUID *, void *, DWORD, const WP8_GUID *, void **);

__declspec(dllimport) BSTR __stdcall SysAllocString(LPCWSTR);
__declspec(dllimport) void __stdcall SysFreeString(BSTR);

__declspec(dllimport) int32_t __stdcall BCryptOpenAlgorithmProvider(HANDLE *, LPCWSTR, LPCWSTR, DWORD);
__declspec(dllimport) int32_t __stdcall BCryptCloseAlgorithmProvider(HANDLE, DWORD);
__declspec(dllimport) int32_t __stdcall BCryptCreateHash(HANDLE, HANDLE *, BYTE *, DWORD, BYTE *, DWORD, DWORD);
__declspec(dllimport) int32_t __stdcall BCryptHashData(HANDLE, BYTE *, DWORD, DWORD);
__declspec(dllimport) int32_t __stdcall BCryptFinishHash(HANDLE, BYTE *, DWORD, DWORD);
__declspec(dllimport) int32_t __stdcall BCryptDestroyHash(HANDLE);

#define GENERIC_READ            0x80000000u
#define GENERIC_WRITE           0x40000000u
#define FILE_SHARE_READ         1u
#define FILE_SHARE_WRITE        2u
#define CREATE_NEW              1u
#define OPEN_EXISTING           3u
#define FILE_ATTRIBUTE_NORMAL   0x80u
#define FILE_FLAG_WRITE_THROUGH 0x80000000u
#define FILE_BEGIN              0u
#define INVALID_HANDLE_VALUE    ((HANDLE)(uintptr_t)-1)
#define INVALID_FILE_ATTRIBUTES 0xFFFFFFFFu
#define CLSCTX_LOCAL_SERVER     4u

typedef struct {
    WP8_GUID ProductId;      /* +0x00 */
    BSTR     XapPath;        /* +0x10 */
    WP8_GUID InstanceId;     /* +0x14 */
    BYTE    *pLicense;       /* +0x24 */
    DWORD    cbLicense;      /* +0x28 */
    DWORD    IsNotFromStore; /* +0x2C */
    DWORD    Reserved;       /* +0x30 */
    WP8_GUID OfferId;        /* +0x34 */
    BSTR     OfferTitle;     /* +0x44 */
} PM_DEPLOY_INFO;            /* size = 0x48 */

_Static_assert(sizeof(PM_DEPLOY_INFO) == 0x48, "PM_DEPLOY_INFO size must be 0x48");

typedef struct IPMDeploymentManager IPMDeploymentManager;
typedef struct {
    HRESULT (__stdcall *QueryInterface)(IPMDeploymentManager *, const WP8_GUID *, void **);
    uint32_t (__stdcall *AddRef)(IPMDeploymentManager *);
    uint32_t (__stdcall *Release)(IPMDeploymentManager *);
    void *slot3;
    void *slot4;
    void *slot5;
    void *slot6_BeginInstall;
    void *slot7;
    HRESULT (__stdcall *BeginDeployPackage)(IPMDeploymentManager *, const PM_DEPLOY_INFO *);
    HRESULT (__stdcall *BeginUpdateDeployedPackage)(IPMDeploymentManager *, const PM_DEPLOY_INFO *);
} IPMDeploymentManagerVtbl;

struct IPMDeploymentManager {
    const IPMDeploymentManagerVtbl *lpVtbl;
};

static const WP8_GUID CLSID_PacManSvc = {
    0xB9E511FCu, 0xE364u, 0x497Au, {0xA1, 0x21, 0xB7, 0xB3, 0x61, 0x2C, 0xED, 0xCE}
};
static const WP8_GUID IID_IPMDeploymentManager = {
    0x35F785FAu, 0x1979u, 0x4A8Bu, {0xBC, 0x8F, 0xFD, 0x70, 0xEB, 0x0D, 0x15, 0x44}
};

/* Freestanding memcpy/memset fallbacks in case the compiler emits them. */
void *memcpy(void *dst, const void *src, uint32_t n) {
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    while (n--) *d++ = *s++;
    return dst;
}

void *memset(void *dst, int c, uint32_t n) {
    uint8_t *d = (uint8_t *)dst;
    while (n--) *d++ = (uint8_t)c;
    return dst;
}

static HANDLE g_log = INVALID_HANDLE_VALUE;
static HANDLE g_svc_status = 0;
static volatile int g_stop = 0;
static BYTE io_buffer[65536];

/* Each package emits under 320 bytes, including the deploy/update fallback.
 * Leave a sector for COM diagnostics, a padding comment and future errors. */
#define LOG_CAPACITY (12u * 1024u)
static const char completion[] = "DEPLOY_BATCH_COMPLETE=";
#define MARKER_SIZE (sizeof(completion) - 1 + BATCH_ID_SIZE + 1)
_Static_assert(LOG_CAPACITY >= 512 + 320 * MAX_XAPS, "XAP log too small");
_Static_assert(LOG_CAPACITY + MARKER_SIZE <= sizeof(io_buffer), "XAP log buffer too small");
static DWORD log_length;
static int log_failed;

/* Allocate the final length up front. Waiting until completion to move a
 * short log out of the NTFS MFT can leave stale file metadata on shutdown. */
static int reserve_log(void) {
    DWORD size = LOG_CAPACITY + MARKER_SIZE;
    DWORD written = 0;
    memset(io_buffer, ' ', size);
    io_buffer[LOG_CAPACITY - 1] = '\n';
    return WriteFile(g_log, io_buffer, size, &written, 0) && written == size &&
           FlushFileBuffers(g_log) && SetFilePointer(g_log, 0, 0, FILE_BEGIN) == 0;
}

static void log_write(const char *s, DWORD len) {
    DWORD written = 0;
    if (log_failed || len > LOG_CAPACITY - 2 - log_length ||
        !WriteFile(g_log, s, len, &written, 0) || written != len) {
        log_failed = 1;
        return;
    }
    log_length += len;
}

static void log_str(const char *s) {
    DWORD len = 0;
    while (s[len]) len++;
    log_write(s, len);
}

/* Publish a sector-aligned wakeup marker only after flushing all records.
 * The host verifies the complete NTFS file after QEMU closes the disk. */
static void finish_log(const XapBatch *batch) {
    char line[MARKER_SIZE];
    DWORD written = 0;
    log_str("#"); /* Comment out the preallocated spaces up to the newline. */
    if (log_failed || !FlushFileBuffers(g_log) ||
        SetFilePointer(g_log, LOG_CAPACITY, 0, FILE_BEGIN) != LOG_CAPACITY) return;
    memcpy(line, completion, sizeof(completion) - 1);
    memcpy(line + sizeof(completion) - 1, batch->id, BATCH_ID_SIZE);
    line[sizeof(line) - 1] = '\n';
    if (WriteFile(g_log, line, sizeof(line), &written, 0) && written == sizeof(line))
        FlushFileBuffers(g_log);
}

static void log_wstr_ascii(const WCHAR *ws) {
    char buf[520];
    uint32_t i = 0;
    while (ws[i] && i + 1 < sizeof(buf)) {
        WCHAR ch = ws[i];
        buf[i] = (ch >= 0x20 && ch < 0x7F) ? (char)ch : '?';
        i++;
    }
    buf[i] = 0;
    log_str(buf);
}

static void log_hex(const char *prefix, uint32_t v) {
    log_str("# ");
    static const char hex[] = "0123456789ABCDEF";
    char buf[12];
    buf[0] = '0';
    buf[1] = 'x';
    for (int i = 0; i < 8; i++) buf[2 + i] = hex[(v >> (28 - 4 * i)) & 0xFu];
    buf[10] = '\n';
    buf[11] = 0;
    log_str(prefix);
    log_str(buf);
}

static void format_guid_w(const WP8_GUID *g, WCHAR out[39]) {
    static const char hex[] = "0123456789ABCDEF";
    uint8_t bytes[16];
    bytes[0]  = (uint8_t)(g->Data1 >> 24);
    bytes[1]  = (uint8_t)(g->Data1 >> 16);
    bytes[2]  = (uint8_t)(g->Data1 >> 8);
    bytes[3]  = (uint8_t)(g->Data1);
    bytes[4]  = (uint8_t)(g->Data2 >> 8);
    bytes[5]  = (uint8_t)(g->Data2);
    bytes[6]  = (uint8_t)(g->Data3 >> 8);
    bytes[7]  = (uint8_t)(g->Data3);
    for (int i = 0; i < 8; i++) bytes[8 + i] = g->Data4[i];

    int pos = 0;
    out[pos++] = '{';
    for (int i = 0; i < 16; i++) {
        if (i == 4 || i == 6 || i == 8 || i == 10) out[pos++] = '-';
        out[pos++] = (WCHAR)hex[(bytes[i] >> 4) & 0xFu];
        out[pos++] = (WCHAR)hex[bytes[i] & 0xFu];
    }
    out[pos++] = '}';
    out[pos] = 0;
}

static uint32_t wstrlen(const WCHAR *s) {
    uint32_t n = 0;
    while (s[n]) n++;
    return n;
}

static void wstrcat_safe(WCHAR *dst, uint32_t cap, const WCHAR *src) {
    uint32_t d = wstrlen(dst);
    uint32_t i = 0;
    while (src[i] && d + 1 < cap) dst[d++] = src[i++];
    dst[d] = 0;
}

/* Keep this handle open (sharing reads only) through PacManSvc's asynchronous
 * operation. The digest covers the actual file PacManSvc will consume. */
static int check_digest(HANDLE file, const BYTE expected[32]) {
    HANDLE alg = 0, hash = 0;
    int ok = 0;
    BYTE digest[32];
    if (BCryptOpenAlgorithmProvider(&alg, u"SHA256", 0, 0) < 0) return 0;
    if (BCryptCreateHash(alg, &hash, 0, 0, 0, 0, 0) >= 0) {
        while (!g_stop) {
            DWORD got = 0;
            if (!ReadFile(file, io_buffer, sizeof(io_buffer), &got, 0)) break;
            if (!got) {
                ok = BCryptFinishHash(hash, digest, sizeof(digest), 0) >= 0 &&
                     bytes_equal(digest, expected, sizeof(digest));
                break;
            }
            if (BCryptHashData(hash, io_buffer, got, 0) < 0) break;
        }
        BCryptDestroyHash(hash);
    }
    BCryptCloseAlgorithmProvider(alg, 0);
    return ok;
}

/* Re-create the XAP via Windows so PacManSvc inherits read access through
 * Public Documents. Never overwrite or remove a pre-existing destination. */
static HANDLE verified_copy(const WCHAR *src, const WCHAR *dst, const XapEntry *entry) {
    HANDLE in = CreateFileW(src, GENERIC_READ, FILE_SHARE_READ, 0,
                            OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, 0);
    if (in == INVALID_HANDLE_VALUE) return INVALID_HANDLE_VALUE;
    HANDLE out = CreateFileW(dst, GENERIC_WRITE, 0, 0, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, 0);
    if (out == INVALID_HANDLE_VALUE) {
        CloseHandle(in);
        return INVALID_HANDLE_VALUE;
    }

    int copied = 0;
    while (!g_stop) {
        DWORD got = 0, put = 0;
        if (!ReadFile(in, io_buffer, sizeof(io_buffer), &got, 0)) break;
        if (!got) {
            copied = 1;
            break;
        }
        if (!WriteFile(out, io_buffer, got, &put, 0) || put != got) break;
    }
    CloseHandle(in);
    CloseHandle(out);
    if (copied) {
        HANDLE verified = CreateFileW(dst, GENERIC_READ, FILE_SHARE_READ, 0,
                                      OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, 0);
        if (verified != INVALID_HANDLE_VALUE) {
            if (check_digest(verified, entry->digest)) return verified;
            log_str("# Invalid XAP digest\n");
            CloseHandle(verified);
        }
    }
    DeleteFileW(dst);
    return INVALID_HANDLE_VALUE;
}

static int get_manifest_mtime(const WCHAR *guid_w, FILETIME *out_ft) {
    WCHAR path[260];
    path[0] = 0;
    wstrcat_safe(path, 260, u"C:\\Data\\Programs\\");
    wstrcat_safe(path, 260, guid_w);
    wstrcat_safe(path, 260, u"\\Install\\WMAppManifest.xml");

    DWORD attr = GetFileAttributesW(path);
    if (attr == INVALID_FILE_ATTRIBUTES) return 0;

    out_ft->dwLowDateTime = 0;
    out_ft->dwHighDateTime = 0;
    HANDLE h = CreateFileW(path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, 0,
                           OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, 0);
    if (h != INVALID_HANDLE_VALUE) {
        GetFileTime(h, 0, 0, out_ft);
        CloseHandle(h);
    }
    return 1;
}

static DWORD __stdcall ctrl_handler(DWORD ctrl, DWORD ev, void *evdata, void *ctx) {
    (void)ev;
    (void)evdata;
    (void)ctx;
    if (ctrl == 1 || ctrl == 5) {
        g_stop = 1;
        SERVICE_STATUS st = { 0x10, 3 /* SERVICE_STOP_PENDING */, 0, 0, 0, 0, 5000 };
        SetServiceStatus(g_svc_status, &st);
    }
    return 0;
}

/* Paths are derived solely from a validated batch ID and bounded index. */
static void batch_name(WCHAR name[64], const XapBatch *batch, uint32_t idx) {
    name[0] = 0;
    wstrcat_safe(name, 64, u"wp8xap_");
    uint32_t n = wstrlen(name);
    for (uint32_t i = 0; i < BATCH_ID_SIZE; i++) name[n++] = (WCHAR)batch->id[i];
    if (idx < MAX_XAPS) {
        name[n++] = '_';
        name[n++] = '0' + idx / 10;
        name[n++] = '0' + idx % 10;
        name[n] = 0;
        wstrcat_safe(name, 64, u".xap");
    } else {
        name[n] = 0;
        wstrcat_safe(name, 64, u".log");
    }
}

static void deploy_batch(const XapBatch *batch) {
    HRESULT hr = CoInitializeEx(0, 0);
    log_hex("CoInitializeEx hr=", (uint32_t)hr);
    if (hr < 0) return;

    IPMDeploymentManager *mgr = 0;
    for (int attempt = 0; attempt < 45 && !g_stop; attempt++) {
        hr = CoCreateInstance(&CLSID_PacManSvc, 0, CLSCTX_LOCAL_SERVER,
                              &IID_IPMDeploymentManager, (void **)&mgr);
        if (hr >= 0 && mgr) break;
        Sleep(2000);
    }
    log_hex("PacManSvc CoCreateInstance hr=", (uint32_t)hr);
    if (!mgr || hr < 0) {
        CoUninitialize();
        return;
    }

    for (uint32_t idx = 0; idx < batch->count && !g_stop && !log_failed; idx++) {
        const XapEntry *entry = &batch->entries[idx];
        WCHAR name[64], full_path[128] = u"C:\\Data\\";
        WCHAR active_xap[128] = u"C:\\Data\\Users\\Public\\Documents\\_";
        batch_name(name, batch, idx);
        wstrcat_safe(full_path, 128, name);
        wstrcat_safe(active_xap, 128, name);

        WP8_GUID guid = entry->product;
        WCHAR guid_w[39];
        format_guid_w(&guid, guid_w);
        log_str("XAP=");
        log_wstr_ascii(name);
        log_str("\nPRODUCT_ID=");
        log_wstr_ascii(guid_w);
        log_str("\n");
        if (log_failed) break;

        HANDLE verified = verified_copy(full_path, active_xap, entry);
        if (verified == INVALID_HANDLE_VALUE) {
            log_str("STATUS=COPY_OR_DIGEST_ERROR\n");
            continue;
        }

        FILETIME before_ft = { 0, 0 };
        int already_installed = get_manifest_mtime(guid_w, &before_ft);

        PM_DEPLOY_INFO info;
        memset(&info, 0, sizeof(info));
        info.ProductId = guid;
        info.XapPath = SysAllocString(active_xap);
        if (!info.XapPath) {
            CloseHandle(verified);
            DeleteFileW(active_xap);
            log_str("STATUS=ERROR\n");
            continue;
        }
        info.InstanceId = guid;
        info.IsNotFromStore = 0;

        if (!already_installed) {
            log_str("# ACTION=DEPLOY\n");
            hr = mgr->lpVtbl->BeginDeployPackage(mgr, &info);
            log_hex("BeginDeployPackage hr=", (uint32_t)hr);
            if (hr < 0) {
                log_str("# ACTION=UPDATE_FALLBACK\n");
                hr = mgr->lpVtbl->BeginUpdateDeployedPackage(mgr, &info);
                log_hex("BeginUpdateDeployedPackage hr=", (uint32_t)hr);
                already_installed = 1;
            }
        } else {
            log_str("# ACTION=UPDATE\n");
            hr = mgr->lpVtbl->BeginUpdateDeployedPackage(mgr, &info);
            log_hex("BeginUpdateDeployedPackage hr=", (uint32_t)hr);
        }

        SysFreeString(info.XapPath);

        int finished = 0;
        for (int wait = 0; hr >= 0 && wait < 45 && !g_stop; wait++) {
            Sleep(2000);
            FILETIME after_ft = { 0, 0 };
            if (get_manifest_mtime(guid_w, &after_ft)) {
                if (!already_installed ||
                    after_ft.dwLowDateTime != before_ft.dwLowDateTime ||
                    after_ft.dwHighDateTime != before_ft.dwHighDateTime) {
                    finished = 1;
                    break;
                }
            }
        }

        /* Allow PacManSvc to commit the Start/AppList database rows. */
        if (finished) Sleep(4000);
        CloseHandle(verified);
        if (!DeleteFileW(active_xap)) log_hex("cleanup error=", GetLastError());
        if (hr < 0) log_str("STATUS=ERROR\n");
        else if (!finished) log_str("STATUS=TIMEOUT\n");
        else {
            if (!DeleteFileW(full_path)) log_hex("staging cleanup error=", GetLastError());
            log_str("STATUS=OK\n");
        }
    }

    mgr->lpVtbl->Release(mgr);
    CoUninitialize();
}

/* Flushing the log alone leaves other NTFS metadata in the guest cache.
 * Make the last app's directory durable before the host stops QEMU. */
static void flush_data(void) {
    WCHAR volume[64];
    if (!GetVolumeNameForVolumeMountPointW(u"C:\\Data\\", volume, 64)) {
        log_hex("Data volume lookup error=", GetLastError());
        return;
    }
    uint32_t n = wstrlen(volume);
    if (!n || volume[n - 1] != '\\') return;
    volume[n - 1] = 0;
    HANDLE data = CreateFileW(volume, GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                              0, OPEN_EXISTING, 0, 0);
    if (data == INVALID_HANDLE_VALUE) {
        log_hex("Data volume open error=", GetLastError());
        return;
    }
    if (!FlushFileBuffers(data)) log_hex("Data volume flush error=", GetLastError());
    CloseHandle(data);
}

static void run_once(const XapBatch *batch) {
    if (!valid_batch(batch)) return;
    WCHAR name[64], path[128] = u"C:\\Data\\";
    batch_name(name, batch, MAX_XAPS);
    wstrcat_safe(path, 128, name);

    /* The exclusive, persistent log also consumes the request. Even an
     * interrupted batch must be restaged explicitly with a new ID. */
    for (int i = 0; i < 30 && !g_stop; i++) {
        g_log = CreateFileW(path, GENERIC_WRITE, FILE_SHARE_READ, 0, CREATE_NEW,
                            FILE_ATTRIBUTE_NORMAL | FILE_FLAG_WRITE_THROUGH, 0);
        if (g_log != INVALID_HANDLE_VALUE) break;
        DWORD err = GetLastError();
        if (err == 80 /* FILE_EXISTS */ || err == 183 /* ALREADY_EXISTS */) return;
        Sleep(1000);
    }
    if (g_log == INVALID_HANDLE_VALUE) return;
    if (reserve_log()) {
        log_str("BATCH=");
        log_write(batch->id, BATCH_ID_SIZE);
        log_str("\n");
        if (!log_failed && FlushFileBuffers(g_log)) {
            deploy_batch(batch);
            if (!g_stop) {
                flush_data();
                finish_log(batch);
            }
        }
    }
    CloseHandle(g_log);
    g_log = INVALID_HANDLE_VALUE;
}

static void __stdcall svc_main(DWORD argc, LPWSTR *argv) {
    (void)argc;
    (void)argv;
    static WCHAR svc_name[] = u"WP8XapDeployer";
    g_svc_status = RegisterServiceCtrlHandlerExW(svc_name, ctrl_handler, 0);
    SERVICE_STATUS st = { 0x10, 4 /* SERVICE_RUNNING */, 5, 0, 0, 0, 0 };
    if (g_svc_status) SetServiceStatus(g_svc_status, &st);

    run_once(&request.batch);

    st.dwCurrentState = 1; /* SERVICE_STOPPED */
    st.dwControlsAccepted = 0;
    if (g_svc_status) SetServiceStatus(g_svc_status, &st);
}

void entry(void) {
    static WCHAR svc_name[] = u"WP8XapDeployer";
    SERVICE_TABLE_ENTRYW table[2] = {
        { svc_name, svc_main },
        { 0, 0 }
    };
    StartServiceCtrlDispatcherW(table);
}
