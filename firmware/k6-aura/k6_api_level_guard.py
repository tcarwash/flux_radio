"""Guard the pinned Aura API27 ceiling against partial/doubled overlays.

Early API18–23 overlays run before the mode-registry and mailbox overlays.
On a reused generated checkout the newest conditional initializer may already
be present. Never rewrite it back to an older fixed ABI level.
"""

API27_PREFIX = (
    'if cfg!(k6_packet_mailbox) { 27 } '
    'else if cfg!(k6_mode_registry) { 26 } else '
)
API27_SUFFIX = (
    'if cfg!(all(k6_live_serial, feature = "spilib")) { 25 } '
    'else if cfg!(all(k6_config_fsk, not(k6_no_fsk_rx), feature = "fd6818b")) {24} '
    'else if cfg!(feature = "fd6818b") { 23 } else { 9 },'
)
API27_LEVEL = '    level: ' + API27_PREFIX + API27_SUFFIX


def _level_line(source: str) -> str | None:
    """Find exactly one module API initializer inside the real MOD_API table."""
    anchor = 'static MOD_API: ffi::K6Api = ffi::K6Api {'
    if source.count(anchor) != 1:
        return None
    start = source.index(anchor)
    end = source.find('\n};', start)
    if end < 0:
        return None
    lines = [line for line in source[start:end].splitlines()
             if line.startswith('    level: ')]
    return lines[0] if len(lines) == 1 else None


def has_pinned_api27_level(source: str) -> bool:
    """Accept only a complete, unique pinned API27 MOD_API initializer."""
    return _level_line(source) == API27_LEVEL


def normalize_repeated_api27_level(source: str) -> str:
    """Collapse only a known repeated API27+26 prefix; never change unknown ABI.

    The old mode-registry overlay prepended its selector even if the complete
    API27 selector was already installed. The following packet overlay then
    prepended API27 again. A reused checkout can therefore have a doubled,
    otherwise byte-exact API27+26 prefix. Preserve the rest of that line.
    """
    current = _level_line(source)
    if current is None or current == API27_LEVEL:
        return source
    head = '    level: '
    tail = current[len(head):]
    repeated = 0
    while tail.startswith(API27_PREFIX):
        repeated += 1
        tail = tail[len(API27_PREFIX):]
    if repeated < 2 or tail != API27_SUFFIX:
        return source
    if source.count(current) != 1:
        raise ValueError('duplicated API27 level initializer is ambiguous')
    return source.replace(current, API27_LEVEL, 1)
