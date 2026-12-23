# sweep.sh 70|2m "KEY=VALUE KEY*FACTOR" ...: score one transmission for each changed table
here=$(cd "$(dirname "$0")" && pwd); d=${SSB_OUT:-/tmp}
b=$1; shift
for v in "$@"; do python3 "$here/var.py" "$b" "$d/var.h" $v && { echo -n "$b $v:  "; bash "$here/run.sh" "$b" "$d/var.h" | tail -1; }; done
