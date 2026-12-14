/* KUL2 logical namespace; not physical addresses. SPDX-License-Identifier: MIT */
#ifndef FLUX_USER_OBJECT_IDS_H
#define FLUX_USER_OBJECT_IDS_H
/* IDs 0..31 retain the existing module/theme/page/deck layout.
 * IDs 32..239 and 242..254 remain unassigned, not automatically free.
 * Unknown objects at any ID must be preserved. */
#define KU_OBJECT_INBOX 240u
#define KU_OBJECT_MEM_GROUPS 241u
#endif
