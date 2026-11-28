# Shared compact UI formatter

Catalog ASCII-font builds reuse the existing out::fmt serial formatter for the audited settings, channel editor, number input, Designer, standby and FM text calls. The late overlay rewrites only known format strings and is reversed before upstream source-anchor patches. The original serial formatter is unchanged. TextBuf truncation continues to succeed; the adapter for dyn fmt::Write propagates the first error and validates UTF-8 fragments.

Reference four-pack, CE/Flux, with live serial, install and remote UI: 122,780 B at 0f5355d2; 120,200 B with the first complete formatter experiment; 120,184 B from a clean pinned generated checkout after narrowing the transforms. Headroom 2,696 B. RAM0 audit unchanged: arena 11,776 B, main stack 6,232 B, RAM0 free 356 B. No radio or Sotto changes. Host parity test extracts the actual inherited formatter from aura-pager.patch and compares core::fmt output and bounded buffer truncation over every u16 value, signed/unsigned extremes, strings, chars, and a failing writer. Targeted tests: 35 passed. Physical testing outstanding.

Branch intentionally separate from main during radio testing. Catalog size estimates on main remain valid for its older reference.

## About-screen rule

The sole generic line renderer call in the generated firmware drew the horizontal 128-pixel About divider. Use fill_solid with a 128x1 rectangle instead. The line-specific implementation disappears from linked symbols. Pixel parity on both halves of the 128px rule passes using the pinned graphics library. Additional clean-source standard four-pack 119,144 B (3,736 B free); repeated build 119,160 B; IQ specialty four-pack 119,348 B (3,532 B free). Standard RAM audit unchanged; specialty IQ arena 14,976 B, reserved stack 3,052 B. IQ still disables live module install. The latest 27-test regression run passed. No radio testing or local main merge.
