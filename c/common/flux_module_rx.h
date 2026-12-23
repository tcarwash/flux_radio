/* Compile-time target selection for Flux receive HAL. This is the
 * ONLY source-level backend selection used by portable receive modules.
 * No appended native-loader fields are read, and modules see only the
 * capability-checked flux_rx_hal_t contract.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_MODULE_RX_H
#define FLUX_MODULE_RX_H
#include "flux_rx_hal.h"
#include "flux_module_port.h"
#if defined(FLUX_MODULE_TARGET_K6)
#include "../k6/flux_k6_rx_backend.h"
#define flux_module_rx_bind flux_k6_rx_bind
#elif defined(FLUX_MODULE_TARGET_UV21)
#include "../../radios/uv21-reference/flux_uv21_rx_backend.h"
#define flux_module_rx_bind flux_uv21_rx_bind
#else
#error "Select a supported radio backend"
#endif
#endif
