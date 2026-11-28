/* SPDX-License-Identifier: MIT */
#ifndef K6_CRC32_H
#define K6_CRC32_H
#include <stddef.h>
#include <stdint.h>

/* IEEE reflected CRC32, using the zlib incremental convention: seed 0 for
 * a new message and pass the returned checksum to continue it. Standalone
 * native tests and loadable modules retain a private implementation. */
#if defined(K6_SHARED_CRC32) && !defined(K6_CRC32_IMPLEMENTATION)
uint32_t k6_crc32(uint32_t crc, const uint8_t *data, size_t n);
#else
#ifndef K6_CRC32_IMPLEMENTATION
static inline
#endif
uint32_t k6_crc32(uint32_t crc, const uint8_t *data, size_t n) {
    crc = ~crc;
    while (n--) {
        crc ^= *data++;
        for (unsigned i=0; i<8; ++i)
            crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1u)));
    }
    return ~crc;
}
#endif
#endif
