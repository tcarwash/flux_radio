# Flux Ecosystem Architecture & Roadmap

**Status:** Proposed design & roadmap (2026-12-13).  
**Scope:** Unifying two-radio packet/chat experiences, multi-radio hardware parity (`k6-fd6818b`, `k6-fd6818`, and `uv21`), and a generic display/UI abstraction supporting both 128×64 monochrome LCDs and color TFT screens (such as the UV-21).

---

## 1. Vision: One Cohesive Radio OS

Flux already has the core building blocks of a modular radio platform:
- Sideloadable native modules (`c/k6/k6_mod.h`, API26 mode registry, API27 packet mailbox)
- Feature-pack dependency resolution (`config/k6-feature-packs.json`, `tools/k6_pack_build.py`)
- Native EXPLORE-style on-radio Inbox (`K6_NATIVE_INBOX=1`) with VFO unread badge and TIM17 flashlight breathing
- Offline-verified two-radio protocols (`radio_arcade` Nim over FSK, CardLink RX frame parser, KISS TNC)
- Local host tooling: Catalog (`:5055`), Companion (`:8776`), and Emulator Workbench (`sim/k6ide.py` on `:5056`)

To feel like one cohesive ecosystem across multiple radios, Flux needs three architectural pillars:
1. **A shared two-radio packet & Inbox spine** connecting every modem, VFO, and host tool.
2. **A clean Radio & Board HAL** so `k6-fd6818b` (`0x4829`), `k6-fd6818` (`0x4819`), and future `uv21` targets run the same core OS and modules.
3. **A semantic Display & Theme abstraction** so modules render cleanly on 128×64 1-bit LCDs *and* scale naturally to color TFTs without rewriting every app.

---

## 2. Pillar 1 — Two-Radio Experiences

### 2.1 Shared Packet & Inbox Spine
Today, `radio_arcade` Nim, CardLink, APRS, and KISS each handle frames in their own way. Unifying them around the existing API26/API27 host-owned infrastructure turns the radio into a connected communicator:

```text
  [ Modem Providers ]        [ Host-Owned Spine ]         [ Consumers ]
  APRS-1200 / FSK / CW  ──▶  API27 Packet Mailbox   ──▶  Native Inbox (SYS / MODEM / RADIO)
  (TX/RX via API26/27)       + k6ss_host_rx / rx_put      VFO / Single-VFO Widget Pane
                             (provenance + dedupe)        Companion "Digital Desk" (KISS/Chat)
                                                          Module-to-Module (CardLink, Arcade)
```

- **Decoded Modem RX → Inbox Bridge:** Any installed modem that decodes a valid frame forwards `(mode_id, verified_callsign_or_UNKNOWN, sanitized_24B_preview)` through the host-owned RX path. System notices remain unforgeable (`SYS` / `SYS!` / `MODEM` vs `RADIO`).
- **Actionable Inbox Items:** Selecting a `RADIO` notice in the Inbox offers context actions without leaving the radio OS:
  - *Tune VFO B* to the heard frequency/mode (via `vfo_b_tune` conventions in `docs/k6-ui-conventions.md`).
  - *Reply / Open in Chat* when a bidirectional packet mode is active.
- **Two-Radio Features Built on the Same Pipe:**
  - **Keyboard-to-Keyboard Chat:** Companion (`tools/k6_companion.py`) provides a unified "Digital Desk" tab that speaks KISS / API27 mailbox to whichever modem is active on the radio, plus a CW/CWF keyer.
  - **Radio-to-Radio Sharing:** CardLink contact cards, `radio_arcade` (Nim) turns/ACKs, and compact memory-channel or theme-palette exchanges over RF.
  - **Optional RTL-SDR Integration:** Receive-only local SDR capture for practice, panadapter/waterfall, and decoding CardLink/packet bursts without tying up the radio's serial port.

### 2.2 Half-Duplex & RF Safety Gates
- All RF-transmitting modes must go through host-managed PTT, `txdog` watchdog, band/profile locks, and explicit half-duplex ownership (never key TX while another module or serial job owns the RF path).
- Physical two-radio features remain gated on dummy-load qualification per `AGENTS.md` and `plan.md`.

---

## 3. Pillar 2 — Hardware Parity (`k6-fd6818b`, `k6-fd6818`, `uv21`)

### 3.1 Layered Firmware Architecture
Extending `docs/k6-hardware-parity-plan.md`, all targets should share the same **Core OS** and **Module ABI**, differing only in the **Board/RF HAL** and **Display Backend**:

| Layer | Responsibility | Target-Specific? |
| --- | --- | --- |
| **Modules (`local-modules/`)** | UI workflows, scanners, games, digital apps | **No** (compiled once per CPU arch / ABI, capability-gated) |
| **Flux Core OS** | VFO, Memory Categories, Mode Registry, Packet Mailbox, Native Inbox, Standby/APO, Module Loader | **No** (shared across all targets) |
| **Display & Input Backend** | Framebuffer/flush, semantic color mapping, keypad matrix, backlight/LED | **Yes** (128×64 1-bit vs UV-21 color TFT) |
| **Board & RF HAL** | RFIC register driver (`FD6818B` vs `FD6818` vs UV-21 RFIC), audio path, PA/PTT, `txdog`, SPI/KUL2 storage | **Yes** (per board/chipset) |

### 3.2 Target Registry & Build System
- Extend `firmware/k6-aura/build-fd6818b.sh` into a target-aware entry point driven by a machine-readable target registry (e.g., `config/k6-targets.json`):
  - `k6-fd6818b` (`0x4829`): current reference target.
  - `k6-fd6818` (`0x4819`): Phase 1 parity target per `docs/k6-hardware-parity-plan.md`.
  - `uv21-generic` (placeholder until exact UV-21 MCU, RFIC, LCD controller, and flash layout are pinned).
- Every target declares:
  - CPU/ABI (`thumbv6m-none-eabi`, Cortex-M4, etc.)
  - Flash/RAM budgets and linker script
  - Hardware capability flags (`CAP_FSK_RAW`, `CAP_AFSK`, `CAP_COLOR_DISPLAY`, `CAP_HW_PWM_LED`, etc.)
- **Consistent UX Across Radios:** Key semantics (`A/B` long hold for VFO B handoff, `MENU`, `EXIT`, `BAND/#`, action chirps) follow `docs/k6-ui-conventions.md` on every target so muscle memory transfers 1:1.

---

## 4. Pillar 3 — Generic Display & Color Abstraction (Mono ↔ UV-21 Color TFT)

### 4.1 Design Principle: Semantic UI First, Pixels Second
`c/k6/k6_mod.h` already uses high-level UI calls (`lcd_text`, `lcd_bar`, `lcd_wf`, `lcd_glyphs`, `lcd_explore_header`, `lcd_explore_frame`). This is the right foundation—modules should **never** assume 1-bit page-major memory layout or hardcode RGB565 pixel values.

Instead, introduce a **Display Capability & Semantic Palette** layer (targeted for the Flux v1 ABI in `docs/flux-v1-freeze-intent.md`):

1. **Display Geometry Query (`disp_info`):**
   - Reports logical grid (`cols`, `rows`), physical pixel dimensions (`width`, `height`), color depth (`1bpp` vs `rgb565`), and optional capabilities (`HAS_COLOR`, `HAS_DUAL_PANE`).
   - Modules lay out text/bars/waterfalls relative to `disp_info` rather than assuming 128×64.

2. **Semantic Color Roles (No Hardcoded Hex/RGB in Modules):**
   Modules tag UI elements with semantic roles:
   - `ROLE_BG`, `ROLE_FG`, `ROLE_MUTED`
   - `ROLE_HEADER_BG`, `ROLE_HEADER_FG`
   - `ROLE_ACCENT` / `ROLE_SELECTED`
   - `ROLE_RX_ACTIVE` (e.g., green on color, solid indicator on mono)
   - `ROLE_TX_ACTIVE` (e.g., red/amber on color, inverted badge on mono)
   - `ROLE_WARN` / `ROLE_ERR` (e.g., Inbox `SYS!` alerts, low battery)
   - `ROLE_WF_PALETTE` (waterfall intensity `0..255` mapped to 1-bit dither/threshold on K6, or a heat-map LUT on UV-21)

3. **How It Renders on Each Hardware Class:**
   - **128×64 Monochrome (K6 FD6818/B):** Maps semantic roles to normal vs. inverted ink; zero extra RAM cost for color tables.
   - **Color TFT (UV-21):** Maps semantic roles to an active color theme (configurable in Designer / on-radio settings). Higher resolution also unlocks **Single-VFO + Live Widget Pane** (VFO A on top, live mini-waterfall / Inbox ticker / digital decode on bottom) without cramping.

4. **Theme & Designer Compatibility:**
   - Existing K6T monochrome themes continue to work on color screens by applying the target's foreground/background/accent palette.
   - A future optional K6T palette chunk lets Designer authors customize color themes for UV-21 while cleanly falling back on 1-bit K6.

---

## 5. Phased Roadmap

### Phase A — Stabilization & Headroom (K6-FD6818B, Current Hardware)
- [x] **Decoded Modem RX → Inbox Bridge:** Added `c/k6/mod/k6_rx_inbox_bridge.h`, wired `k6_shared_notice_radio_frame_payload` into `c/k6/mod/k6_shared_resident_probe.c` + `firmware/k6-aura/apply-notification-routing.py`, and wired `api->publish_rx(1u, ...)` into `c/k6/mod/aprsclk.c` (`tests/test_k6_rx_inbox_bridge.py` passed; API27 → `INBOX` + Widget Pane + TIM17 LED verified on `/dev/ttyACM2`). Over-the-air two-radio RF decode remains open.
- [x] **Memory Categories (`K6CG` v1, KUL2 object 241):** Added `c/k6/mod/k6_mem_groups.h`, reserved `KU_OBJECT_MEM_GROUPS = 241` in `c/k6/user_object_ids.h` / `tools/k6_user_object_ids.py`, wired `CHANNELS` category filtering (`BAND`/`#`) via `firmware/k6-aura/apply-memory-categories.py`, and flashed `K6_USER_STORE=1` (`da7dd9809fa2a9b4`) onto `/dev/ttyACM1` and `/dev/ttyACM2` (`tests/test_k6_mem_groups_c.py` passed).
- [ ] **Flash Headroom Recovery:** Reclaim ≥836 B (target ≥1.5 KiB reserve) in the full 4-pack image, and complete physical TX-watchdog/stack qualification (`plan.md` lines 25–32).
- [ ] **Standby/APO:** Wire tested policy into firmware once flash/RAM0 budgets allow.

### Phase B — Target-Aware Builds & FD6818 Parity
- [x] **Target Registry, CLI & Pack Gating (`config/k6-targets.json`, `tools/k6_targets.py`, `tools/k6_pack_build.py`, `firmware/k6-aura/build-target.sh`):** Added machine-readable target definitions for `k6-fd6818b` (`0x4829`), `k6-fd6818` (`0x4819`), and `uv21-generic`, plus capability-gated `k6.py plan/build --target` (`tests/test_k6_targets.py` passed).
- [x] **Board/RF HAL Contract (`c/k6/k6_hal.h`):** Defined `k6_hal_t` and `k6_hal_validate` separating RFIC, display, PTT/watchdog, and SPI storage from Core OS (`tests/test_k6_hal_and_uv21_sim.py` passed).
- [ ] **FD6818 (`0x4819`) Firmware Port:** Implement `k6-fd6818` Aura driver adapter and CI matrix build (`docs/k6-hardware-parity-plan.md`).

### Phase C — Two-Radio Spine & Unified Host Studio
- [x] **Companion Digital Desk & Live Caps (`tools/k6_companion.py`, `tools/k6_companion_static/`):** Added `DigitalDesk` (`/api/digital/queue`, `/api/digital/stage`, `/api/digital/clear`) and `/api/caps` (`tests/test_k6_companion.py` 10/10 passed).
- [x] **Single-VFO Live Widget Pane (`c/k6/k6_widget_pane.h`, `firmware/k6-aura/apply-native-inbox-build.py`):** Wired reversible secondary pane (`VFO B` ↔ `INBOX` ↔ `WF PEAK` ↔ `MODEM`) on long-press `0` and verified on physical `/dev/ttyACM2` LCD (`tests/test_k6_widget_pane.py` passed).
- [ ] **Bidirectional Packet Qualification:** Qualify a host-managed packet mode on dummy load, then enable end-to-end `radio_arcade` Nim, CardLink, and directed Inbox chat between two radios.

### Phase D — Flux v1 ABI, Display Abstraction & UV-21 Bring-Up
- [x] **Display & Semantic Color Header (`c/k6/k6_display.h`):** Defined `k6_disp_info_t`, semantic color roles (`K6_COLOR_*`), 1bpp/RGB565 mappers, and waterfall heat-map LUT (`tests/test_k6_display_abstraction.py` passed).
- [x] **Emulator Color Preview (`sim/k6ide.py`, `sim/k6ide_templates/index.html`):** Added `DISPLAY_PALETTES` (`mono-k6`, `uv21-cyan`, `uv21-amber`, `uv21-phosphor`), `/api/screen.svg?palette=...`, and `/api/targets` (`tests/test_k6_display_abstraction.py` passed).
- [ ] **Flux v1 ABI Freeze (`docs/flux-v1-freeze-intent.md`):** Wire `k6_disp_info_t` and capability-flagged service groups into the frozen ABI; retire pre-v1 shims to reclaim multi-KiB flash.
- [ ] **UV-21 Hardware Pinning & HAL:** Plug in UV-21 to identify MCU, RFIC, LCD controller, and flash/bootloader, then implement its `k6_hal_t` + RGB565 backend.
