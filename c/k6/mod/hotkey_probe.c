/* Offline simulator-only module: ordinary shortcut/menu dispatch, never RF. */
#define K6_MODULE_LEVEL 6
#include "../k6_mod.h"
K6_MODULE_NAME("SURF");
K6_ACTION(K6_ACTION_SURF_OPEN);
int k6_main(const k6_api_t *api) {
  (void)api;
  return 73;
}
