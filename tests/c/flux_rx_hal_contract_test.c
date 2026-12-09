/* Host-native fake receiver proof: module acquisition kernels are
 * source-independent of BK48xx register addresses and target module ABIs.
 * SPDX-License-Identifier: MIT */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include "c/common/flux_rx_hal.h"
#include "c/common/flux_rxmap_core.h"
#include "c/common/flux_rf_limits_core.h"
#include "c/k6/flux_k6_rx_backend.h"
#include "radios/uv21-reference/flux_uv21_rx_backend.h"

typedef struct {
    uint32_t frequency;
    uint32_t micros;
    unsigned tunes;
    uint16_t noise;
    uint16_t chip;
    uint16_t status;
    int wide;
} fake_t;

static void tune(const void *ctx,uint32_t hz,int wide) {
    fake_t *f=(fake_t *)ctx;f->frequency=hz;f->wide=wide;f->tunes++;
}
static void delay(const void *ctx,uint32_t us) { ((fake_t *)ctx)->micros+=us; }
static int signal(const void *ctx) {
    const fake_t *f=(fake_t *)ctx;
    return f->frequency==440010000u ? -70 : -130;
}
static uint16_t noise(const void *ctx) {return ((fake_t*)ctx)->noise;}
static uint16_t status(const void *ctx) {return ((fake_t*)ctx)->status;}
static int wide(const void *ctx) {return ((fake_t*)ctx)->wide;}
static uint16_t id(const void *ctx) {return ((fake_t*)ctx)->chip;}
static int diag_known(const void *ctx) {
    uint16_t chip=((const fake_t *)ctx)->chip;
    return chip==0x4829u || chip==0x4819u;
}
static int supported(const void *ctx,uint32_t hz) {
    (void)ctx;
    return hz>=440000000u && hz<=440020000u;
}
static int cancelled(void *ctx) {(void)ctx;return 1;}

static fake_t *native;
static uint16_t rf_read(uint8_t reg) {
    switch(reg) {
    case 0: return native->chip;
    case 0x67: return (uint16_t)(2*(174+signal(native)));
    case 0x63: return native->noise;
    case 0x0c: return native->status;
    case 0x43: return native->wide?0x3028u:0;
    default: return 0;
    }
}
static void rf_tune(uint32_t hz,int w) {tune(native,hz,w);}
static void rf_wait(uint32_t us) {delay(native,us);}

int main(void) {
    fake_t f={.frequency=440000000u,.noise=0x2au,
              .chip=0x4829u,.status=0x0200u,.wide=1};
    flux_rx_hal_t rx={
        .ctx=&f,.device_id=id,.signal_dbm=signal,
        .noise_diagnostic=noise,.status_diagnostic=status,
        .wide_enabled=wide,.tune=tune,
        .delay_us=delay,
        .supports_hz=supported,.diagnostics_valid=diag_known
    };
    assert(flux_rx_has(&rx,FLUX_RX_SCAN|FLUX_RX_NOISE_DIAG|FLUX_RX_STATUS_DIAG));
    flux_rxmap_bin_t result;
    assert(flux_rxmap_measure_bin(&rx,440000000,5000,4,1,3000,12000,
                                  0,0,&result)==0);
    assert(result.strongest_step==2);
    assert(result.peak_dbm==-70 && result.floor_dbm==-130);
    assert(result.noise_reg==0x2a && f.tunes==6);
    unsigned previous=f.tunes;
    assert(flux_rxmap_measure_bin(&rx,440000000,5000,6,1,3000,12000,
                                  0,0,&result)==-11);
    assert(f.tunes==previous); /* all frequencies preflighted */
    assert(flux_rxmap_measure_bin(&rx,UINT32_MAX-200u,500u,4,1,3000,12000,
                                  0,0,&result)==-11);
    assert(f.tunes==previous); /* no overflow tune */
    assert(flux_rxmap_measure_bin(&rx,440000000,5000,4,1,3000,12000,
                                  cancelled,0,&result)==-2);
    assert(f.tunes==previous);
    uint16_t st;
    assert(flux_rf_limits_read_at(&rx,440010000,&st)==-70);
    assert(st==0x200u && f.tunes==previous+1);
    assert(f.micros>80000u);
    rx.signal_dbm=0;
    assert(!flux_rx_has(&rx,FLUX_RX_SCAN));
    rx.signal_dbm=signal;
    rx.supports_hz=0;
    assert(!flux_rx_has(&rx,FLUX_RX_SCAN));

    /* The adapter rejects a mismatched K6M vs U2M ABI without even
     * accessing chip registers, and checks actual target tune windows. */
    native=&f;
    radio_api_t api={0};
    api.abi=1;api.level=2;
    api.fd_read=rf_read;api.tune=rf_tune;api.delay_us=rf_wait;
    flux_rx_hal_t hw;
    assert(flux_k6_rx_bind(&api,&hw,FLUX_RX_SCAN|FLUX_RX_ID));
    assert(hw.device_id(hw.ctx)==0x4829u);
    assert(hw.supports_hz(hw.ctx,18000000u)); /* K6 lab exploration */
    assert(!flux_uv21_rx_bind(&api,&hw,FLUX_RX_SCAN));
    api.abi=2;api.level=2;
    assert(flux_uv21_rx_bind(&api,&hw,FLUX_RX_SCAN));
    assert(hw.supports_hz(hw.ctx,439500000u));
    assert(!hw.supports_hz(hw.ctx,915000000u));
    assert(!hw.supports_hz(hw.ctx,179000000u));
    assert(!flux_k6_rx_bind(&api,&hw,FLUX_RX_SCAN));
    f.chip=0x5555;
    assert(flux_uv21_rx_bind(&api,&hw,FLUX_RX_SCAN));
    assert(!hw.diagnostics_valid(hw.ctx));
    assert(flux_uv21_rx_bind(&api,&hw,FLUX_RX_ID));
    assert(hw.device_id(hw.ctx)==0x5555);
    puts("receive HAL: native fake + K6 + UV-21 adapters passed");
    return 0;
}
