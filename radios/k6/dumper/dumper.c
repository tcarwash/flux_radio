/* K6 one-package read-only diagnostic. UART inherited from KDH bootloader.
 * Frame routines adapted from Blowfang UV-32 dumper, MIT.
 * No RF register writes, internal flash programming, NOR program/erase,
 * GPIO power latch changes or LCD operations. SPDX-License-Identifier: MIT */
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(a))
#define RCC_AHBENR REG(0x40021014)
#define RCC_APB2ENR REG(0x40021018)
#define PA(off) REG(0x48000000 + (off))
#define MODER 0x00
#define PUPDR 0x0C
#define BSRR 0x18
#define AFRL 0x20
#define BRR 0x28
#define U_ISR REG(0x4001381C)
#define U_ICR REG(0x40013820)
#define U_RDR REG(0x40013824)
#define U_TDR REG(0x40013828)
#define S_CR1 REG(0x40013000)
#define S_CR2 REG(0x40013004)
#define S_SR REG(0x40013008)
#define S_DR (*(volatile uint8_t *)0x4001300C)   /* byte access: 8-bit frames */
#define IWDG_KR REG(0x40003000)
#define SCB_AIRCR REG(0xE000ED0C)

#define CS (1u << 2)

static uint16_t crc;

static void kick(void) { IWDG_KR = 0xAAAA; }  /* reload, in case the bootloader started the watchdog */

static void tx(uint32_t b) {
    while (!(U_ISR & (1u << 7))) {}           /* TXE */
    U_TDR = b & 0xFF;
}

static void txc(uint32_t b) {                 /* send and add to the CRC-16/XMODEM */
    uint32_t c = crc ^ (b & 0xFF) << 8;
    for (int i = 0; i < 8; i++) c = (c & 0x8000) ? (c << 1) ^ 0x1021 : c << 1;
    crc = (uint16_t)c;
    tx(b);
}

/* one or more frames: n bytes from get(addr), get(addr + 1), ... (n = 0: one empty frame) */
static void out(uint32_t type, uint32_t addr, uint32_t n, uint32_t (*get)(uint32_t)) {
    do {
        uint32_t k = n > 256 ? 256 : n;
        tx(0xA5);
        tx(0x5A);
        crc = 0;
        txc(type);
        for (int i = 0; i < 32; i += 8) txc(addr >> i);
        txc(k);
        txc(k >> 8);
        for (uint32_t i = 0; i < k; i++) txc(get(addr + i));
        uint32_t c = crc;
        tx(c >> 8);
        tx(c);
        kick();
        addr += k;
        n -= k;
    } while (n);
}

static uint32_t mem(uint32_t a) { return *(volatile uint8_t *)a; }   /* code in flash may read flash */

static uint32_t spi(uint32_t b) {
    while (!(S_SR & 2u)) {}                   /* TXE */
    S_DR = (uint8_t)b;
    while (!(S_SR & 1u)) {}                   /* RXNE */
    return S_DR;
}

static uint32_t spi0(uint32_t a) { (void)a; return spi(0); }

#define PB(off) REG(0x48000400 + (off))
#define SCN (1u<<3)
#define SCK (1u<<5)
#define SDA (1u<<6)
static const char banner[]="flux k6 dumper 1";
static void pause_bus(void) { for(volatile unsigned i=0;i<30;i++){} }
static void cs(unsigned selected) { PA(selected?BRR:BSRR)=CS;pause_bus(); }
static uint32_t jedec(void) {
    cs(1);spi(0xab);cs(0);pause_bus();
    cs(1);spi(0x9f);
    uint32_t id=spi(0);id|=spi(0)<<8;id|=spi(0)<<16;cs(0);return id;
}
static void rf_id(void) {
    RCC_AHBENR |= 1u<<18;
    PB(BSRR)=SCN|SDA;PB(BRR)=SCK;
    PB(0x04)&=~(SCN|SCK|SDA);
    PB(MODER)=(PB(MODER)&~((3u<<6)|(3u<<10)|(3u<<12)))|((1u<<6)|(1u<<10)|(1u<<12));
    PB(BRR)=SCN;pause_bus();
    /* Register zero, read flag = 0x80. */
    for(unsigned i=0x80;i;i>>=1) {
        PB(BRR)=SCK;
        PB(i==0x80?BSRR:BRR)=SDA;pause_bus();
        PB(BSRR)=SCK;pause_bus();
    }
    PB(BRR)=SCK;PB(MODER)&=~(3u<<12);pause_bus();
    uint32_t id=0;
    for(unsigned i=0;i<16;i++){
        PB(BSRR)=SCK;pause_bus();
        id=(id<<1)|((PB(0x10)>>6)&1);
        PB(BRR)=SCK;pause_bus();
    }
    PB(BSRR)=SCN;out('I',id,0,mem);
}
void reset(void) {
    __asm__ volatile("cpsid i");
    RCC_AHBENR|=1u<<17;RCC_APB2ENR|=1u<<12;
    PA(BSRR)=CS;
    PA(AFRL)&=~(0xfffu<<20);
    PA(MODER)=(PA(MODER)&~((0x3fu<<10)|(3u<<4)))|((0x2au<<10)|(1u<<4));
    S_CR1=0;S_CR2=(7u<<8)|(1u<<12);
    S_CR1=0x37fu; /* master, software NSS, mode 3, /256, enabled */
    unsigned c='T';
    for(;;){
        if(c=='T'){
            out('B',(uint32_t)banner,sizeof banner-1,mem);
            out('J',jedec(),0,mem);
        }
        if(c=='I')rf_id();
        if(c=='F')out('F',0x08000000,0x20000,mem);
        if(c=='S'){
            uint32_t id=jedec();
            out('J',id,0,mem);
            if((id>>16)==0x15 && (id&255)!=0 && (id&255)!=255){
                cs(1);spi(3);spi(0);spi(0);spi(0);
                out('S',0,0x200000,spi0);cs(0);
            }
        }
        out('E',c,0,mem);
        do {kick();if(U_ISR&15)U_ICR=15;}while(!(U_ISR&32));
        c=U_RDR&255;
    }
}
__attribute__((section(".vectors"),used)) static const void *const vectors[]={
    (void *)0x20004028,(void *)reset
};
