#!/usr/bin/env python3
"""Read-only TX-35 proposed pilot manifest lint. NEVER arms the radio.

This reports unresolved declared requirements for a human review.
Even a complete JSON document is not RF authorization or proof of truth.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path

FLAGS=(
    'independently_approved_issue_38_exclusive_lease',
    'reviewed_fixed_duration_transmit_manifest',
    'verified_50_ohm_dummy_load_and_coupler',
    'receiver_fixed_gain_and_agc_off_checked',
    'verified_rf_power_thermal_duty_budget',
    'lab_image_recovery_and_restore_verified',
    'live_tx_reg19_reg36_reg30_baseline_verified',
    'serial_loss_thermal_and_pa_watchdog_shutdown_reviewed',
    'sdr_absolute_sample_alignment_verified',
    'independent_operator_review_completed',
)
METRICS=('verified_total_attenuation_db',
         'measured_low_power_rf_output_watts',
         'receiver_max_input_dbm')


def evaluate(document: dict) -> dict:
    if not isinstance(document,dict) or document.get('schema')!=1:
        raise ValueError('TX35 schema 1 manifest required')
    if document.get('issue')!=38 or document.get('operating_frequency_hz')!=446000000:
        raise ValueError('wrong issue or frequency')
    stage=document.get('lab_guard',{})
    values={
        'compile_flag':'K6_PA_BIAS_BENCH=1',
        'expected_initial_tx_reg19':'0x1041',
        'down_step_reg19':'0x1040',
        'return_reg19':'0x1041',
        'pilot_slot':30,
        'max_host_tx_lease_ms':650,
        'stage_baseline_ms':75,
        'stage_down_ms':75,
        'stage_restore_ms':75,
        'abort_key_poll_interval_ms':2,
        'watchdog_required':True,
        'abort_on_reg_readback_mismatch':True,
        'no_retry_on_uncertain_run':True,
        'host_pa_off_before_final_reg_restore':True,
    }
    if not isinstance(stage,dict) or any(stage.get(k)!=v for k,v in values.items()):
        raise ValueError('fixed pilot plan or safety invariant changed')
    p=document.get('physical_prerequisites',{})
    if not isinstance(p,dict):raise ValueError('missing physical prerequisites')
    unresolved=[x for x in FLAGS if p.get(x) is not True]
    for key in METRICS:
        v=p.get(key)
        if type(v) not in (int,float) or not math.isfinite(v):
            unresolved.append(key)
    att=p.get('verified_total_attenuation_db')
    power=p.get('measured_low_power_rf_output_watts')
    max_rx=p.get('receiver_max_input_dbm')
    if isinstance(att,(int,float)) and isinstance(power,(int,float)) and isinstance(max_rx,(int,float)):
        if (att<=0 or att>120 or power<=0 or power>15 or max_rx>25 or max_rx<-90):
            unresolved.append('receiver_safety_numeric_constraints')
        elif 10*math.log10(power*1000)-att >= max_rx-6:
            unresolved.append('estimated_receiver_input_lacks_6dB_headroom')
    if document.get('physical_tx_authorized') is True:
        # Static document is never a credential. Only review can authorize.
        unresolved.append('static_manifest_cannot_grant_physical_tx_authorization')
    if document.get('auto_start_allowed') is not False:
        raise ValueError('TX35 autostart must be false')
    return {
        'kind':'TX35 offline manifest readiness, no RF command',
        'issue':38,
        'unresolved':unresolved,
        'paper_prerequisites_complete':not unresolved,
        'radio_keyup_authorized_by_this_tool':False,
        'source_declarations_not_independently_verified':True,
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest',type=Path)
    a=p.parse_args()
    try: result=evaluate(json.loads(a.manifest.read_text()))
    except (OSError,ValueError,TypeError) as exc:p.error(str(exc))
    print(json.dumps(result,indent=2))
    return 0 if result['paper_prerequisites_complete'] else 2


if __name__=='__main__':
    raise SystemExit(main())
