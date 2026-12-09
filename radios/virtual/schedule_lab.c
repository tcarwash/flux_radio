/* Host-only timing experiment; costs are assumptions, not benchmarks. */
#include "../../c/common/flux_scheduler.h"
#include "../../c/common/flux_refresh.h"
#include "rf_rx.h"
#include "../../c/common/flux_scan_async.h"

typedef struct {
    uint32_t elapsed_us, audio_jobs, audio_misses, audio_response_us,
             input_jobs, input_misses, input_response_us, rf_bins,
             lcd_tiles, pending_tiles, idle_us, overruns, rf_sweeps;
} flux_lab_result_t;
typedef struct {
    flux_refresh_t lcd;
    uint32_t now, audio_cost, input_cost, rf_cost, dwell,
             spi, cpu, tile_cost, rf_bins, lcd_tiles;
    uint8_t split;
    flux_arbiter_t arb;
    flux_async_scan_t scan;
    flux_virtual_state_t receiver;
    flux_rf_t rf;
} lab_t;
static uint32_t clock_us(void *p) {return ((lab_t*)p)->now;}
static uint32_t ceildiv(uint32_t n,uint32_t d) {return n/d+(n%d!=0);}
static int audio(void *p) {lab_t *m=p;m->now+=m->audio_cost;return 0;}
static int input(void *p) {lab_t *m=p;m->now+=m->input_cost;return 0;}
static int rf_ready(void *p) {
    lab_t *m=p;
    return !m->split || m->scan.phase!=FLUX_SCAN_SETTLE ||
           (int32_t)(m->now-m->scan.ready_at)>=0;
}
static int restore_rx(void *p) {
    lab_t *m=p;
    m->receiver.hz=146520000;
    m->receiver.bandwidth=FLUX_RF_NARROW;
    m->receiver.tuned_us=m->receiver.now_us;
    return 0;
}
static int rf(void *p) {
    lab_t *m=p;
    m->now+=m->rf_cost;
    if(!m->split) {m->now+=m->dwell+m->rf_cost;++m->rf_bins;return 0;}
    m->receiver.now_us=m->now;
    int dbm;uint16_t index;
    int rc=flux_async_poll(&m->scan,&m->arb,&m->rf,clock_us,restore_rx,m,&dbm,&index);
    if(rc==FLUX_ASYNC_SAMPLE) ++m->rf_bins;
    return rc==FLUX_ASYNC_TUNED || rc==FLUX_ASYNC_SAMPLE ? 0 : -1;
}
static int lcd_ready(void *p) {return ((lab_t*)p)->lcd.pending!=0;}
static int transfer(void *p,flux_rect_t r) {
    lab_t *m=p;
    uint32_t bytes=flux_tile_bytes(&m->lcd.caps,r.h);
    m->now+=100+ceildiv(bytes*8,m->spi)+ceildiv(bytes*8,m->cpu);
    ++m->lcd_tiles;
    return 0;
}
static int lcd(void *p) {
    lab_t *m=p;
    flux_lease_t bus={0};
    if(!flux_lease_acquire(&m->arb,FLUX_RES_DISPLAY|FLUX_RES_BUS,&bus)) return -1;
    flux_refresh_result_t r=flux_refresh_step(&m->lcd,m->tile_cost,m->tile_cost,1,clock_us,transfer,m);
    if(!flux_lease_release(&m->arb,&bus)) return -1;
    return r.error;
}
/* Model one second, stopping at the first dispatch boundary >= duration.
 * Audio and input are synthetic periodic workloads. RF models tuning and
 * settling only; LCD uses the real dirty-band dispatcher, not a real bus.
 * RF/LCD share a cooperative bus lease; no physical bus or TX. */
int flux_schedule_lab(const flux_display_caps_t *caps,uint32_t cpu,uint32_t spi,
    uint32_t dwell,uint16_t rows,unsigned audio_on,unsigned split,flux_lab_result_t *out) {
    if(!out || !caps || cpu<8 || cpu>240 || spi<1 || spi>40 || dwell<100 ||
       dwell>20000 || !rows || rows>64 || audio_on>1 || split>1 ||
       caps->width>1024 || caps->height>1024) return 0;
    lab_t m={0};
    if(!flux_refresh_init(&m.lcd,caps,rows)) return 0;
    m.cpu=cpu;m.spi=spi;m.dwell=dwell;m.split=split;
    m.audio_cost=ceildiv(12000,cpu);m.input_cost=ceildiv(1200,cpu);
    m.rf_cost=ceildiv(2400,cpu);
    uint32_t bytes=flux_tile_bytes(caps,rows);
    m.tile_cost=100+ceildiv(bytes*8,spi)+ceildiv(bytes*8,cpu);
    /* The single modeled sweep is longer than the one-second experiment.
     * The signal source is virtual and its values do not affect job costs. */
    static const flux_virtual_signal_t signal={100020000,-55,0,0,0};
    m.receiver=(flux_virtual_state_t){.hz=146520000,.narrow_half_hz=2500,
        .wide_half_hz=5000,.settle_us=dwell,.floor_dbm=-125};
    m.rf=(flux_rf_t){&m.receiver,&signal,1};
    if(split && flux_async_begin(&m.scan,&m.arb,100000000,5000,65535,dwell,
                                 FLUX_RF_WIDE,1)!=FLUX_ASYNC_STARTED) return 0;
    flux_task_t tasks[]={
        {.ctx=&m,.run=input,.period_us=10000,.worst_us=m.input_cost},
        {.ctx=&m,.run=rf,.ready=rf_ready,.worst_us=split?m.rf_cost:2*m.rf_cost+dwell},
        {.ctx=&m,.run=lcd,.ready=lcd_ready,.worst_us=m.tile_cost},
        {.ctx=&m,.run=audio,.period_us=2000,.worst_us=m.audio_cost}
    };
    flux_scheduler_t s;
    if(!flux_scheduler_init(&s,tasks,audio_on?4:3,0)) return 0;
    uint32_t next_redraw=0,idle=0;
    while(m.now<1000000u) {
        if(m.now>=next_redraw) {
            flux_refresh_all(&m.lcd);
            next_redraw=(m.now/100000+1)*100000;
        }
        flux_dispatch_t r=flux_scheduler_step(&s,clock_us,&m);
        if(!r.ran) {
            uint32_t wait=r.idle_us?r.idle_us:1;
            if(next_redraw-m.now<wait) wait=next_redraw-m.now;
            if(m.split && m.scan.phase==FLUX_SCAN_SETTLE && m.scan.ready_at>m.now && m.scan.ready_at-m.now<wait)
                wait=m.scan.ready_at-m.now;
            if(1000000u-m.now<wait) wait=1000000u-m.now;
            m.now+=wait;idle+=wait;
        }
    }
    if(split) {
        int dbm;uint16_t index;
        flux_async_cancel(&m.scan);
        m.receiver.now_us=m.now;
        if(flux_async_poll(&m.scan,&m.arb,&m.rf,clock_us,restore_rx,&m,&dbm,&index)!=FLUX_ASYNC_DONE)
            return 0;
    }
    *out=(flux_lab_result_t){.elapsed_us=m.now,.audio_jobs=tasks[3].runs,
        .audio_misses=tasks[3].misses,.audio_response_us=tasks[3].max_response_us,
        .input_jobs=tasks[0].runs,.input_misses=tasks[0].misses,
        .input_response_us=tasks[0].max_response_us,.rf_bins=m.rf_bins,
        .lcd_tiles=m.lcd_tiles,.pending_tiles=m.lcd.pending,.idle_us=idle,
        .overruns=tasks[0].overruns+tasks[1].overruns+tasks[2].overruns+tasks[3].overruns,
        .rf_sweeps=m.rf_bins/96};
    return 1;
}
