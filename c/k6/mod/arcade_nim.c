/* RADIO ARCADE: NIM — two-player hot-seat game for the Flux K6.
 *
 * 12 stones, players alternate taking 1/2/3. Last stone wins.
 * MENU confirms the selected take; 1/2/3 or UP/DOWN choose. After a win,
 * MENU restarts. EXIT returns to Aura. No RF, no serial, no SPI and no
 * transmitter or tuner functions are touched by this module.
 *
 * This game is deliberately local-only until a verified bidirectional
 * managed packet modem is present. Wire format: k6_arcade_wire.h.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 6
#define K6_MODULE_OPT z
#include "k6ui.h"

K6_MODULE_NAME("ARCADE NIM");

static void arc_show(ui_t *ui, unsigned stones, unsigned selected,
                     unsigned player, unsigned winner, const char *notice) {
  char text[UI_COLS+1], board[13], *p;
  unsigned i;
  ui_text(ui, 0, "RADIO ARCADE: NIM");
  if (winner) {
    p = ui_put(text, "PLAYER ");
    p = ui_dec(p, winner, 1);
    ui_put(p, " WINS!");
  } else {
    p = ui_put(text, "P");
    p = ui_dec(p, player, 1);
    p = ui_put(p, " TURN  STONES ");
    ui_dec(p, stones, 2);
  }
  ui_text(ui, 1, text);
  for (i = 0; i < 12; i++) board[i] = i < stones ? '#' : '.';
  board[12] = 0;
  ui_text(ui, 2, board);
  if (winner) ui_text(ui, 3, "MENU: PLAY AGAIN");
  else {
    p = ui_put(text, "TAKE ");
    p = ui_dec(p, selected, 1);
    p = ui_put(p, " OF ");
    ui_dec(p, stones < 3 ? stones : 3, 1);
    ui_text(ui, 3, text);
  }
  ui_text(ui, 4, notice);
  ui_text(ui, 5, winner ? "M:AGAIN  X:EXIT" : "1-3 PICK M:GO X:EXIT");
  ui_now(ui);
}

int k6_main(const k6_api_t *api) {
  ui_t ui;
  uint8_t stones = 12, selected = 1, player = 1, winner = 0;
  char notice[UI_COLS+1];
  int k;
  if (!api || api->abi != 1 || api->level < 6) return -3;
  ui_begin(&ui, api, "RADIO ARCADE: NIM", "LOCAL PLAY / NO RF");
  if (!ui.on) return -4;
  ui_release(&ui);
  ui_put(notice, "LOCAL PLAY ONLY");
  arc_show(&ui, stones, selected, player, winner, notice);
  api->say("arcade nim local start");
  for (;;) {
    unsigned limit = stones < 3 ? stones : 3;
    k = ui_key(&ui);
    if (!k) { api->delay_us(10000); continue; }
    if (k == 'X') break;
    if (winner) {
      if (k == 'M') {
        stones = 12; selected = player = 1; winner = 0;
        ui_put(notice, "NEW LOCAL GAME");
        arc_show(&ui, stones, selected, player, winner, notice);
      }
      continue;
    }
    if (k >= '1' && k <= '3') {
      if ((unsigned)(k-'0') <= limit) {
        selected = (uint8_t)(k-'0');
        ui_put(notice, "PRESS MENU TO TAKE");
      } else ui_put(notice, "TOO MANY STONES");
    } else if (k == 'U' || k == 'D') {
      if (k == 'U' && selected < limit) selected++;
      if (k == 'D' && selected > 1) selected--;
      ui_put(notice, "PRESS MENU TO TAKE");
    } else if (k == 'M') {
      char report[UI_COLS+1], *p;
      unsigned moved = player;
      p = ui_put(report, "arcade P");
      p = ui_dec(p, moved, 1);
      p = ui_put(p, " took ");
      ui_dec(p, selected, 1);
      api->say(report);
      stones = (uint8_t)(stones - selected);
      if (!stones) {
        winner = player;
        ui_put(notice, "LOCAL GAME COMPLETE");
        api->say("arcade nim local winner");
      } else {
        player = player == 1 ? 2 : 1;
        selected = 1;
        ui_put(notice, "PASS RADIO TO NEXT P");
      }
    } else continue;
    arc_show(&ui, stones, selected, player, winner, notice);
  }
  api->say("arcade nim local exit");
  return winner;
}
