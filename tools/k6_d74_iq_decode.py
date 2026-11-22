#!/usr/bin/env python3
"""Offline, receive-only TH-D74 Bell 202/AX.25 IQ inspection.

Re-centers the saved RTL-SDR RF burst on its measured channel, filters
complex FM *before* phase discrimination, exports WAV, and attempts
CRC-verified AX.25 decoding. An HDLC flag by itself is not a decoded
APRS frame. No radio, SDR, network, or firmware access is performed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np
from scipy import signal
import soundfile as sf

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from modem import aprs, bell202_clock

AUDIO_FS = 32000
# Empirical APRS-bench assumption, NOT an independent SDR calibration.
# Radio nominal frequency remains the source of truth. Negative means
# its carrier appears 10 kHz LOWER than nominal in raw RTL-SDR IQ.
DEFAULT_SDR_OFFSET_HZ = -10000
FLAG = np.array([0, 1, 1, 1, 1, 1, 1, 0], dtype=np.int8)


def iq_from_u8(raw: np.ndarray) -> np.ndarray:
    """Unsigned interleaved I,Q at 127.5 center -> complex baseband."""
    if raw.dtype != np.uint8 or raw.ndim != 1 or len(raw) % 2:
        raise ValueError("Expected even-length, flat, interleaved uint8 IQ")
    return (raw[::2].astype(np.float32)-127.5 +
            1j*(raw[1::2].astype(np.float32)-127.5)).astype(np.complex64)


def estimate_offset(iq: np.ndarray, sample_rate: int,
                    expected_offset_hz: float) -> dict:
    """Find the strongest target-channel interval and its RF spectral center.

    This is a *relative* SDR tuning correction, not proof of the radio's
    actual transmit frequency or a calibrated frequency measurement.
    """
    span = max(8192, int(sample_rate // 8))
    if len(iq) < 3*span:
        raise ValueError("Need at least three 125-ms IQ windows")
    best = (-1e3, 0)
    for start in range(0, len(iq)-span+1, span):
        f, density = signal.welch(iq[start:start+span],
                                  fs=sample_rate, nperseg=8192,
                                  return_onesided=False)
        relative = np.abs(f - expected_offset_hz)
        target = relative < 25000
        bg = (relative > 35000) & (relative < 80000)
        if not np.any(target) or not np.any(bg):
            raise ValueError("Requested channel outside SDR spectrum")
        excess_db = 10*np.log10(max(float(np.mean(density[target])), 1e-12) /
                                max(float(np.median(density[bg])), 1e-12))
        if excess_db > best[0]:
            best = (float(excess_db),start)
    if best[0] < 4.5:
        raise ValueError(f"No trustworthy target-channel burst (maximum "
                         f"{best[0]:.1f} dB above local noise)")
    start = best[1]
    f, spec = signal.welch(iq[start:start+span], fs=sample_rate,
                           nperseg=min(65536,span),return_onesided=False)
    relative = np.abs(f-expected_offset_hz)
    target = relative < 23000
    bg = (relative > 35000) & (relative < 80000)
    floor = float(np.median(spec[bg]))
    wt = np.maximum(spec[target]-floor,0.0)
    if not np.sum(wt):
        raise ValueError("No above-noise target RF samples")
    tuned = float(np.dot(f[target],wt)/np.sum(wt))
    return dict(measured_offset_hz=round(tuned,1),
                expected_offset_hz=expected_offset_hz,
                correction_hz=round(tuned-expected_offset_hz,1),
                peak_relative_channel_db=round(best[0],2),
                best_window_start_s=round(start/sample_rate,4))


def identify_rf_bursts(iq: np.ndarray, sample_rate: int,
                       expected_offset_hz: float, threshold_db: float=5.0) -> list[dict]:
    """Locate *independent* RF-energy events near the assumed APRS channel.

    An RF event is not necessarily an APRS transmission. Require at least
    two adjacent 125-ms windows with elevated channel energy to reject
    isolated spikes. Use an out-of-channel PSD floor, not a fixed ADC
    threshold, so different tuner gains remain comparable.
    """
    win = max(8192, sample_rate//8)
    if len(iq) < 2*win:
        return []
    f = np.fft.fftfreq(8192, 1/sample_rate)
    distance=np.abs(f-expected_offset_hz)
    target=distance<15000
    background=(distance>32000)&(distance<65000)
    if not np.any(target) or not np.any(background):
        raise ValueError("Expected RF channel falls outside FFT spectrum")
    contrast=[]
    for start in range(0,len(iq)-win+1,win):
        _f,px=signal.welch(iq[start:start+win],fs=sample_rate,
                           nperseg=8192,return_onesided=False)
        noise=max(float(np.median(px[background])),1e-15)
        ratio=max(float(np.mean(px[target]))/noise,1e-12)
        contrast.append(10*np.log10(ratio))
    active=np.asarray(contrast)>=threshold_db
    # Bridge a single weak 125-ms interval within a multiwindow burst.
    for i in range(1,len(active)-1):
        if active[i-1] and active[i+1]:
            active[i]=True
    groups=[]
    i=0
    while i<len(active):
        if not active[i]:
            i+=1
            continue
        j=i+1
        while j<len(active) and active[j]:
            j+=1
        if j-i>=2:
            region=iq[i*win:min(j*win,len(iq))]
            # Same digitizer as RTL-SDR recordings: each axis is a
            # centered unsigned 8-bit integer in single-count units.
            spread=float(np.sqrt(np.mean(np.abs(region)**2)/2))
            groups.append(dict(start_s=round(i*win/sample_rate,4),
                               end_s=round(j*win/sample_rate,4),
                               duration_s=round((j-i)*win/sample_rate,4),
                               peak_channel_db=round(float(max(contrast[i:j])),2),
                               iq_rms_counts_per_axis=round(spread,3)))
        i=j
    return groups


def fm_audio(iq: np.ndarray, sample_rate: int,
             measured_offset_hz: float, lowpass_hz: float=5000.) -> np.ndarray:
    """Complex channel filter -> FM discriminator -> AF bandpass."""
    if sample_rate % AUDIO_FS:
        raise ValueError("Sample rate must be an integer multiple of 32 kHz")
    if not 3200 <= lowpass_hz <= 10000:
        raise ValueError("Complex FM lowpass must be 3200..10000 Hz")
    # Use double-precision oscillator phase to avoid precision loss over
    # several million samples; cast to complex64 before decimation.
    phase = np.remainder((-measured_offset_hz/sample_rate) *
                         np.arange(len(iq),dtype=np.float64),1.0)
    oscillator = np.exp(2j*np.pi*phase).astype(np.complex64)
    shifted = iq*oscillator
    del oscillator,phase
    bb = signal.resample_poly(shifted,1,sample_rate//AUDIO_FS,
                              window=("kaiser",8.6))
    del shifted
    sos = signal.butter(5,lowpass_hz,fs=AUDIO_FS,output="sos")
    bb = signal.sosfiltfilt(sos,bb)
    fm = np.angle(bb[1:]*np.conj(bb[:-1]))*(AUDIO_FS/(2*np.pi))
    audio = signal.sosfiltfilt(
        signal.butter(4,[250,2900],btype="bandpass",
                      fs=AUDIO_FS,output="sos"),fm)
    return np.asarray(audio,dtype=np.float32)


def find_flag_and_frames(audio: np.ndarray, fs: int=AUDIO_FS) -> dict:
    """Independent noncoherent Bell 202 tone hunt across bit-clock phases.

    Output frames are accepted only with AX.25 FCS verification by
    modem.aprs.hdlc_frames(). Flag counts are diagnostic, not frames.
    """
    t = np.arange(len(audio),dtype=np.float64)/fs
    samples = max(8,int(round(fs/1200)))
    corr=[]
    for hz in (1200.0,2200.0):
        z = audio*np.exp(-2j*np.pi*hz*t)
        envelope = signal.fftconvolve(
            z,np.ones(samples)/samples,mode="same")
        corr.append(np.abs(envelope)**2)
    soft=(corr[0]-corr[1])/(corr[0]+corr[1]+1e-12)
    best=(0,1200,0)
    got={}
    for baud in (1195,1198,1200,1202,1205):
        per=fs/baud
        for phase in range(int(np.ceil(per))):
            idx=(phase+np.arange(int((len(audio)-phase)/per))*per).astype(int)
            tone=(soft[idx]>0).astype(np.int8)
            line=(tone[1:]==tone[:-1]).astype(np.int8)
            if len(line)<8:continue
            flags = int(np.sum(np.all(
                np.lib.stride_tricks.sliding_window_view(line,8)==FLAG,
                axis=1)))
            if flags>best[0]:best=(flags,baud,phase)
            if flags<2:continue
            # Retain the actual bounded frame span, not just the bytes.
            # Start/end are relative to this input audio window; callers
            # decoding individual RF bursts must add that window's offset.
            for first, last, valid, f in aprs.hdlc_spans(tone):
                if valid:
                    got.setdefault(f, dict(
                        baud=baud, phase=phase,
                        start_s=round((phase+first*per)/fs, 3),
                        end_s=round((phase+last*per)/fs, 3)))
    return dict(max_flag_count=best[0],
                best_flag_baud=best[1],best_flag_phase_samples=best[2],
                frames=[dict(ax25=aprs.describe(f),hex=f.hex(),
                             length_bytes=len(f),decoder="symbol-clock-sweep",
                             **param)
                        for f,param in got.items()])


def decode_iq(raw: np.ndarray, fs: int, center_hz: int, aprs_hz: int,
              lowpass_hz: float=5000.,
              sdr_offset_hz: int=DEFAULT_SDR_OFFSET_HZ) -> tuple[np.ndarray,dict]:
    if abs(sdr_offset_hz)>30000:
        raise ValueError("SDR offset assumption must be within +/-30000 Hz")
    iq=iq_from_u8(raw)
    # Frequency search remains centered on the EXPECTED RAW IQ location,
    # and each burst can be fine-centered by the actual measured RF.
    expected_raw_offset=aprs_hz-center_hz+sdr_offset_hz
    tune=estimate_offset(iq,fs,expected_raw_offset)
    bursts=identify_rf_bursts(iq,fs,expected_raw_offset)
    audio=fm_audio(iq,fs,tune["measured_offset_hz"],lowpass_hz)
    # Other flat/de-emphasis paths reflect prior receiver bench models.
    direct=aprs.decode_any(audio,AUDIO_FS,deemph=(.8,.9,.95,.98))
    hunted=find_flag_and_frames(audio,AUDIO_FS)
    got={str(f["hex"]):f for f in hunted["frames"]}
    for time_s,frame in direct:
        got[frame.hex()]=dict(ax25=aprs.describe(frame),hex=frame.hex(),
                              length_bytes=len(frame),end_s=round(time_s,3),
                              decoder="PLL")
    # Analyze each RF burst with a separately initialized symbol clock.
    # This helps spot (but never assumes) repeats in the same capture.
    for burst_id,burst in enumerate(bursts,1):
        begin=max(0,int((burst["start_s"]-.125)*AUDIO_FS))
        end=min(len(audio),int((burst["end_s"]+.125)*AUDIO_FS))
        segment=audio[begin:end]
        local=find_flag_and_frames(segment,AUDIO_FS)
        local_frames={}
        adaptive=bell202_clock.decode(segment,AUDIO_FS)
        for hit in adaptive["frames"]:
            frame=hit["frame"]
            absolute=dict(ax25=aprs.describe(frame),hex=frame.hex(),
                length_bytes=len(frame),decoder="adaptive-clock",
                acquisition_baud=hit["acquisition_baud"],
                final_clock_baud=hit["final_clock_baud"],
                start_s=round(begin/AUDIO_FS+hit["start_s"],3),
                end_s=round(begin/AUDIO_FS+hit["end_s"],3))
            local_frames[frame.hex()]=absolute
            got.setdefault(frame.hex(),dict(**absolute,burst_id=burst_id))
        for match in local["frames"]:
            # The burst-local decoder's timestamps are relative to its
            # sliced audio; publish capture-global times instead.
            absolute=dict(match,
                          start_s=round(begin/AUDIO_FS+match["start_s"],3),
                          end_s=round(begin/AUDIO_FS+match["end_s"],3))
            local_frames[match["hex"]]=absolute
            got.setdefault(match["hex"],dict(**absolute,burst_id=burst_id))
        for t,frame in aprs.decode_any(segment,AUDIO_FS,deemph=(.8,.9,.95,.98)):
            local_frames[frame.hex()]=dict(ax25=aprs.describe(frame),
                                           hex=frame.hex(),
                                           length_bytes=len(frame),
                                           end_s=round(begin/AUDIO_FS+t,3),
                                           decoder="PLL")
            got.setdefault(frame.hex(),dict(**local_frames[frame.hex()],
                                            burst_id=burst_id))
        burst["adaptive_acquisition_flags"]=adaptive["max_acquisition_flags"]
        burst["max_hdlc_flags"]=local["max_flag_count"]
        burst["best_flag_baud"]=local["best_flag_baud"]
        burst["crc_valid_ax25_frames"]=len(local_frames)
    frames=list(got.values())
    result=dict(receive_only=True,sample_rate_hz=fs,
                center_hz=center_hz,configured_target_hz=aprs_hz,
                # The first value is the uncorrected number the SDR reports;
                # the second is corrected under the operator's assumption.
                uncorrected_apparent_rf_hz=round(center_hz+tune["measured_offset_hz"],1),
                estimated_rf_hz=round(center_hz+tune["measured_offset_hz"]-sdr_offset_hz,1),
                sdr_offset_hz_assumed=sdr_offset_hz,
                **tune,
                frequency_channel_mismatch=abs(tune["correction_hz"])>=5000,
                frequency_note=("Residual frequency mismatch >5 kHz even after "
                                "applying the assumed RTL-SDR offset. Check source "
                                "and SDR independently if attribution is important."
                                if abs(tune["correction_hz"])>=5000 else
                                "Carrier aligned with radio's nominal channel "
                                "after applying a working, uncalibrated RTL-SDR "
                                "frequency assumption. Not independent proof "
                                "of transmitter identity or SDR calibration."),
                audio_sample_rate_hz=AUDIO_FS,
                complex_lowpass_hz=lowpass_hz,
                rf_burst_count=len(bursts),rf_bursts=bursts,
                max_hdlc_flags=hunted["max_flag_count"],
                best_flag_baud=hunted["best_flag_baud"],
                best_flag_phase_samples=hunted["best_flag_phase_samples"],
                crc_valid_ax25_frames=len(frames),frames=frames,
                note="The assumed SDR offset is operator-selected, not an "
                     "independent calibration. HDLC flags alone are NOT "
                     "an AX.25 decode. Burst counts represent RF energy, "
                     "not identified stations or digipeaters. Frames must "
                     "pass CRC-16/X.25.")
    return audio,result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iq",required=True,type=Path,
                        help="RTL-SDR interleaved uint8 .npy capture")
    parser.add_argument("--meta",type=Path,
                        help="Capture metadata .json (default: IQ stem .json)")
    parser.add_argument("--out-prefix",type=Path,required=True)
    parser.add_argument("--complex-lowpass-hz",type=float,default=5000.)
    parser.add_argument("--sdr-offset-hz",type=int,default=None,
                        help="Override assumed raw SDR offset in Hz; default -10000 "
                             "unless capture metadata specifies another value; 0 disables")
    args=parser.parse_args(argv)
    metadata=json.loads((args.meta or args.iq.with_suffix(".json")).read_text())
    out_wav=Path(str(args.out_prefix)+".wav")
    out_json=Path(str(args.out_prefix)+".json")
    if out_wav.exists() or out_json.exists():
        parser.error("refusing to overwrite an existing decode result")
    raw=np.load(args.iq,mmap_mode="r")
    assumed_offset=(args.sdr_offset_hz if args.sdr_offset_hz is not None else
                    int(metadata.get("sdr_offset_hz_assumed",DEFAULT_SDR_OFFSET_HZ)))
    audio,result=decode_iq(
        raw,int(metadata["sample_rate_hz"]),int(metadata["center_hz"]),
        int(metadata["aprs_hz"]),args.complex_lowpass_hz,
        sdr_offset_hz=assumed_offset)
    args.out_prefix.parent.mkdir(parents=True,exist_ok=True)
    peak=max(float(np.max(np.abs(audio))),1.0)
    sf.write(out_wav,audio/peak,AUDIO_FS,subtype="FLOAT")
    out_json.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
    if not result["frames"]:
        print("No CRC-valid AX.25 frames; saved cleaned audio for further "
              "analysis. No over-the-air callsign can be assigned.",file=sys.stderr)


if __name__=="__main__":
    main()
