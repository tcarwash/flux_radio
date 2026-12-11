/* Byte-exact ARM EABI memory helpers for the pinned K6 plugin-LTO profile.
 * Volatile accesses prevent the compiler from lowering these loops back into
 * the helpers being defined. This object replaces k6_mem.o only in the exact
 * profile that uses linker-plugin LTO.
 */
typedef unsigned int size_t;
typedef unsigned char u8;

static void copy_bytes(void *dst, const void *src, size_t n) {
    volatile u8 *d = (volatile u8 *)dst;
    const volatile u8 *s = (const volatile u8 *)src;
    while (n--) *d++ = *s++;
}

static void move_bytes(void *dst, const void *src, size_t n) {
    volatile u8 *d = (volatile u8 *)dst;
    const volatile u8 *s = (const volatile u8 *)src;
    if (d == s || n == 0) return;
    if ((size_t)d < (size_t)s) {
        while (n--) *d++ = *s++;
    } else {
        d += n;
        s += n;
        while (n--) *--d = *--s;
    }
}

static void fill_bytes(void *dst, size_t n, u8 value) {
    volatile u8 *d = (volatile u8 *)dst;
    while (n--) *d++ = value;
}

void __aeabi_memcpy(void *d, const void *s, size_t n) { copy_bytes(d, s, n); }
void __aeabi_memcpy4(void *d, const void *s, size_t n) { copy_bytes(d, s, n); }
void __aeabi_memcpy8(void *d, const void *s, size_t n) { copy_bytes(d, s, n); }
void __aeabi_memmove(void *d, const void *s, size_t n) { move_bytes(d, s, n); }
void __aeabi_memmove4(void *d, const void *s, size_t n) { move_bytes(d, s, n); }
void __aeabi_memmove8(void *d, const void *s, size_t n) { move_bytes(d, s, n); }
void __aeabi_memset(void *d, size_t n, int v) { fill_bytes(d, n, (u8)v); }
void __aeabi_memset4(void *d, size_t n, int v) { fill_bytes(d, n, (u8)v); }
void __aeabi_memset8(void *d, size_t n, int v) { fill_bytes(d, n, (u8)v); }
void __aeabi_memclr(void *d, size_t n) { fill_bytes(d, n, 0); }
void __aeabi_memclr4(void *d, size_t n) { fill_bytes(d, n, 0); }
void __aeabi_memclr8(void *d, size_t n) { fill_bytes(d, n, 0); }
