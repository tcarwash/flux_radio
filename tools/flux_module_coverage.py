#!/usr/bin/env python3
"""Auditable, conservative inventory of ALL Flux module sources for UV-21.

An audit classification is NOT a claim that an ARM binary runs. "available"
requires an explicit catalog/admission route and separate emulator evidence.
No radio, build or signing operation happens here.
SPDX-License-Identifier: MIT
"""
from __future__ import annotations
import argparse
import collections
import json
import re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CATALOG=ROOT/"config/flux-catalog.json"
PACKS=ROOT/"config/k6-feature-packs.json"
NATIVE_UV21=ROOT/"radios/uv21-reference/catalog.json"
PORTABLE=ROOT/"modules/portable/catalog.json"
K6_MODULES=ROOT/"c/k6/mod"
TARGETS=ROOT/"radios/profiles/targets.json"

# Each *curated* module has an explicit named blocker, not a sweep of
# heuristics that might accidentally promote something to "compatible".
# New curated modules must be reviewed and added here before CI passes.
BLOCKERS={
 "aprs": ("rx-audio-stream", "K6 APRS AFSK sample acquisition is not available to U2M modules"),
 "aprs-gps-sync": ("settings-and-aprs", "UV-21 lacks K6's APRS position and UTC settings services"),
 "aprs-beacon": ("transmit-disabled", "AX.25 AFSK TX and configured identity require separately validated TX backend"),
 "aprs-kiss-rx": ("rx-audio-stream", "KISS packet RX requires a validated AF/FSK acquisition and cable transport"),
 "cardlink": ("fsk-and-storage", "native frame FSK RX/TX, safe card storage and Data service not available"),
 "explore_scan": ("scanner-state-and-navigation", "UV-21 API2 text/progress and key-cancel exist; K6 EXPLORE candidate engine, decoded-signal actions, navigation and repeater storage are not ported"),
 "surf": ("host-scanner-and-ui", "shared partial lens/peaks, not complete K6 SURF app/input lifecycle"),
 "gw": ("graphics-and-game-controls", "UV-21 API2 supports text/progress/key-cancel, but Groundwave needs shared sprite/scene rendering, rich game controls and validated Data transport"),
 "rfbaseb": ("chip-specific-if", "K6 FD6818B GP0 IF survey and receiver setup; no proven UV-21 stream"),
 "rffskrx": ("native-fsk", "U2M lacks signed module-managed RF FSK RX FIFO service"),
 "rffsktx": ("transmit-disabled", "U2M module PA/TX service deliberately unavailable"),
 "aisclk": ("chip-specific-if", "K6 AIS timing/IF and UTC clock source not exposed on UV-21"),
 "aisships": ("chip-specific-if", "K6 IF burst capture and AIS decode input not exposed"),
 "alarm": ("clock-and-audio", "UTC wallclock/notification speaker and cancel UI services absent"),
 "clkget": ("wallclock", "K6 host clock_get not in U2M API"),
 "cwkey": ("transmit-disabled", "keyed carrier RF output and PA not qualified"),
 "cwlisten": ("uv21-timed-tone-input", "K6 tone-gate polling is now behind a shared timed event interface, and the Morse decoder is common Flux code; UV-21 has NO verified module tone input or live CW receive adapter"),
 "dmrrx": ("chip-specific-if", "K6 GP0 capture/DMA/decoder stream absent on UV-21"),
 "ft8rx": ("chip-specific-if", "K6 GP0 DMA IF stream and phase timing absent on UV-21"),
 "ft8tx": ("transmit-disabled", "TX disabled and K6's bench-specific modulation not portable"),
 "midi": ("speaker-tone-and-timing", "U2M API2 has basic LCD/key-cancel but no K6 speaker PWM/tone/timer service or music transport"),
 "morse": ("transmit-disabled", "MCW paddle needs TX, key and audio services"),
 "pocsag": ("chip-specific-if", "K6 IF sample stream/FSK detector needs UV-21 acquisition validation"),
 "rangerx": ("chip-specific-if", "K6 raw FSK receive GPIO timing not available"),
 "rangetx": ("transmit-disabled", "direct FSK transmitter and PA unavailable"),
 "rtls": ("persistent-library", "K6 repeater journal/memory flash service absent; cannot repurpose factory NOR"),
 "samerx": ("chip-specific-if", "K6 raw FSK audio sampler and SAME decode input not available"),
 "stockfont": ("factory-font-and-display", "K6 factory font layout/SPI font and mono LCD glyph API differ"),
 "wsprbcn": ("transmit-disabled", "TX disabled; K6's legacy experimental FM-FSK behavior not portable"),
 "wspriq": ("chip-specific-if", "K6 IF DMA/stream transport absent on UV-21"),
 "wsprtx": ("transmit-disabled", "TX disabled; legacy experimental FM-FSK is not WSPR RF"),
}

def source_evidence(name: str):
    path=K6_MODULES/(name+".c")
    if not path.is_file():
        raise ValueError("missing K6 module source "+name)
    text=path.read_text()
    # Follow source-included C variants, not headers with ABI declarations:
    # counting API struct declarations as actual calls would overreport the
    # capabilities needed by every harmless module.
    def implementations(file, seen):
        resolved=file.resolve()
        if resolved in seen or not resolved.is_relative_to(ROOT):
            return ""
        seen.add(resolved)
        body=file.read_text()
        for include in re.findall(r'^\s*#\s*include\s+"([^"]+\.c)"',body,re.M):
            child=(file.parent/include).resolve()
            if child.is_file() and child.is_relative_to(ROOT):
                body+="\n"+implementations(child,seen)
        return body
    expanded=implementations(path,set())
    known={"say","ticks","fd_read","fd_write","delay_us","tune","rx_hz","ms",
           "key_down","key_poll","scratch","lcd_text","lcd_bar","lcd_wf",
           "lcd_flush","lcd_glyphs","lcd_explore_frame","led","clock_get",
           "clock_set","fl_read","fl_prog","fl_erase","tx_on","tx_off",
           "tx_pa","fsk_tx_send","fsk_rx_start","fsk_rx_read","fsk_rx_stop",
           "settings_read","card_store","afsk_tx_send","cw_init","cw_feed",
           "cw_call","cw_flush","explore_xs_init","explore_xs_step",
           "explore_ex_init","explore_ex_view","explore_ex_tone"}
    fields=sorted(set(re.findall(r"->([a-z][a-z0-9_]*)",expanded))&known)
    includes=re.findall(r'^\s*#\s*include\s+"([^"]+)"',text,re.M)
    effects=[]
    if any(f.startswith("tx_") or f in ("afsk_tx_send","fsk_tx_send") for f in fields):
        effects.append("transmit-api")
    if re.search(r'\b(?:0x400[0-9a-fA-F]{5}u?|0x480[0-9a-fA-F]{5}u?|GPIO[A-Z]|DMA[0-9])\b',expanded):
        effects.append("board-mmio-or-dma")
    if any(x in fields for x in ("fl_read","fl_prog","fl_erase","card_store","settings_read")):
        effects.append("k6-persistent-storage")
    if any(x in fields for x in ("lcd_text","lcd_flush","lcd_wf","lcd_glyphs","lcd_explore_frame")) or "k6ui.h" in includes:
        effects.append("k6-ui")
    if any(x in fields for x in ("scratch","key_down","key_poll","led","clock_get","clock_set")):
        effects.append("k6-host-service")
    if "fd_write" in fields:
        effects.append("raw-register-write")
    if any("gp0" in x or "i2s" in x or "aispoll" in x for x in includes):
        effects.append("chip-specific-sampling")
    return {"source":str(path.relative_to(ROOT)), "api_fields":fields,
            "includes":includes,"risk_evidence":effects}

def inventory():
    curated=json.loads(CATALOG.read_text())["local_metadata"]
    portable=json.loads(PORTABLE.read_text())["modules"]
    portable_by_id={m["id"]:m for m in portable}
    native=json.loads(NATIVE_UV21.read_text())["modules"]
    manifest=json.loads(PACKS.read_text())
    named={k:m for k,m in curated.items() if "source_module" in m}
    source_to_catalog=collections.defaultdict(list)
    for name,meta in named.items():
        source_to_catalog[meta["source_module"]].append(name)
    # All user-facing entries must be reviewed explicitly.
    assert set(BLOCKERS)|{"rflimits","rxmap"}==set(named), (
        "curated module coverage was not reviewed: "+
        str(sorted(set(named).symmetric_difference(set(BLOCKERS)|{"rflimits","rxmap"}))))
    for m in portable:
        if m["id"] in ("rx_status","rx_survey","rflimits"):
            assert "uv21-v006" in m["allowed_targets"] and m["tx_required"] is False
    assert {"rx_status","rx_survey","rflimits"}<=set(portable_by_id)
    result=[]
    for slug,meta in named.items():
        src=meta["source_module"]
        item={"id":slug,"title":meta["title"],"source_module":src,
              "k6_catalog_status":meta.get("status"),"required_packs":meta.get("required_packs",[]),
              "expected_k6_api_level":meta.get("expected_api"),"uv21_physical_tested":False}
        if slug=="rflimits":
            item.update(uv21_state="portable-bounded-subset",
                        blocker=None,description="Shared original K6 RSSI/REG0C measurement kernel; UV-21 receives only at allowed band centers.",
                        target_module="rflimits",availability="unsigned-build-and-emulator-only")
        elif slug=="rxmap":
            item.update(uv21_state="shared-policy-subset",
                        blocker="full K6 RX MAP UI/calibration lifecycle and editable wide-map scan missing",
                        description="RX Survey already shares original K6 RX MAP bin acquisition; it is not the full RX Map app.",
                        target_module="rx_survey",availability="partial-implementation-only")
        else:
            reason,why=BLOCKERS[slug]
            item.update(uv21_state="needs-adapter",blocker=reason,
                        description=why,target_module=None,availability="not-available")
        item["evidence"]=source_evidence(src)
        result.append(item)
    independent=[]
    for p in sorted(K6_MODULES.glob("*.c")):
        ev=source_evidence(p.stem)
        independent.append({"id":p.stem,"catalog_ids":source_to_catalog.get(p.stem,[]),
                            **ev,"status":("curated-reviewed" if p.stem in source_to_catalog else
                                         "research-unreviewed"),
                            "native_uv21_loadable":False})
    for row in result:
        if not row["evidence"]["source"].startswith("c/k6/mod/"):
            raise ValueError("source provenance mismatch")
    uv=json.loads(TARGETS.read_text())["targets"]
    hardware=[t for t in uv if t["id"]=="uv21"]
    if len(hardware)!=1 or hardware[0]["module_abi"].split()[0]!="U2M":
        raise ValueError("UV-21 target registry changed")
    return {"schema":1,"target":"uv21-v006","evidence_level":"source-review-and-emulator",
            "physical_tested":False,
            "native_source_modules":[{"id":m["id"],"scope":"UV-21 original U2M diagnostic",
                                      "portable_from_k6":False,
                                      "physical_tested":False} for m in native],
            "portable_modules":[{"id":m["id"],"source":m["source"],
                                  "status":"unsigned-native-build-only",
                                  "physical_tested":False} for m in portable],
            "curated_modules":result,
            "k6_source_inventory":independent,
            "summary":{"curated_count":len(result),
                       "k6_source_count":len(independent),
                       "portable_native_build_count":len(portable),
                       "uv21_original_catalog_count":len(native),
                       "curated_bounded_port_count":sum(x["uv21_state"]=="portable-bounded-subset" for x in result),
                       "curated_shared_subset_count":sum(x["uv21_state"]=="shared-policy-subset" for x in result),
                       "curated_not_yet_count":sum(x["uv21_state"]=="needs-adapter" for x in result),
                       "unreviewed_research_sources":sum(x["status"]=="research-unreviewed" for x in independent)}}

def markdown(data):
    lines=["# UV-21 Flux module coverage — source inventory and real blockers","",
      "**Status:** source-reviewed and emulator-scoped. No radio modules installed, "
      "no physical UV-21 acceptance. A source compiling is not proof of RF/UI parity.","",
      "## Inventory","",
      "| Category | Count |", "|---|---:|"]
    for key,description in (("curated_count","K6 catalog/user-facing entries"),
                             ("k6_source_count","K6 module C source files (including experiments)"),
                             ("portable_native_build_count","Shared-source U2M/K6M build entries"),
                             ("uv21_original_catalog_count","UV-21 native diagnostic modules"),
                             ("curated_bounded_port_count","User-facing modules with a bounded shared port"),
                             ("curated_shared_subset_count","User-facing modules with only shared policy/subset"),
                             ("curated_not_yet_count","User-facing modules requiring additional services"),
                             ("unreviewed_research_sources","K6 research sources not in the user catalog")):
        lines.append(f"| {description} | {data['summary'][key]} |")
    lines+=["", "## Full curated K6 catalog","",
            "| Module | Current UV-21 state | Specific missing service or qualification |",
            "|---|---|---|"]
    for m in data["curated_modules"]:
        why=(m["description"] if m["blocker"] is None else m["description"])
        lines.append(f"| `{m['id']}` | {m['uv21_state']} | {why.replace('|','/')} |")
    lines+=["","## Native U2M diagnostics (not K6 feature-pack parity)",""]
    for m in data["native_source_modules"]:
        lines.append(f"- `{m['id']}` — UV-21-native reference diagnostic, "
                     "not a portable K6 userland module.")
    lines+=["", "## All K6 source files (conservative static evidence)","",
            "| Source | Curated entries | Risk evidence | Audit status |",
            "|---|---|---|---|"]
    for m in data["k6_source_inventory"]:
        lines.append("| `"+m["id"]+".c` | "+(", ".join(m["catalog_ids"]) or "—")+
                     " | "+(", ".join(m["risk_evidence"]) or "manual RF/API review needed")+
                     " | "+m["status"]+" |")
    lines+=["", "## Admission rules and immediate port work","",
            "1. No binary crosses K6M/ARMv6-M ↔ U2M/ARMv7E-M. "
            "Builds are unsigned and non-installable until target-native signing and physical gates.",
            "2. The U2M module API currently provides a shared RX telemetry/tuning prefix, "
            "not K6 screen/key, store, managed FSK, sample-stream, time or transmit services.",
            "3. GP0/DMA and direct GPIO/clock modules must never be sideloaded as-is. "
            "Their reusable algorithms can move into common source with a real UV-21 input adapter.",
            "4. Native firmware features (VFO, Designer colors) do not automatically "
            "provide matching module API callbacks.",
            "5. Next focus: priority 1 = complete portable RF Limits and RX Map/EXPLORE UI, "
            "priority 2 = game/display + input + speaker API, "
            "priority 3 = memory/UTC APIs, "
            "priority 4 = real audio/IF/FSK acquisition and Data; TX last with separate safety review.","",
            "Generated from `tools/flux_module_coverage.py` and the current manifests. "
            "Update the curated blocker dictionary whenever `config/flux-catalog.json` changes.",""]
    return "\n".join(lines).rstrip()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format",choices=("summary","json","markdown"),default="summary")
    parser.add_argument("--output",type=Path,help="optional report path (no radio access)")
    args=parser.parse_args()
    data=inventory()
    message=(json.dumps(data,indent=2,sort_keys=True) if args.format=="json" else
             markdown(data) if args.format=="markdown" else
             json.dumps(data["summary"],indent=2,sort_keys=True))
    if args.output:
        args.output.write_text(message+"\n")
    else:print(message)
if __name__=="__main__":
    main()
