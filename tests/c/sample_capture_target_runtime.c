/* Minimal freestanding runtime for the isolated Thumb test, not firmware. */
#include <stddef.h>
void __aeabi_memclr(void *p, size_t n) {
    volatile unsigned char *d=p;while(n--)*d++=0;
}
void __aeabi_memclr4(void *p,size_t n){__aeabi_memclr(p,n);}
void __aeabi_memclr8(void *p,size_t n){__aeabi_memclr(p,n);}
void *memset(void *p,int v,size_t n) {
    volatile unsigned char *d=p;while(n--)*d++=(unsigned char)v;return p;
}
void __aeabi_memcpy(void *dst,const void *src,size_t n) {
    volatile unsigned char *d=dst;const volatile unsigned char *s=src;
    while(n--)*d++=*s++;
}
void __aeabi_memcpy4(void *dst,const void *src,size_t n){__aeabi_memcpy(dst,src,n);}
