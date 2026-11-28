cd /storage5/dev/flux-gp0-popcount-air-20261127

RUN="/tmp/flux-fm-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$RUN"

capture() {
    local name="$1"
    local gain="$2"
    local pid i

    read -rp "Configure $name, then press Enter to arm: "

    python3 tools/k6_sotto_sdr_capture.py \
        --out "$RUN/$name.cf32" \
        --ready "$RUN/$name.ready" \
        --seconds 20 \
        --freq-hz 443500000 \
        --gain "$gain" \
        > "$RUN/$name.log" 2>&1 &

    pid=$!

    for ((i=0; i<100; i++)); do
        [[ -f "$RUN/$name.ready" ]] && break
        if ! kill -0 "$pid" 2>/dev/null; then
            cat "$RUN/$name.log"
            wait "$pid"
            return 1
        fi
        sleep 0.1
    done

    if [[ ! -f "$RUN/$name.ready" ]]; then
        echo "SDR did not become ready"
        wait "$pid"
        return 1
    fi

    printf '\a\n*** SDR READY: %s ***\n' "$name"
    echo "TX test: transmit NOW for 10 seconds, then release."
    echo "Idle test: leave PTT released."

    wait "$pid" || {
        cat "$RUN/$name.log"
        return 1
    }

    echo "Saved: $RUN/$name.cf32"
}
