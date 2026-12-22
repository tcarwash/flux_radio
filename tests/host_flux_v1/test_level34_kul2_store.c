#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "c/common/flux_mod_v1.h"
#include "c/k6/user_object_ids.h"

/* Stubbed KUL2 directory state for host bounds and collision tests. */
typedef struct {
  uint8_t occupied[255];
  uint8_t data[KU_OBJECT_MODULE_STORE_COUNT][FLUX_STORE_MAX];
  uint16_t len[255];
} mock_kul2_t;

static int stub_ku_lookup(const mock_kul2_t *d, unsigned id, unsigned *out_len) {
  if (id >= 255u) return -6;
  if (!d->occupied[id]) return -1;
  if (out_len) *out_len = (id >= KU_OBJECT_MODULE_STORE_BASE && id < KU_OBJECT_MODULE_STORE_BASE + KU_OBJECT_MODULE_STORE_COUNT) ? d->len[id - KU_OBJECT_MODULE_STORE_BASE] : d->len[id];
  return 0;
}

static int stub_ku_put(mock_kul2_t *d, unsigned id, const uint8_t *src, unsigned n) {
  if (id >= 255u || !src || !n || n > FLUX_STORE_MAX) return -2;
  /* Refuse overwriting foreign/non-store objects (e.g., ID 32 theme or ID 240 inbox). */
  if (id < KU_OBJECT_MODULE_STORE_BASE ||
      id >= KU_OBJECT_MODULE_STORE_BASE + KU_OBJECT_MODULE_STORE_COUNT) {
    return -7;
  }
  unsigned slot = id - KU_OBJECT_MODULE_STORE_BASE;
  memset(d->data[slot], 0, FLUX_STORE_MAX);
  memcpy(d->data[slot], src, n);
  d->len[slot] = (uint16_t)n;
  d->len[id] = (uint16_t)n;
  d->occupied[id] = 1;
  return 0;
}

static int level34_store_read(mock_kul2_t *d, unsigned slot, uint32_t off,
                              uint8_t *buf, uint32_t n) {
  if (slot >= KU_OBJECT_MODULE_STORE_COUNT) return FLUX_E_RANGE;
  if (!buf && n) return FLUX_E_RANGE;
  if (off > FLUX_STORE_MAX || n > FLUX_STORE_MAX - off) return FLUX_E_RANGE;
  unsigned id = KU_OBJECT_MODULE_STORE_BASE + slot;
  unsigned cur_len = 0;
  int rc = stub_ku_lookup(d, id, &cur_len);
  if (rc == -1) return 0; /* absent record reads as zero length */
  if (rc < 0) return FLUX_E_REFUSED;
  if (off >= cur_len) return 0;
  unsigned avail = cur_len - (unsigned)off;
  unsigned take = n < avail ? n : avail;
  if (take) memcpy(buf, d->data[slot] + off, take);
  return (int)take;
}

static int level34_store_write(mock_kul2_t *d, unsigned slot, uint32_t off,
                               const uint8_t *buf, uint32_t n) {
  if (slot >= KU_OBJECT_MODULE_STORE_COUNT) return FLUX_E_RANGE;
  if (!buf && n) return FLUX_E_RANGE;
  if (off > FLUX_STORE_MAX || n > FLUX_STORE_MAX - off) return FLUX_E_RANGE;
  if (!n) return 0;
  unsigned id = KU_OBJECT_MODULE_STORE_BASE + slot;
  unsigned cur_len = 0;
  int rc = stub_ku_lookup(d, id, &cur_len);
  if (rc == 0 && d->occupied[id] != 1) return FLUX_E_REFUSED; /* collision guard */
  if (rc != 0 && rc != -1) return FLUX_E_REFUSED;
  uint8_t staging[FLUX_STORE_MAX];
  memset(staging, 0, sizeof staging);
  if (rc == 0 && cur_len <= FLUX_STORE_MAX) memcpy(staging, d->data[slot], cur_len);
  memcpy(staging + off, buf, n);
  unsigned new_len = (unsigned)off + n;
  if (cur_len > new_len) new_len = cur_len;
  rc = stub_ku_put(d, id, staging, new_len);
  return rc == 0 ? (int)n : FLUX_E_REFUSED;
}

int main(void) {
  mock_kul2_t d;
  memset(&d, 0, sizeof d);

  /* Occupied ID 32 (theme) and ID 240 (inbox) must not collide with 192..223. */
  d.occupied[32] = 1;
  d.len[32] = 345;
  d.occupied[240] = 1;
  d.len[240] = 128;

  uint8_t buf[64];
  assert(level34_store_read(&d, 0, 0, buf, sizeof buf) == 0);

  /* Valid write & partial read on slot 0 -> ID 192. */
  assert(level34_store_write(&d, 0, 0, (const uint8_t *)"hello", 5) == 5);
  assert(level34_store_write(&d, 0, 5, (const uint8_t *)"-k6", 3) == 3);
  memset(buf, 0, sizeof buf);
  assert(level34_store_read(&d, 0, 0, buf, 8) == 8);
  assert(memcmp(buf, "hello-k6", 8) == 0);

  /* Bounds checks (0..1024, no uint32 overflow). */
  assert(level34_store_read(&d, 0, FLUX_STORE_MAX, buf, 1) == FLUX_E_RANGE);
  assert(level34_store_read(&d, 0, 0xFFFFFFFFu, buf, 16) == FLUX_E_RANGE);
  assert(level34_store_write(&d, 0, FLUX_STORE_MAX - 2u, buf, 4) == FLUX_E_RANGE);
  assert(level34_store_write(&d, 0, 0xFFFFFFF0u, buf, 32) == FLUX_E_RANGE);
  assert(level34_store_write(&d, KU_OBJECT_MODULE_STORE_COUNT, 0, buf, 1) == FLUX_E_RANGE);

  /* Collision guard: non-empty corrupt/foreign marker at ID 193 is refused. */
  d.occupied[KU_OBJECT_MODULE_STORE_BASE + 1u] = 2; /* sentinel != 0/1 */
  assert(level34_store_write(&d, 1, 0, (const uint8_t *)"x", 1) == FLUX_E_REFUSED);

  /* Existing ID 32 and ID 240 remain untouched. */
  assert(d.occupied[32] == 1 && d.len[32] == 345);
  assert(d.occupied[240] == 1 && d.len[240] == 128);
  return 0;
}
