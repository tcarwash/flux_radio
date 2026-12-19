/* Host test for keypad tables (c/common/flux_keys.c). SPDX-License-Identifier: MIT */
#include <stdio.h>
#include "flux_keys.h"
#include "flux_mod_v1.h"

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

int main(void) {
  /* K6 */
  CHECK(flux_key_k6(0, 1) == FLUX_KEY_SIDE1);
  CHECK(flux_key_k6(0, 3) == FLUX_KEY_SIDE2);
  CHECK(flux_key_k6(0, 0) == -1);
  CHECK(flux_key_k6(5, 3) == FLUX_KEY_BAND);
  CHECK(flux_key_k6(5, 0) == FLUX_KEY_VM);
  CHECK(flux_key_k6(5, 1) == FLUX_KEY_AB);
  CHECK(flux_key_k6(5, 2) == -1);
  CHECK(flux_key_k6(4, 0) == FLUX_KEY_MENU);
  CHECK(flux_key_k6(4, 2) == FLUX_KEY_EXIT);
  CHECK(flux_key_k6(4, 1) == FLUX_KEY_UP);
  CHECK(flux_key_k6(4, 3) == FLUX_KEY_DOWN);
  CHECK(flux_key_k6(3, 2) == FLUX_KEY_STAR);
  CHECK(flux_key_k6(1, 0) == FLUX_KEY_7);
  CHECK(flux_key_k6(2, 2) == FLUX_KEY_0);
  CHECK(flux_key_k6(6, 0) == -1); /* out of range */

  /* K6 has 21 named keys (k6_live KEY_NAMES): count non-empty positions */
  {
    int n = 0;
    for (uint8_t ph = 0; ph <= 5; ph++)
      for (uint8_t c = 0; c <= 3; c++)
        if (flux_key_k6(ph, c) >= 0) n++;
    CHECK(n == 21);
  }

  /* UV-21 matrix */
  CHECK(flux_key_uv21_matrix(0, 0) == FLUX_KEY_VM);
  CHECK(flux_key_uv21_matrix(0, 1) == FLUX_KEY_SELECT);
  CHECK(flux_key_uv21_matrix(0, 2) == -1);
  CHECK(flux_key_uv21_matrix(0, 3) == FLUX_KEY_AB);
  CHECK(flux_key_uv21_matrix(1, 2) == FLUX_KEY_UP);
  CHECK(flux_key_uv21_matrix(1, 3) == FLUX_KEY_7);
  CHECK(flux_key_uv21_matrix(4, 2) == FLUX_KEY_MENU);
  CHECK(flux_key_uv21_matrix(5, 0) == -1); /* out of range */

  /* UV-21 has no BAND key anywhere in its matrix */
  for (uint8_t c = 0; c <= 4; c++)
    for (uint8_t r = 0; r <= 3; r++)
      CHECK(flux_key_uv21_matrix(c, r) != FLUX_KEY_BAND);

  /* UV-21 side keys */
  CHECK(flux_key_uv21_side(1) == FLUX_KEY_SIDE1);
  CHECK(flux_key_uv21_side(2) == FLUX_KEY_SIDE2);
  CHECK(flux_key_uv21_side(3) == FLUX_KEY_SIDE3);
  CHECK(flux_key_uv21_side(0) == -1);

  if (fails == 0) printf("flux keys: all checks passed\n");
  return fails ? 1 : 0;
}
