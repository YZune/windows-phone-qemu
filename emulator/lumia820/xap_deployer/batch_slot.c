/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "xap_batch.h"

/* Keep this in a separate translation unit. With a visible zero initializer
 * the optimizer could remove the entire deployment path as unreachable. */
const XapTemplate request = { .magic = "WP8XAP-BATCH-V1" };
