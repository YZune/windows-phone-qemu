/* Local Lumia 800 virtual hardware link. The wire format is little-endian. */
#ifndef WP7_LUMIA800_PROTOCOL_H
#define WP7_LUMIA800_PROTOCOL_H

#include <stdint.h>

#define WP7_PROTOCOL_VERSION 4
#define WP7_BANK_SIZE (256u << 20)
#define WP7_IMEM_OFFSET (2u * WP7_BANK_SIZE)
#define WP7_IMEM_SIZE (256u << 10)
#define WP7_FRAME_OFFSET (WP7_IMEM_OFFSET + WP7_IMEM_SIZE)
#define WP7_FRAME_WIDTH 480u
#define WP7_FRAME_HEIGHT 800u
#define WP7_FRAME_BYTES (WP7_FRAME_WIDTH * WP7_FRAME_HEIGHT * 4u)
#define WP7_SHARED_BYTES (WP7_FRAME_OFFSET + WP7_FRAME_BYTES)

enum Wp7Command {
    WP7_HELLO,
    WP7_TICK,
    WP7_READ,
    WP7_WRITE,
    WP7_FRAME,
    WP7_TOUCH,
    WP7_BUTTON,
    WP7_STOP,
    WP7_RESET,
};

enum Wp7Button {
    WP7_BACK,
    WP7_START,
    WP7_SEARCH,
    WP7_POWER,
};

enum Wp7CpuFlags {
    WP7_CPU_WAITING = 1,
};

/* Optional v4 extension. A peer that does not opt in sees the original
 * zero reserved word and 32-bit status. Both message sizes stay fixed. */
enum Wp7Features {
    WP7_READ_WINDOW = 1,
};

enum Wp7Interrupt {
    WP7_IRQ = 1,
    WP7_FIQ = 2,
    WP7_CPU_WAKE = 4,
    WP7_CPU_WARM_RESUME = 8,
    WP7_CPU_RESET = 16,
};

enum Wp7Status {
    WP7_OK,
    WP7_UNMAPPED,
    WP7_BAD_REQUEST,
};

typedef struct Wp7Request {
    uint64_t time_ns;
    uint32_t command;
    uint32_t address;
    uint32_t size;
    uint32_t value;
    uint32_t cpu_flags;
    uint32_t features;
} Wp7Request;

typedef struct Wp7Reply {
    uint64_t next_ns;
    uint16_t status;
    uint16_t stable_ns; /* Exclusive validity interval from request.time_ns */
    uint32_t interrupts;
    uint32_t vector;
    uint32_t value;
} Wp7Reply;

#endif
