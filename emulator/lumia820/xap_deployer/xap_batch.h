/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef WP8_XAP_BATCH_H
#define WP8_XAP_BATCH_H

#include <stdint.h>

/* Wire format shared with xap_batch.py. All integers are little-endian. */
typedef struct {
    uint32_t Data1;
    uint16_t Data2;
    uint16_t Data3;
    uint8_t Data4[8];
} WP8_GUID;

#define MAX_XAPS 32
#define BATCH_ID_SIZE 32

typedef struct {
    WP8_GUID product;
    uint8_t digest[32];
} XapEntry;

typedef struct {
    char id[BATCH_ID_SIZE];
    uint32_t count;
    XapEntry entries[MAX_XAPS];
} XapBatch;

typedef struct {
    char magic[16];
    XapBatch batch;
} XapTemplate;

_Static_assert(sizeof(XapEntry) == 48, "XAP entry layout");
_Static_assert(sizeof(XapTemplate) == 16 + 36 + MAX_XAPS * 48, "XAP template layout");

static inline int bytes_equal(const void *a, const void *b, uint32_t n) {
    const uint8_t *p = a, *q = b;
    for (uint32_t i = 0; i < n; i++) {
        if (p[i] != q[i]) return 0;
    }
    return 1;
}

static inline int valid_batch(const XapBatch *batch) {
    if (batch->count < 1 || batch->count > MAX_XAPS) return 0;
    for (uint32_t i = 0; i < BATCH_ID_SIZE; i++) {
        char c = batch->id[i];
        if (!(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f')) return 0;
    }
    static const WP8_GUID empty_guid = {0};
    for (uint32_t i = 0; i < batch->count; i++) {
        const WP8_GUID *guid = &batch->entries[i].product;
        if (bytes_equal(guid, &empty_guid, sizeof(*guid))) return 0;
        for (uint32_t j = 0; j < i; j++) {
            if (bytes_equal(guid, &batch->entries[j].product, sizeof(*guid))) return 0;
        }
    }
    return 1;
}

#endif
