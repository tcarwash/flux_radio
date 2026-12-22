/* KUL2 logical namespace; not physical addresses. SPDX-License-Identifier: MIT */
#ifndef FLUX_USER_OBJECT_IDS_H
#define FLUX_USER_OBJECT_IDS_H
/* IDs 0..31 retain the existing module/theme/page/deck layout.
 * ID 32 holds a leftover K6T v9 theme (345 B) on the bench K6 from the
 * 2026-12-11 extended-ID checkpoint (f958b65c).
 * IDs 33..191, 234..239, and 242..254 remain unassigned, not automatically free.
 * IDs 192..223 (0xC0..0xDF) are reserved for per-module level-34 storage
 * (192 + library slot 0..31, up to FLUX_STORE_MAX = 1024 B each).
 * IDs 224..233 (0xE0..0xE9) are reserved for PXK6 CardLink card slots (10 slots).
 * Unknown objects at any ID must be preserved. */
#define KU_OBJECT_MODULE_STORE_BASE 192u
#define KU_OBJECT_MODULE_STORE_COUNT 32u
#define KU_OBJECT_CARD_STORE_BASE 224u
#define KU_OBJECT_CARD_STORE_COUNT 10u
#define KU_OBJECT_INBOX 240u
#define KU_OBJECT_MEM_GROUPS 241u
#endif
