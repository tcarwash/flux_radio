#!/usr/bin/env python3
"""Pilot-only offline search of TX-15Z two-tone RF phase-pulse candidates.

For each archived TX-15T/U raw RF capture, estimate timing, effective audio
rate, tone deviation, and RF phase response from pilots only. Score all 8x8
three-symbol tone-pair substitutions in slots 177..182 against the control
FM model, and report predicted post-pulse complex-RF phase displacement plus
the source audio-oscillator rejoin. This is design-data analysis only: no TX,
radio, serial, SDR-device, SPI, or firmware access.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from k6_tx15u_phase_steering_clock import estimate_pilot_effective_audio_rate
from k6_tx15t_rf_steering import (
    CONTROL_HEADER, GUARD_CONFIRM, class_mask, source_variants,
)
from k6_tx15s_rf_analyze import (
    TIME_ORIGIN, FS, acquire_source, find_edges, schedule_from_pilot,
)
from k6_tx15s_carrier_iq import (
    complex_downmix, continuous_audio_quadratures, pilot_tone_response,
    training_and_holdout_masks,
)


def candidate_ids(control_ids: np.ndarray, first_tone: int,
                  second_tone: int) -> np.ndarray:
    if not 0 <= first_tone < 8 or not 0 <= second_tone < 8:
        raise ValueError("tone indices must be in 0..7")
    ids = np.asarray(control_ids, dtype=np.uint8).copy()
    if len(ids) != 192 or ids[177:183].tolist() != [0,0,0,7,7,7]:
        raise ValueError("expected the frozen TX-15T control tail")
    ids[177:180] = first_tone
    ids[180:183] = second_tone
    if ids[183:186].tolist() != [0,0,0]:
        raise AssertionError("candidate must rejoin the control tone at slot 183")
    return ids


def _pilot_context(iq_path: Path, actual_variant: int) -> dict:
    if actual_variant not in (0,1):
        raise ValueError("actual variant must identify a frozen control or pulse recording")
    words, control_ids, old_pulse_ids = source_variants()
    freq = words / 10.32444
    z, discriminator = complex_downmix(iq_path)
    time = TIME_ORIGIN + np.arange(len(z)) / FS
    actual_ids = old_pulse_ids if actual_variant else control_ids
    acquisition = acquire_source(discriminator, actual_ids, freq)
    edges = find_edges(discriminator, actual_ids, freq, acquisition["start_hint_s"])
    _, _, schedule = schedule_from_pilot(edges)

    rate = estimate_pilot_effective_audio_rate(
        discriminator, control_ids, freq, schedule)
    corrected_freq = freq + rate["measured_effective_common_audio_rate_correction_hz"]
    deviation, response = pilot_tone_response(
        discriminator, control_ids, freq, schedule)

    train, _ = training_and_holdout_masks(time, schedule, abs(z))
    if int(train.sum()) < 2500:
        raise ValueError("insufficient pilot-only RF IQ training samples")
    observed_phase = np.unwrap(np.angle(z))
    a_cos, a_sin = continuous_audio_quadratures(
        time, schedule, control_ids, corrected_freq, deviation)
    dt = time - float(np.mean(time[train]))
    design = np.stack((np.ones(len(time)), dt, dt*dt, a_cos, a_sin), axis=1)
    coefficients = np.linalg.lstsq(design[train], observed_phase[train], rcond=None)[0]
    guard = class_mask(time, schedule, GUARD_CONFIRM, abs(z))
    if int(guard.sum()) < 120:
        raise ValueError("insufficient clean guard samples for predicted phase states")

    return dict(
        source_iq=str(iq_path),
        source_iq_sha256=hashlib.sha256(iq_path.read_bytes()).hexdigest(),
        actual_variant=actual_variant,
        pilot_audio_rate_correction_hz=float(
            rate["measured_effective_common_audio_rate_correction_hz"]),
        pilot_audio_phase_residual_rms_deg=rate["residual_pilot_phase_rms_deg"],
        pilot_deviation_hz_by_tone=response["fitted_deviations_hz_per_audio_tone"],
        pilot_iq_samples=int(train.sum()),
        guard_samples=int(guard.sum()),
        schedule=schedule,
        time=time,
        freq=corrected_freq,
        deviation=deviation,
        control_ids=control_ids,
        control_cos=a_cos,
        control_sin=a_sin,
        coefficients=coefficients,
        guard_mask=guard,
        pilot_only_fit=True,
        no_heldout_rf_phase_used_for_candidate_selection=True,
    )


def score_candidate(context: dict, first_tone: int, second_tone: int) -> dict:
    ids = candidate_ids(context["control_ids"], first_tone, second_tone)
    c_cos, c_sin = continuous_audio_quadratures(
        context["time"], context["schedule"], ids,
        context["freq"], context["deviation"])
    coef = context["coefficients"]
    phase_difference = (
        coef[3]*(c_cos-context["control_cos"]) +
        coef[4]*(c_sin-context["control_sin"]))
    predicted = float(np.rad2deg(np.angle(np.mean(
        np.exp(1j*phase_difference[context["guard_mask"]])))))
    delta_audio = 2*np.pi*sum(
        (context["freq"][ids[k]]-context["freq"][context["control_ids"][k]]) *
        (context["schedule"][k+1]-context["schedule"][k])
        for k in range(177,183))
    rejoin = float(np.rad2deg(np.angle(np.exp(1j*delta_audio))))
    return {"tone_pair": [first_tone, second_tone],
            "pilot_predicted_rf_phase_step_deg": predicted,
            "modeled_audio_oscillator_rejoin_deg": rejoin}


def search(iq_paths: list[Path], variants: list[int]) -> dict:
    if not iq_paths or len(iq_paths) != len(variants):
        raise ValueError("provide matching nonempty IQ and variant lists")
    contexts = [_pilot_context(path, variant)
                for path, variant in zip(iq_paths, variants)]
    candidates=[]
    for first in range(8):
        for second in range(8):
            per=[score_candidate(c,first,second) for c in contexts]
            vals=np.deg2rad([x["pilot_predicted_rf_phase_step_deg"] for x in per])
            resultant=float(abs(np.mean(np.exp(1j*vals))))
            circular_mean=float(np.rad2deg(np.angle(np.mean(np.exp(1j*vals)))))
            spread=float(np.rad2deg(np.sqrt(max(0.,-2*np.log(max(resultant,1e-12))))))
            candidates.append({
                "tone_pair":[first,second],
                "pilot_predicted_steps_by_capture_deg":[
                    x["pilot_predicted_rf_phase_step_deg"] for x in per],
                "pilot_circular_mean_step_deg":circular_mean,
                "pilot_circular_spread_deg":spread,
                "audio_rejoin_by_capture_deg":[
                    x["modeled_audio_oscillator_rejoin_deg"] for x in per],
                "maximum_absolute_audio_rejoin_deg":max(
                    abs(x["modeled_audio_oscillator_rejoin_deg"]) for x in per),
            })
    return {
        "study":"TX-15Z pilot-only two-tone phase-pulse candidate search",
        "offline_design_data_only":True,
        "physical_transmission_initiated":False,
        "control_header_sha256":hashlib.sha256(CONTROL_HEADER.read_bytes()).hexdigest(),
        "captures": [{k:v for k,v in c.items() if k not in {
            "schedule","time","freq","deviation","control_ids",
            "control_cos","control_sin","coefficients","guard_mask"}}
            for c in contexts],
        "candidate_definition":"three repetitions of tone i at slots 177-179, tone j at 180-182; same control pilots and rejoin tone from slot 183",
        "search_candidates":candidates,
        "limitations":[
            "All four captures are prior design data; candidate rankings are not independent validation.",
            "RF phase model coefficients and frequency response are fitted from each capture's pilot IQ only.",
            "The hypothetical phase step is conditional on the recorded pilot; there is no live closed-loop phase command.",
            "Tone phase rejoin is an ideal source-model calculation, not a direct internal-oscillator measurement.",
            "No spectral mask, calibrated EVM, repeater path or arbitrary RF-IQ capability is established.",
        ],
    }


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iq",action="append",type=Path,required=True,
                   help="archived raw IQ; repeat for each design capture")
    p.add_argument("--variant",action="append",type=int,choices=(0,1),required=True,
                   help="corresponding recorded program: 0 control, 1 original pulse")
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args(argv)
    if a.out.exists():p.error("refusing to overwrite analysis")
    r=search(a.iq,a.variant)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(r,indent=2)+"\n")
    print("pilot-only two-tone candidates:")
    for pair in ([0,7],[6,0],[3,0],[7,0],[1,2]):
        x=next(v for v in r["search_candidates"] if v["tone_pair"]==pair)
        print(pair,"phase",[round(v,1) for v in x["pilot_predicted_steps_by_capture_deg"]],
              "rejoin",[round(v,1) for v in x["audio_rejoin_by_capture_deg"]])
    print("saved",a.out)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
