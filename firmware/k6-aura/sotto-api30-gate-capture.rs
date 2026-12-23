// Microphone for live Sotto, counted by hardware (K6_SOTTO_GP0_GATE=1). Replaces the DMA popcount
// reader in sotto-api30-gp0-capture.rs, same mic_stream(op=8) contract and the same 644-byte ring.
//
// REG_34 code 12 puts the mic converter's 1-bit stream (6.5 Mbit/s) on GP0 = PB1. Comparator 1 sees
// PB1 (input 4) against the internal DAC and gates TIM3 (output 3), so TIM3 counts the CPU clocks the
// stream is high: no bit is missed or read twice, which is what the old reader's hiss was. TIM17 marks
// 8 kHz; its interrupt only takes the difference of two counts. Found for live SSB (c/k6/mod/ssb_live_gate.h).
// SPDX-License-Identifier: MIT
use core::ptr::{read_volatile as rdv,write_volatile as wrv};
use core::sync::atomic::{compiler_fence,Ordering};

const RCC:u32=0x40021000;
const APB2RST:u32=RCC+0x0c;
const APB1RST:u32=RCC+0x10;
const APB2EN:u32=RCC+0x18;
const APB1EN:u32=RCC+0x1c;
const TIM3:u32=0x4000_0400;
const TIM17:u32=0x4001_4800;
const COMP:u32=0x4001_001c;
const GPIOB:u32=0x4800_0400;
const TIM3_CLOCK:u32=1<<1;
const TIM17_CLOCK:u32=1<<18;
const IRQ:u32=1<<22;
const NVIC_ISER:u32=0xe000e100;
const NVIC_ICER:u32=0xe000e180;
const NVIC_ICPR:u32=0xe000e280;
const NVIC_IPR22:u32=0xe000e416;
const PERIOD:i32=12000; // 96 MHz / 8 kHz
const DAC:u32=112;      // of 127: the cleanest level on the bench K6
const WARM:u8=8;

#[repr(C)]
pub struct PcmRing {
    pcm:[i16;320],
    produced:u8,
    consumed:u8,
    offset:u8,
    lost:u8,
}
const _:()=assert!(core::mem::size_of::<PcmRing>()==644);

#[repr(C)]
struct State {
    apb1:u32,apb2:u32,mode:u32,pull:u32,
    dc:i32,
    last_t:u16,last_a:u16,
    gain:u16,
    warm:u8,
    old_priority:u8,
}

#[cfg_attr(k6_sotto_ram0_state,link_section=".ram0")]
#[no_mangle]
pub static mut SOTTO_GP0_PCM_RING:*mut PcmRing=core::ptr::null_mut();
/// Samples taken, for checking the 8 kHz clock against ms().
#[cfg_attr(k6_sotto_ram0_state,link_section=".ram0")]
#[no_mangle]
pub static mut SOTTO_GP0_IRQ_COUNT:u32=0;
/// Latest a sample was read, in CPU clocks.
#[cfg_attr(k6_sotto_ram0_state,link_section=".ram0")]
#[no_mangle]
pub static mut SOTTO_GP0_PEAK_TICKS:u32=0;
#[cfg_attr(k6_sotto_ram0_state,link_section=".ram0")]
static mut STATE:State=State{apb1:0,apb2:0,mode:0,pull:0,dc:0,last_t:0,last_a:0,gain:0,warm:0,old_priority:0};

#[inline(always)] fn rd(a:u32)->u32{unsafe{rdv(a as *const u32)}}
#[inline(always)] fn wr(a:u32,v:u32){unsafe{wrv(a as *mut u32,v)}}

/// The stream's sum over one sample, scaled to exactly PERIOD clocks. `dt` is the real time since the
/// last reading, so a late interrupt moves a sample but adds no step from the comparator's offset.
#[inline(always)]
fn level(high:u16,dt:i32)->i32{
    let s=(2*(high as i32)-dt)*4;
    let e=(PERIOD-dt).clamp(-2000,2000);
    s+((s*((e*1398)>>8))>>16)
}

#[no_mangle]
pub unsafe extern "C" fn sotto_gate_irq(){
    wr(TIM17+0x10,0);
    let p=SOTTO_GP0_PCM_RING;
    if p.is_null(){return;}
    let (t,a)=cortex_m::interrupt::free(|_|(rd(TIM17+0x24) as u16,rd(TIM3+0x24) as u16));
    let st=&mut *core::ptr::addr_of_mut!(STATE);
    let dt=PERIOD+t as i32-st.last_t as i32;
    let s=level(a.wrapping_sub(st.last_a),dt);
    st.last_t=t;st.last_a=a;
    SOTTO_GP0_IRQ_COUNT=SOTTO_GP0_IRQ_COUNT.wrapping_add(1);
    if t as u32>SOTTO_GP0_PEAK_TICKS{SOTTO_GP0_PEAK_TICKS=t as u32;}
    if st.warm!=0{st.warm-=1;st.dc=s<<8;return;}
    st.dc+=((s<<8)-st.dc)>>8;
    let x=((s-(st.dc>>8))*st.gain as i32)>>8;
    let x=x.clamp(-32768,32767) as i16;
    let h=rdv(core::ptr::addr_of!((*p).produced));
    let tail=rdv(core::ptr::addr_of!((*p).consumed));
    if rdv(core::ptr::addr_of!((*p).lost))!=0||h.wrapping_sub(tail)>=4{
        wrv(core::ptr::addr_of_mut!((*p).lost),1);return;
    }
    let off=rdv(core::ptr::addr_of!((*p).offset));
    if off>=80{wrv(core::ptr::addr_of_mut!((*p).lost),1);return;}
    wrv(core::ptr::addr_of_mut!((*p).pcm).cast::<i16>().add((h as usize&3)*80+off as usize),x);
    if off==79{
        wrv(core::ptr::addr_of_mut!((*p).offset),0);
        compiler_fence(Ordering::Release);
        wrv(core::ptr::addr_of_mut!((*p).produced),h.wrapping_add(1));
    }else{wrv(core::ptr::addr_of_mut!((*p).offset),off+1);}
}

pub fn active()->bool{unsafe{!rdv(core::ptr::addr_of!(SOTTO_GP0_PCM_RING)).is_null()}}
pub fn samples()->u32{unsafe{rdv(core::ptr::addr_of!(SOTTO_GP0_IRQ_COUNT))}}
pub fn latest()->u32{unsafe{rdv(core::ptr::addr_of!(SOTTO_GP0_PEAK_TICKS))}}

/// `gain`/256 of the raw level, which is four times the stream's sum (full scale 48000).
pub fn start(ptr:*mut u8,gain:u32)->bool{
    cortex_m::interrupt::free(|_|unsafe{
        if active()||ptr.is_null()||(ptr as usize&3)!=0||gain==0||gain>8192
           ||super::pcm_capture::active(){return false;}
        let st=&mut *core::ptr::addr_of_mut!(STATE);
        let apb1=rd(APB1EN);let apb2=rd(APB2EN);
        if apb1&TIM3_CLOCK!=0||apb2&TIM17_CLOCK!=0||rd(NVIC_ISER)&IRQ!=0{return false;}
        if !super::txdog::pcm_vector(true,sotto_gate_irq as *const () as usize as u32|1){return false;}
        st.apb1=apb1;st.apb2=apb2;st.mode=rd(GPIOB);st.pull=rd(GPIOB+0x0c);
        st.gain=gain as u16;st.warm=WARM;st.dc=0;
        st.old_priority=rdv(NVIC_IPR22 as *const u8);
        SOTTO_GP0_IRQ_COUNT=0;SOTTO_GP0_PEAK_TICKS=0;
        let p=ptr.cast::<PcmRing>();
        wrv(core::ptr::addr_of_mut!((*p).produced),0);
        wrv(core::ptr::addr_of_mut!((*p).consumed),0);
        wrv(core::ptr::addr_of_mut!((*p).offset),0);
        wrv(core::ptr::addr_of_mut!((*p).lost),0);
        wr(APB2EN,apb2|TIM17_CLOCK|1);wr(APB1EN,apb1|TIM3_CLOCK);
        wr(COMP+4,1);wr(COMP+8,DAC);
        wr(GPIOB+0x0c,st.pull&!0xc);              // PB1 analog, no pull
        wr(GPIOB,st.mode|0xc);
        wr(COMP,1|4<<1|3<<9);
        wr(TIM3+0x2c,0xffff);wr(TIM3+0x18,1);wr(TIM3+0x08,5<<4|5);wr(TIM3,1);
        wr(TIM17,0);wr(TIM17+0x28,0);wr(TIM17+0x2c,PERIOD as u32-1);wr(TIM17+0x14,1);
        wr(TIM17+0x10,0);wr(TIM17+0x0c,1);
        st.last_t=0;st.last_a=0;
        SOTTO_GP0_PCM_RING=p;
        wrv(NVIC_IPR22 as *mut u8,0x80);
        wr(NVIC_ICPR,IRQ);wr(NVIC_ISER,IRQ);wr(TIM17,1);
        true
    })
}

pub fn stop(){
    cortex_m::interrupt::free(|_|unsafe{
        if !active(){return;}
        let st=&*core::ptr::addr_of!(STATE);
        wr(NVIC_ICER,IRQ);wr(TIM17,0);wr(TIM17+0x0c,0);wr(TIM17+0x10,0);wr(NVIC_ICPR,IRQ);
        SOTTO_GP0_PCM_RING=core::ptr::null_mut();
        let _=super::txdog::pcm_vector(false,0);
        wrv(NVIC_IPR22 as *mut u8,st.old_priority);
        wr(COMP,0);wr(COMP+4,0);wr(COMP+8,0);
        wr(APB2RST,rd(APB2RST)|TIM17_CLOCK);wr(APB2RST,rd(APB2RST)&!TIM17_CLOCK);
        wr(APB1RST,rd(APB1RST)|TIM3_CLOCK);wr(APB1RST,rd(APB1RST)&!TIM3_CLOCK);
        wr(GPIOB,(rd(GPIOB)&!0xc)|(st.mode&0xc));wr(GPIOB+0x0c,(rd(GPIOB+0x0c)&!0xc)|(st.pull&0xc));
        wr(APB2EN,st.apb2);wr(APB1EN,st.apb1);
    })
}
