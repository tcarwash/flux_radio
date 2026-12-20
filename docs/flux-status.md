# Flux Radio Status

Updated: 2026-12-19 20:25 PT
Repo: /storage5/dev/ag7su-blowfang (tyler-ldesktop)
Primary checkout: claude/project-thread-qfu3h3 (clean)
Main ref at commit: 0e60528f (prior status doc: c25405d3)

## Done
- SURF accelerating UP/DOWN hold on main (0e60528f); log scale in main; SURF IQ dropped.
- UV-21 port (claude/project-thread-9sl9lc) merged into main; blowfang-uv21-reference-20261208 stays pinned.
- Module API v1 and level 33 key identity on claude/project-thread-qfu3h3 (pushed).
- Per-module storage design in docs/flux-v1-level-map.md (KUL2 ids 32-63, 1 KiB each).
- Bench K6 runs level-33 build.

## In Flight
- Level 34 storage patch and host test.
- Flash reduction on claude/project-thread-i05vfe (122,344 B -> 120,252 B, 2,628 B free).

## Blocked
- Key probe returns -103 (bad tag); keyed build path needed.

## Decisions
1. Merged claude/project-thread-9sl9lc into main.
2. Back up flux-live-default Catalog edits; prune 35 worktrees and 121 local branches.
3. Merge claude/project-thread-i05vfe after host test comparison.

## Next
- Virtual keys, sound, themed screen, inbox_post, SURF and POCSAG pilots.
