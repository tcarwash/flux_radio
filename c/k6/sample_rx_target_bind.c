/* SPDX-License-Identifier: MIT */
#include "sample_rx_target_bind.h"
int grb_init_target(grb_backend *b,const grb_platform *platform,
                    const rxm_io *io,void *ctx,
                    uint8_t trusted_board,uint16_t observed_chip,
                    int backend_qualified,
                    uint32_t dma_addr,const volatile uint32_t *raw,
                    uint32_t handler,uint32_t density_rate) {
 fst_descriptor d;
 fst_request req={0};
 req.board=trusted_board;req.observed_chip=observed_chip;
 req.source=FST_GP0_IF;
 req.backend_installed=1;
 req.runtime_qualified=(uint8_t)(backend_qualified==1);
 if(fst_admit(&req,&d)!=FST_OK)return FSS_UNAVAILABLE;
 if(density_rate<d.rate_min_hz||density_rate>d.rate_max_hz)
   return FSS_INVALID;
 return grb_init(b,platform,io,ctx,dma_addr,raw,handler,density_rate);
}
