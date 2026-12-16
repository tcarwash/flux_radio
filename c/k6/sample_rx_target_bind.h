/* Shared K6 FD6818/FD6818B receive backend selection.
 * Admission arguments supplied by trusted host after reading device identity,
 * NOT from user-installed module metadata. No UV-21 MCU GPIO path authorized.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_SAMPLE_RX_TARGET_BIND_H
#define FLUX_SAMPLE_RX_TARGET_BIND_H
#include "sample_rx_backend.h"
#include "../common/sample_targets.h"
int grb_init_target(grb_backend *b,const grb_platform *platform,
                    const rxm_io *io,void *ctx,
                    uint8_t trusted_board,uint16_t observed_chip,
                    int backend_qualified,
                    uint32_t dma_addr,const volatile uint32_t *raw,
                    uint32_t handler,uint32_t density_rate);
#endif
