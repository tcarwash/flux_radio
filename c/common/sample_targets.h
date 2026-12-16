/* Flux sample-acquisition target policy, independent of radio firmware ABI.
 * Describes validated board-level paths, NOT availability of a running
 * sample service. No transmit, peripheral I/O or implicit chip fallback.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_SAMPLE_TARGETS_H
#define FLUX_SAMPLE_TARGETS_H
#include <stdint.h>
#include "sample_service.h"
enum { FST_ABI_VERSION=1 };
enum { FST_K6_FD6818B=1, FST_K6_ORANGE_FD6818=2, FST_UV21_V4=3 };
enum { FST_GP0_IF=1, FST_EXTERNAL_USB_AF=2, FST_MCU_RX_AUDIO=3,
       FST_ADC_VOX_DIAG=4 };
enum { FST_CHIP_FD6818B=0x4829, FST_CHIP_FD6818=0x4819,
       FST_CHIP_UV21_BK4829=0x4829 };
enum { FST_PATH_CANDIDATE=1, FST_PATH_BOARD_VERIFIED=2,
       FST_PATH_OFFBOARD=4, FST_PATH_DIAGNOSTIC=8 };
enum { FST_OK=0, FST_WRONG_BOARD=-20, FST_NO_PATH=-21,
       FST_UNQUALIFIED=-22, FST_OFFBOARD_ONLY=-23, FST_NOT_INSTALLED=-24,
       FST_BAD_REQUEST=-25 };
typedef struct {
 uint8_t abi,board,source,flags;
 uint16_t chip_id;
 uint16_t reserved;
 uint32_t nominal_rate_hz;
 uint32_t rate_min_hz,rate_max_hz;
} fst_descriptor;
typedef struct {
 uint8_t board;
 uint16_t observed_chip;
 uint8_t source;
 uint8_t caller_offboard;
 uint8_t backend_installed;
 uint8_t runtime_qualified;
} fst_request;
/* Pure read-only board/path discovery. Does not claim runtime support. */
int fst_describe(uint8_t board,uint8_t source,fst_descriptor *out);
/* Returns OK only after exact chip, board, installed backend and independent
 * runtime qualification. The off-board USB path never authorizes MCU DMA.
 * Capability flags are supplied by trusted host, not a module request. */
int fst_admit(const fst_request *request,fst_descriptor *out);
#endif
