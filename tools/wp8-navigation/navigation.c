/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Navigation adapter for the QEMU keyboard on USB port 1 in WP8 build 9513.
 * Declarations cover the small ARM Win32 ABI subset available in this image. */
typedef unsigned long DWORD;
typedef unsigned short WCHAR;
typedef void *HANDLE;
typedef int BOOL;
#define IMPORT __declspec(dllimport)
#define INVALID_HANDLE ((HANDLE)-1)
#define GENERIC_READ 0x80000000u
#define GENERIC_WRITE 0x40000000u
#define SHARE_READ_WRITE 3
#define OPEN_EXISTING 3
#define OPEN_ALWAYS 4
#define HID_BACK 0x29
#define HID_START 0x3b
#define HID_SEARCH 0x3c

struct startup_info {
    DWORD size;
    WCHAR *reserved, *desktop, *title;
    DWORD x, y, width, height, columns, rows, fill, flags;
    unsigned short show, reserved_bytes;
    void *reserved_data;
    HANDLE input, output, error;
};
struct security_attributes { DWORD size; void *descriptor; BOOL inherit; };
struct process_info { HANDLE process, thread; DWORD pid, tid; };
struct service_status { DWORD type, state, accepted, error, specific, checkpoint, hint; };
struct service_entry { const WCHAR *name; void (*main)(DWORD, WCHAR **); };

IMPORT HANDLE CreateFileW(const WCHAR *, DWORD, DWORD, void *, DWORD, DWORD, HANDLE);
IMPORT BOOL CloseHandle(HANDLE);
IMPORT BOOL ReadFile(HANDLE, void *, DWORD, DWORD *, void *);
IMPORT BOOL WriteFile(HANDLE, const void *, DWORD, DWORD *, void *);
IMPORT DWORD SetFilePointer(HANDLE, long, long *, DWORD);
IMPORT BOOL SetEndOfFile(HANDLE);
IMPORT void Sleep(DWORD);
IMPORT DWORD GetLastError(void);
IMPORT DWORD GetTickCount(void);
IMPORT DWORD GetSystemDirectoryW(WCHAR *, DWORD);
IMPORT BOOL CreateProcessW(const WCHAR *, WCHAR *, void *, void *, BOOL, DWORD, void *,
                           const WCHAR *, struct startup_info *, struct process_info *);
IMPORT DWORD WaitForSingleObject(HANDLE, DWORD);
IMPORT BOOL GetExitCodeProcess(HANDLE, DWORD *);
IMPORT void ExitProcess(DWORD);
IMPORT BOOL StartServiceCtrlDispatcherW(const struct service_entry *);
IMPORT HANDLE RegisterServiceCtrlHandlerW(const WCHAR *, void (*)(DWORD));
IMPORT BOOL SetServiceStatus(HANDLE, struct service_status *);

static const WCHAR service_name[] = L"WP8Navigation";
/* This device instance belongs to the fixed 9513 USB topology in the launcher. */
static const WCHAR keyboard_path[] =
    L"\\\\?\\hid#vid_0627&pid_0001#5&1df06ff5&0&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}";
static HANDLE log_file = INVALID_HANDLE;

static void log_action(const char *text, DWORD value)
{
    if (log_file == INVALID_HANDLE)
        return;
    if (SetFilePointer(log_file, 0, 0, 2) > 16384) {
        SetFilePointer(log_file, 0, 0, 0);
        SetEndOfFile(log_file);
    }
    char line[96];
    unsigned n = 0;
    DWORD written;
    while (*text && n < sizeof(line) - 12)
        line[n++] = *text++;
    line[n++] = ' ';
    for (int i = 7; i >= 0; i--)
        line[n++] = "0123456789abcdef"[(value >> (i * 4)) & 15];
    line[n++] = '\r';
    line[n++] = '\n';
    WriteFile(log_file, line, n, &written, 0);
}

static void append(WCHAR *dst, const WCHAR *suffix)
{
    while (*dst) dst++;
    while ((*dst++ = *suffix++)) {}
}

static void navigate(unsigned usage)
{
    /* StartHost is the URI MobileUI.exe itself uses to open the tile page. */
    WCHAR command[128] = L"TestNavigationApi.exe ";
    WCHAR exe[300];
    DWORD len = GetSystemDirectoryW(exe, 260);
    if (!len || len >= 260)
        return;
    append(exe, L"\\TestNavigationApi.exe");
    switch (usage) {
    case HID_BACK:
        append(command, L"SystemKeyPressed Back");
        break;
    case HID_START:
        append(command, L"LaunchNewSession \"exe://starthost.exe /uix\"");
        break;
    case HID_SEARCH:
        append(command, L"SystemKeyPressed Search");
        break;
    default:
        return;
    }
    struct startup_info startup = {0};
    struct process_info child = {0};
    startup.size = sizeof(startup);
    if (log_file != INVALID_HANDLE) {
        startup.flags = 0x100; /* STARTF_USESTDHANDLES */
        startup.output = startup.error = log_file;
    }
    log_action("navigation HID usage", usage);
    if (!CreateProcessW(exe, command, 0, 0, log_file != INVALID_HANDLE, 0x08000000,
                        0, 0, &startup, &child)) {
        log_action("shell request failed", GetLastError());
        return;
    }
    CloseHandle(child.thread);
    DWORD exit_code;
    if (WaitForSingleObject(child.process, 5000) == 0 &&
        GetExitCodeProcess(child.process, &exit_code))
        log_action("shell request exit", exit_code);
    CloseHandle(child.process);
}

/* Build 9513 exposes a local keyboard input-test provider. Sending Escape
 * here lets the foreground page handle Back before the shell pops a task. */
struct keyboard_message {
    DWORD type;
    unsigned short size, reserved;
    DWORD stamp, tag;
    unsigned short flags, scan, vkey, mode;
    DWORD reserved2;
    unsigned char padding[188];
};
_Static_assert(sizeof(struct keyboard_message) == 216, "9513 keyboard report size");
static HANDLE keyboard_pipe = INVALID_HANDLE;

static BOOL write_keyboard(unsigned flags, unsigned vk, unsigned mode)
{
    struct keyboard_message message = {0};
    DWORD written;
    message.type = 4;
    message.size = 24;
    message.stamp = GetTickCount();
    message.tag = mode ? 0x4d534654 : 0;
    message.flags = (unsigned short)flags;
    message.vkey = (unsigned short)vk;
    message.mode = (unsigned short)mode;
    return WriteFile(keyboard_pipe, &message, sizeof(message), &written, 0) &&
           written == sizeof(message);
}

static BOOL send_back(BOOL down)
{
    if (keyboard_pipe == INVALID_HANDLE) {
        if (!down) return 0;
        keyboard_pipe = CreateFileW(L"\\\\.\\pipe\\InputTestPipe", GENERIC_WRITE, 0,
                                    0, OPEN_EXISTING, 0, 0);
        if (keyboard_pipe == INVALID_HANDLE) return 0;
        if (!write_keyboard(0, 0, 0x2d3c)) goto failed;
        Sleep(120);
    }
    if (write_keyboard(down ? 1 : 4, 0x1b, 0)) return 1;
failed:
    CloseHandle(keyboard_pipe);
    keyboard_pipe = INVALID_HANDLE;
    return 0;
}

static void control(DWORD code) { (void)code; }

static void run(DWORD argc, WCHAR **argv)
{
    (void)argc;
    (void)argv;
    HANDLE service = RegisterServiceCtrlHandlerW(service_name, control);
    if (!service) return;
    struct service_status running = {0x10, 4, 0, 0, 0, 0, 0};
    SetServiceStatus(service, &running);
    struct security_attributes inherit = {sizeof(inherit), 0, 1};
    log_file = CreateFileW(L"C:\\WP8Navigation.log", GENERIC_WRITE, SHARE_READ_WRITE,
                           &inherit, OPEN_ALWAYS, 0x80000080, 0);
    for (;;) {
        HANDLE keyboard = CreateFileW(keyboard_path, GENERIC_READ, SHARE_READ_WRITE,
                                      0, OPEN_EXISTING, 0x80, 0);
        if (keyboard != INVALID_HANDLE) {
            unsigned held = 0;
            unsigned char report[9];
            DWORD count;
            while (ReadFile(keyboard, report, sizeof(report), &count, 0)) {
                if (count != sizeof(report) || report[0] != 0)
                    continue;
                unsigned key = 0;
                for (unsigned i = 3; i < count; i++) {
                    if (report[i] == HID_BACK || report[i] == HID_START || report[i] == HID_SEARCH) {
                        key = report[i];
                        break;
                    }
                }
                if (held == HID_BACK && key != held)
                    send_back(0);
                if (key && key != held) {
                    if (key == HID_BACK && send_back(1))
                        log_action("foreground Back", key);
                    else
                        navigate(key);
                }
                held = key;
            }
            CloseHandle(keyboard);
        }
        Sleep(1000);
    }
}

void entry(void)
{
    const struct service_entry table[] = {{service_name, run}, {0, 0}};
    ExitProcess(StartServiceCtrlDispatcherW(table) ? 0 : GetLastError());
}

/* The freestanding ARM target lowers fixed-size struct operations to these. */
void *memcpy(void *dst, const void *src, unsigned int count)
{
    unsigned char *out = dst;
    const unsigned char *in = src;
    for (unsigned i = 0; i < count; i++) out[i] = in[i];
    return dst;
}

void *memset(void *dst, int value, unsigned int count)
{
    unsigned char *out = dst;
    for (unsigned i = 0; i < count; i++) out[i] = (unsigned char)value;
    return dst;
}
