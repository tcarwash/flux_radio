/* One Flux module source and core radio-service contract across targets.
 * This is SOURCE portability, not a cross-target executable ABI.
 *
 * Builders MUST select exactly one backend. Distinct K6M/ABI1 and
 * U2M/ABI2 module headers and signed images remain mutually incompatible.
 * The prefix is a compatible LEGACY TRANSPORT, not the full hardware
 * abstraction. New portable modules use flux_module_rx.h and
 * flux_rx_hal.h for semantic receiver services, plus the shared module
 * view adapter. Only generic reporting/clock/current-channel fields
 * are read directly. Target-only services require explicit adapters
 * and capability declarations, never ABI guessing.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_MODULE_PORT_H
#define FLUX_MODULE_PORT_H
#include <stdint.h>
#include <stddef.h>
#include "radio_api.h"

#if defined(FLUX_MODULE_TARGET_K6) && defined(FLUX_MODULE_TARGET_UV21)
#error "Exactly one Flux module backend may be selected"
#elif defined(FLUX_MODULE_TARGET_K6)
#if !defined(__ARM_ARCH_6M__)
#error "K6M module requires ARMv6-M Thumb target"
#endif
#include "../k6/k6_mod.h"
#define FLUX_MODULE_NATIVE_API k6_api_t
#define FLUX_PORTABLE_MODULE(fn) \
  int k6_main(const k6_api_t *api) { \
    return (fn)((const radio_api_t *)api); \
  }
#elif defined(FLUX_MODULE_TARGET_UV21)
#if !defined(__ARM_ARCH_7EM__)
#error "U2M module requires ARMv7E-M Thumb target"
#endif
/* UV-21 adapter's include directory supplies its own versioned ABI. */
#include "uv21_mod.h"
#define FLUX_MODULE_NATIVE_API um_api_t
#define FLUX_PORTABLE_MODULE(fn) \
  int um_main(const um_api_t *api, uint8_t *ram, uint32_t ram_len) { \
    (void)ram; (void)ram_len; \
    return (fn)((const radio_api_t *)api); \
  }
#else
#error "Specify FLUX_MODULE_TARGET_K6 or FLUX_MODULE_TARGET_UV21"
#endif

/* Protect the prefix against a subtle reorder/padding ABI break. */
_Static_assert(offsetof(FLUX_MODULE_NATIVE_API, say) == offsetof(radio_api_t, say),
               "portable say offset");
_Static_assert(offsetof(FLUX_MODULE_NATIVE_API, fd_read) == offsetof(radio_api_t, fd_read),
               "portable RX register offset");
_Static_assert(offsetof(FLUX_MODULE_NATIVE_API, tune) == offsetof(radio_api_t, tune),
               "portable tuning offset");
_Static_assert(offsetof(FLUX_MODULE_NATIVE_API, ms) == offsetof(radio_api_t, ms),
               "portable clock offset");
#endif
