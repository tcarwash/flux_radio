/* UV-21 evidence-only receive input probe (RX and ADC telemetry).
 *
 * rxp ?     status and safety limits
 * rxp snap  32 bounded polls, nominal 2 ms apart plus ADC/I/O time;
 *           prints UNCALIBRATED observations and elapsed poll-clock time.
 *
 * PA0 is the board's stock VOX/analogue level input, NOT a demonstrated
 * receive-audio ADC. PA1 is battery. RF REG6F and REG0B are unqualified
 * diagnostic observations; no assertion of audio, signal or CW keying.
 *
 * Never retune, transmit, start the tone detector, reconfigure GPIO,
 * open the speaker, use I2S/DMA, write NOR, or modify signed U2M API.
 * The command runs only when native home/SURF owns the radio, not during
 * an upload. ADC input must already be analogue, or sampling is denied.
 * SPDX-License-Identifier: MIT
 */
#ifndef FLUX_RX_PROBE_UART_H
#define FLUX_RX_PROBE_UART_H
#include "../../../c/common/flux_acquisition_evidence.h"
/* Caller already includes base.h, hw.h, and the bounded console parser. */
static void flux_rxp_report(const char *name,const flux_evidence_t *v) {
    con_puts("rxp ");con_puts(name);
    con_kv_dec("lo",v->min);
    con_kv_dec("hi",v->max);
    con_kv_dec("changes",v->changes);
    con_nl();
}
static int flux_rxp_match(const uint8_t *line,uint32_t n,const char *s) {
    uint32_t i=0;
    while(s[i] && i<n && line[i]==(uint8_t)s[i])i++;
    return !s[i] && i==n;
}
static int flux_uv21_rx_probe_handle(const uint8_t *line,uint32_t n,int idle_owner) {
    if(!line || n<3 || line[0]!='r' || line[1]!='x' || line[2]!='p')
        return 0;
    if(flux_rxp_match(line,n,"rxp ?")) {
        con_puts("rxp status adc0=vox adc1=battery");
        con_nl();
        con_puts("rxp no_pcm=1 no_if=1 no_tone=1");
        con_nl();
        return 1;
    }
    if(!flux_rxp_match(line,n,"rxp snap")) {
        con_puts("rxp bad command");con_nl();
        return 1;
    }
    if(!idle_owner) {
        con_puts("rxp bad busy");con_nl();
        return 1;
    }
    /* PA0 and PA1 must ALREADY be inputs in analog mode; never drive.
     * Ensure we are observing the known receive-only BK4829 radio. */
    uint32_t modes=REG(GPIO(PORT_A)+G_CFGR);
    if((modes & 0x0fu)!=0x0fu) {
        con_puts("rxp bad gpio");con_nl();
        return 1;
    }
    if(bk_read_reg(0x00)!=0x4829u) {
        con_puts("rxp bad chip");con_nl();
        return 1;
    }
    flux_evidence_t vox,af,tone,rssi;
    flux_evidence_reset(&vox);flux_evidence_reset(&af);
    flux_evidence_reset(&tone);flux_evidence_reset(&rssi);
    /* Preserve the shared battery ADC's channel/sample-time settings.
     * All RX-side observations are reads; ADC0 performs conversions only.
     * A USB/UART RX interrupt may arrive but no other foreground ADC
     * work runs during this bounded 32x2ms probe. */
    const uint32_t old_spt2=ADC_SPT2,old_osq3=ADC_OSQ3;
    const uint32_t tick_start=uptime_ticks(); /* 100-us host poll timer */
    for(unsigned i=0;i<32u;i++) {
        (void)flux_evidence_add(&vox,(uint16_t)adc_read(0));
        (void)flux_evidence_add(&af,bk_read_reg(0x6f));
        (void)flux_evidence_add(&tone,bk_read_reg(0x0b));
        (void)flux_evidence_add(&rssi,bk_read_reg(0x67));
        delay_us(2000u);
    }
    ADC_SPT2=old_spt2;
    ADC_OSQ3=old_osq3;
    const uint32_t elapsed100=uptime_ticks()-tick_start;
    con_puts("rxp n=32 us_nominal=2000 clock=poll");
    con_nl();
    con_puts("rxp timing");
    con_kv_dec("elapsed100us",elapsed100);
    con_nl();
    flux_rxp_report("adc0_vox",&vox);
    flux_rxp_report("reg6f_raw",&af);
    flux_rxp_report("reg0b_raw",&tone);
    flux_rxp_report("rssi_raw",&rssi);
    con_puts("rxp status samples=NOT_AUDIO");
    con_nl();
    return 1;
}
#endif
