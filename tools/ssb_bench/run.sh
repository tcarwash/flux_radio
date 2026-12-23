# run.sh 70|2m TABLES.h [DEFINE=...]: one scored transmission (see tx.py). Needs K6_PORT.
here=$(cd "$(dirname "$0")" && pwd); d=${SSB_OUT:-/tmp}
b=$1; T=$(realpath "$2"); shift 2; hz=446e6; G=19.7; [ "$b" = 2m ] && hz=144.25e6 && G=49
[ -f "$d/tones.wav" ] || python3 "$here/tones.py" "$d/tones.wav"
rm -f "$d/sc_$b.cf32"
RG=$G timeout 50 python3 "$here/tx.py" $hz "$d/tones.wav" "$d/sc_$b.cf32" UU_FAKE=1 SL_SECONDS_X10=135u "SL_TABLES=\"$T\"" "$@" 2>&1 | grep -E "rror" | tail -1
timeout 60 python3 "$here/score.py" "$d/sc_$b.cf32" "$b"
