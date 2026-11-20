// MCU-only sidetone. No RFIC access, no DMA and no shared arena.
// All calls from the main context, with exclusive ownership of idle TIM1.
const RCC: u32 = 0x40021018;
const GPIO: u32 = 0x48000000;
const TIM: u32 = 0x40012c00;
const ARR: u32 = 12_000_000 / 700 - 1;
const ADDRS: [u32; 12] = [
    GPIO, GPIO+8, GPIO+0x24, TIM, TIM+0x0c, TIM+0x1c,
    TIM+0x20, TIM+0x28, TIM+0x2c, TIM+0x30, TIM+0x40, TIM+0x44,
];
static mut SAVED: Option<([u32;12],bool)> = None;
fn rd(a:u32)->u32 {unsafe {core::ptr::read_volatile(a as *const u32)}}
fn wr(a:u32,v:u32){unsafe {core::ptr::write_volatile(a as *mut u32,v)}}
fn mod_bits(a:u32,mask:u32,v:u32){wr(a,(rd(a)&!mask)|(v&mask));}
pub fn active()->bool {unsafe {(*core::ptr::addr_of!(SAVED)).is_some()}}
pub fn start()->bool {
    if active(){return true;}
    let clock=rd(RCC)&(1<<11)!=0;
    mod_bits(RCC,1<<11,1<<11);
    // Do not preempt the voice pager or another timer user.
    if rd(TIM)&1!=0 || rd(TIM+0x0c)!=0 || rd(0x40020058)&1!=0 {
        if !clock {mod_bits(RCC,1<<11,0);}
        return false;
    }
    let mut saved=[0;12];
    for (i,a) in ADDRS.iter().enumerate(){saved[i]=rd(*a);}
    unsafe {core::ptr::write(core::ptr::addr_of_mut!(SAVED),Some((saved,clock)));}
    wr(TIM,0);wr(TIM+0x0c,0);wr(TIM+0x28,7);wr(TIM+0x2c,ARR);
    wr(TIM+0x30,0);wr(TIM+0x40,0);
    mod_bits(TIM+0x1c,0xff00,(6<<12)|(1<<11));wr(TIM+0x20,1<<12);
    wr(TIM+0x14,1);wr(TIM+0x10,0);
    mod_bits(GPIO+0x24,0xf<<12,2<<12);
    mod_bits(GPIO+8,3<<22,3<<22);
    mod_bits(GPIO,3<<22,2<<22);
    wr(TIM,(1<<7)|1);mod_bits(TIM+0x44,1<<15,1<<15);
    true
}
pub fn key(on:bool) {if active(){wr(TIM+0x40,if on {(ARR+1)/16}else{0});}}
pub fn stop() {
    let Some((s,clock))= (unsafe {core::ptr::read(core::ptr::addr_of!(SAVED))}) else{return;};
    unsafe {core::ptr::write(core::ptr::addr_of_mut!(SAVED),None);}
    wr(TIM+0x40,0);mod_bits(TIM+0x44,1<<15,0);wr(TIM,0);
    // Only restore the PA11 fields; adjacent GPIOs may have changed.
    mod_bits(GPIO,3<<22,s[0]);mod_bits(GPIO+8,3<<22,s[1]);
    mod_bits(GPIO+0x24,0xf<<12,s[2]);
    for i in [5,6,7,8,9,10,11] {wr(ADDRS[i],s[i]);}
    wr(TIM+0x14,1);wr(TIM+0x10,0);wr(TIM+0x0c,s[4]);wr(TIM,s[3]);
    if !clock {mod_bits(RCC,1<<11,0);}
}
