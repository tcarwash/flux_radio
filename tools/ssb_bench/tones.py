# tones.py OUT.wav: the 12.5 s test signal score.py looks for: seven tones, two, one, silence, seven tones loud, then
# 11 dB lower, silence
import sys, numpy as np
from scipy.io import wavfile
R = 48000
MT = [410, 590, 870, 1150, 1520, 1930, 2340]


def tones(freqs, phases, amp, seconds):
    t = np.arange(round(seconds * R)) / R
    return amp * sum(np.cos(2 * np.pi * f * t + np.pi * p) for f, p in zip(freqs, phases))


# the phases keep the seven tones' peak at 0.7
x = np.concatenate([
    tones(MT, [.523, -.6, -.212, -.604, .123, .346, -.845], .1125, 2),
    tones([700, 1900], [.318, .599], .25, 2), tones([1000], [-.445], .5, 2), np.zeros(R * 3 // 2),
    tones(MT, [-.994, .576, .159, -.924, .106, .407, -.232], .1271, 2),
    tones(MT, [.306, -.093, .024, 1., .061, .47, -.54], .0373, 2), np.zeros(R)])
wavfile.write(sys.argv[1], R, np.round(x * 32767).astype(np.int16))
