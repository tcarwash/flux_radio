/* tools/ssb_live_tables.py 4829 */
#include <stdint.h>
#define SL_CHIP 0x4829u
#define SL_OFF 0x22u
#define SL_K 4u
#define SL_AHEAD 8u
#define SL_TAPS 96u
#define SL_RATE 4000u
#define SL_SLOT 4000u
#define SL_AM_AT 1760u
#define SL_CODES 11
#define SL_GAINS 90
#define SL_MAP_LO (-40)
#define SL_MAP_N 50
#define SL_RELEASE 164
#define SL_BOOST 3840
#define SL_FADE 6
#define SL_WINDOW 7373
static const int16_t sl_ci[] = {6, 7, 3, -1, 2, 15, 26, 24, 9, 0, 14, 44, 58, 37, -2, -13, 24, 73, 75, 10, -64, -67, 9, 75, 33, -108, -218, -181, -38, 32, -101, -351, -474, -330, -71, -24, -331, -741, -815, -404, 92, 48, -714, -1556, -1433, 178, 2641, 4482, 4482, 2641, 178, -1433, -1556, -714, 48, 92, -404, -815, -741, -331, -24, -71, -330, -474, -351, -101, 32, -38, -181, -218, -108, 33, 75, 9, -67, -64, 10, 75, 73, 24, -13, -2, 37, 58, 44, 14, 0, 9, 24, 26, 15, 2, -1, 3, 7, 6};
static const int16_t sl_cq[] = {4, 0, -2, 2, 11, 14, 3, -12, -17, -2, 15, 10, -23, -57, -54, -18, 8, -21, -93, -139, -107, -30, -2, -77, -195, -229, -125, 16, 32, -120, -282, -250, -5, 225, 188, -94, -288, -80, 446, 813, 620, 51, -149, 663, 2288, 3615, 3418, 1408, -1408, -3418, -3615, -2288, -663, 149, -51, -620, -813, -446, 80, 288, 94, -188, -225, 5, 250, 282, 120, -32, -16, 125, 229, 195, 77, 2, 30, 107, 139, 93, 21, -8, 18, 54, 57, 23, -10, -15, 2, 17, 12, -3, -14, -11, -2, 2, 0, -4};
static const int16_t sl_adv[] = {-3942, -3757, -3572, -3387, -3202, -3018, -2833, -2648, -2463, -2277, -2092, -1906, -1720, -1535, -1349, -1163, -978, -795, -613, -430, -248, -65, 121, 306, 492, 678, 864, 1050, 1236, 1422, 1607, 1793, 1979, 2351, 2722, 3094, 3465, 3837, 4209, 4580, 4952, 5323, 5695, 6066, 6438, 6810, 7181, 7553, 7924, 8296, 8668, 9040, 9411, 9783, 10155, 10527, 10898, 11270, 11642, 12014, 12385, 12757, 13129, 13501, 13872, 14617, 15361, 16106, 16850, 17595, 18339, 19084, 19829, 20573, 21318, 22062, 22807, 23551, 24296, 25040, 25785, 26529, 27274, 28018, 28763, 29507, 30252, 30996, 31741, 32485};
static const int16_t sl_map[] = {16104, 16104, 16104, 16104, 16104, 16104, 16104, 16106, 16109, 16112, 16114, 16117, 16119, 16122, 16124, 16127, 16129, 16136, 16142, 16149, 16156, 16162, 16169, 16307, 16445, 16583, 16721, 16859, 17006, 17161, 17316, 17470, 17674, 17953, 18231, 18509, 18743, 18978, 19213, 19448, 19683, 20172, 20661, 21151, 21640, 22129, 22618, 23108, 23597, 23597};
static const int16_t sl_smooth[] = {0, 0, 0, 0, 670, 2437, 3747, 3161, 1024, -1413, -2723, -2137, -670, 0, 0, 0, 0};
static const uint8_t sl_drv[] = {154, 152, 146, 145, 144, 138, 137, 136, 130, 129, 128};
static const int16_t sl_lv[] = {-410, -896, -1562, -1843, -2150, -3072, -3277, -3840, -7040, -7757, -8448};
static const uint16_t sl_pm[] = {65354, 64444, 63169, 62805, 62441, 59346, 59711, 57162, 44783, 44237, 43509};

/* 2 m: the same voice path on its own model of the PA, fitted on the bench K6 at 144.25 MHz up to FM's full
 * power. The driver codes hardly change the level there, so one code goes out and the APC target alone carries the
 * voice: the map (in Q7) is the whole target for a level, 0 dB being what a target of 180 gives. The voice's
 * peaks go to SL_HEAD / 256 of the target that FM would use, which leaves the APC room to hurry. */
#define SL_BANDS 1
#define SL_2M(hz) ((hz) >= 144000000u && (hz) <= 148000000u)
#define SL_HEAD 230
#define SL_MAP_SHIFT (s->vhf ? 1 : 0)
static const int16_t sl_map_2m[] = {7936, 7936, 7936, 7936, 7936, 7936, 7936, 7936, 7936, 7936, 7936, 7936, 7936, 8002, 8865, 9728, 9870, 10011, 10152, 10294, 10435, 10711, 10987, 11263, 11539, 11815, 12168, 12521, 12874, 13227, 13777, 14326, 14876, 15487, 16098, 16817, 17645, 18575, 19608, 21177, 23040, 24627, 26214, 26154, 26095, 26035, 25976, 25917, 25857, 25798};
static const int16_t sl_smooth_2m[] = {0, 0, 0, 171, 696, 1283, 1537, 1359, 819, 123, -464, -717, -540, -171, 0, 0, 0};
#define SL_MAP (s->vhf ? sl_map_2m : sl_map)
#define SL_SMOOTH (s->vhf ? sl_smooth_2m : sl_smooth)
#define SL_DRV(c) (s->vhf ? sl_drv[0] : sl_drv[c])
#define SL_LV(c) (s->vhf ? 0 : sl_lv[c])
#define SL_PM(c) (s->vhf ? sl_pm[0] : sl_pm[c]) /* the phase of the code that is sent */
#define SL_FLOOR (s->vhf ? (-7936) : sl_lv[SL_CODES - 1] + SL_BIAS)
#define SL_APC_MAX (s->vhf ? s->cap : (s->cap < 88 ? s->cap : 88))
#define SL_REST_APC (s->vhf ? 62 : 61)
#define SL_KB (s->vhf ? 0 : 1108)
#define SL_UP (s->vhf ? 694 : 100)
#define SL_DOWN (s->vhf ? 644 : 98)
#define SL_TS (s->vhf ? 443 : 223)
#define SL_BIAS (s->vhf ? s->top : (-1536))
#define SL_TRIM (s->vhf ? (0) : (-410))
#define SL_LATE 8u
#define SL_PEAK_MIN 141
#define SL_QUIET 34304
#define SL_COMP 38
#define SL_CLIP (s->vhf ? 1536 : 0)
#ifndef SL_FULL
#define SL_FULL 0 /* 1 on 70 cm: FM power, but a real voice comes out heavily distorted */
#endif
#define SL_FULL_WORD (s->cap << 8 | 0xa2)
