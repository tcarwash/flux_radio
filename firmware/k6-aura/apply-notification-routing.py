#!/usr/bin/env python3
"""Install Flux facility/severity notification output routing into Aura host.

One C queue, metadata-only received-frame notices, compact serial event IDs,
and existing TIM17 PWM owner. No second queue, module API, SPI write or TX.
Fail closed on reused/partial generated Aura checkouts.
"""
from pathlib import Path
import sys

SERIAL_ANCHOR = '''        #[cfg(any(not(feature = "lean"), k6_lean_txdog))]
        hal::txdog::poll();'''
SERIAL_BODY = '''        // K6_NOTIFICATION_ROUTER_SERIAL_BEGIN: C router chooses IDs only.
        // No untrusted packet text and no serial-driven Inbox user actions.
        #[cfg(k6_native_inbox)]
        if shared_probe_ready && due.every_100ms {
            unsafe extern "C" { fn k6_shared_notify_serial_take() -> u32; }
            let event = unsafe { k6_shared_notify_serial_take() };
            if event != 0 {
                rl!("NOTIFY facility={} level={} code={}",
                     (event >> 24) & 255, (event >> 16) & 255,
                     event & 65535);
            }
        }
'''
# The original routing patch used dln!, which is removed by rustc in a
# release firmware. Upgrade ONLY the exact known debug-only block on reused
# Aura checkouts: user-visible notification serial events require rl!.
LEGACY_SERIAL_BODY=SERIAL_BODY.replace('rl!("NOTIFY facility=', 'dln!(dbg, "NOTIFY facility=')
RX_ANCHOR = '''        bus.rx_count += 1;
        0
    }
}

unsafe extern "C" fn mod_mode_info'''
RX_BODY = '''        bus.rx_count += 1;
        // K6_NOTIFICATION_ROUTER_RX_BEGIN: accepted provider frame only.
        // Never interpret payload as text, callsign, reason or instruction.
        #[cfg(k6_shared_resident)]
        if mode_id != 0 && mode_id != 0xffff {
            unsafe extern "C" {
                fn k6_shared_notice_radio_frame_payload(mode_id: u16, generation: u32, frame: *const u8, len: u32) -> i32;
                #[cfg(k6_native_inbox)]
                fn k6_inbox_record_rx_freq(hz: u32);
            }
            if unsafe {
                k6_shared_notice_radio_frame_payload(mode_id, bus.rx[slot].generation, bytes, len as u32)
            } == 0 {
                #[cfg(k6_native_inbox)]
                unsafe {
                    let c = &*core::ptr::addr_of!(MOD_CTX);
                    if !c.app.is_null() {
                        let app = &*c.app;
                        k6_inbox_record_rx_freq(app.sides[app.master].rx_freq_hz);
                    }
                }
            }
        }
        0
    }
}

unsafe extern "C" fn mod_mode_info'''

def install(file,old,new):
    s=file.read_text()
    if s.count(new)==1: return False
    legacy=LEGACY_SERIAL_BODY+SERIAL_ANCHOR if file.name=="main.rs" else None
    if legacy and s.count(legacy)==1:
        file.write_text(s.replace(legacy,new,1))
        return True
    if s.count(new)>1 or s.count(old)!=1 or "K6_NOTIFICATION_ROUTER_SERIAL_BEGIN" in s:
        raise ValueError(f"Notification routing anchor mismatch: {file}")
    file.write_text(s.replace(old,new,1))
    return True

def apply(root):
    if root.name != "aura-fd6818b-port" or root.parent.name != "build":
        raise ValueError("Refusing non-generated Aura checkout")
    main=root/"src/main.rs"
    pager=root/"src/app/pager.rs"
    if "K6_NATIVE_INBOX_RESIDENT_BEGIN" not in main.read_text():
        raise ValueError("Notification routing requires native Inbox")
    if "fn mod_mb_publish_rx(" not in pager.read_text():
        raise ValueError("Notification routing requires API27 mailbox")
    install(main,SERIAL_ANCHOR,SERIAL_BODY+SERIAL_ANCHOR)
    install(pager,RX_ANCHOR,RX_BODY)
    print("Installed notification serial event routing and accepted-RX metadata")

if __name__=="__main__":
    if len(sys.argv)!=2:raise SystemExit("usage: apply-notification-routing.py GENERATED_AURA_DIR")
    apply(Path(sys.argv[1]))
