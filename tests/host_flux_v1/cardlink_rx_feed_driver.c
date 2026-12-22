/* Host driver: feed 16-byte CardLink frames (stdin) to the shared passive receiver,
   one frame per FIFO-word read as UV-21 would, and print each result code. */
#include <stdio.h>
#include <stdint.h>
#include "c/common/cardlink_rx.h"
#include "c/k6/card_record.h"

int main(int argc, char **argv) {
  static flux_cardlink_rx_t rx;
  uint8_t frame[K6_CA_FRAME_BYTES], wire[K6_CA_FRAME_BYTES];
  uint16_t words[8];
  int swapped = argc > 1 && argv[1][0] == 's';
  pxk6_card_t card;
  flux_cardlink_rx_reset(&rx);
  while (fread(frame, 1, sizeof frame, stdin) == sizeof frame) {
    for (unsigned i = 0; i < 8u; ++i)
      words[i] = swapped ? (uint16_t)(frame[2 * i] | frame[2 * i + 1] << 8)
                         : (uint16_t)(frame[2 * i] << 8 | frame[2 * i + 1]);
    if (flux_cardlink_words_to_wire(words, wire) < 0) { printf("x\n"); continue; }
    int rc = flux_cardlink_rx_feed(&rx, wire);
    printf("%d\n", rc);
    if (rc == 2) printf("open=%d bytes=%u\n", pxk6_card_open(rx.buf, rx.total_bytes, &card),
                        (unsigned)rx.total_bytes);
  }
  return 0;
}
