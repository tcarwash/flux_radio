# K6 Inbox and Scan coexistence — 2026-12-09

Recovered the historical packet/notification/standby C sources, native Inbox,
mode registry and API27 mailbox/loopback dispatcher, one C-owned resident,
themed and stock VFO unread badge, and TIM17 PB7 AF2 hardware PWM. Restored
as an opt-in integration/link profile, not a change to standard pack defaults.
API34 now supports the actual 26/27 prefix when Inbox is present, and keeps
28–31 fail-closed; without Inbox, 26–31 remain refused. Rust compile-time
checks pin the API offsets and packet prefix. C signed loader tests check
both profiles. The older provider handoff remains LOOPBACK-EMU only, not
qualified on-air arbitrary-provider dispatch. Snapshot/storage codecs are
recovered source, not a new automatically persisted Inbox.

TIM17 retains the proven 1 kHz PWM carrier with the four-second 20% peak
breathing envelope. Its adapter refuses a foreign enabled timer, relinquishes
PB7 and TIM17 before native module execution, and resumes in idle after return.
IQ refuses a busy timer and restores its own RCC state. No new interrupt or
DMA owner is introduced by the LED. The remote UI refuses local-only Inbox
ACK/dismiss gestures both at enqueue and at dispatch. Only one virtual event
can be queued ahead of physical inputs; origin is retained until pop. Old
known generated queue code migrates exactly; unexpected partial source fails.

## Link evidence

Same isolated worktree and optimized four-pack as previous size profile:
`/storage5/dev/flux-scan-link-lab.5QDxOO`. Add `K6_NATIVE_INBOX=1` and
`K6_INBOX_TIM17_PWM=1` to that profile; the integration builder selects
mode registry/mailbox, shared resident, local Inbox and LED adapter together.
Initial link 138,920 B; guarded link with event-origin check and layout asserts
138,968 B (before the final source-overlay-only migration check). Four-pack
without Inbox/mailbox/PWM was 132,972 B. Combined incremental cost is 5,996 B,
not isolated PWM cost. Physical limit 122,880, release ceiling 122,368:
16,088 B physical deficit, 16,600 B release deficit. The gate refused the
image. Static RAM audit passes: arena 11,776 B, RAM0 free 276 B, reserved main
stack 5,300 B. llvm-nm finds exactly one 976 B K6_SHARED_RESIDENT and no second
K6MB_BUS object. Logs `/tmp/flux-fourpack-inbox-scan-link.log` and
`/tmp/flux-fourpack-inbox-guarded.log`. 81 focused tests passed, including
source overlay replay/migration and C policy/regressions. Not a complete
firmware emulator or physical RF/LED validation; queue origin is source-tested,
not hardware-tested. Existing pack output untouched. No radio access.

## Remaining

The recovered features increase rather than decrease the flash gap. Structural
placement/size work is necessary. The existing standard four-pack and its
catalog must remain preserved; no release or UV-21 admission. The pure C
notification/standby policy is suitable for later shared-source extraction
without changing its ABI, but remains under the historical K6 include paths
for this recovery. API28–31 optional services still require separate work.
