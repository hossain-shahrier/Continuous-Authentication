"""Reject corrupt timing vectors only (not fast legitimate typing)."""

MAX_HOLD_US = 2_000_000
MAX_GAP_US = 2_000_000
MIN_TIMING_US = 1_000


def vector_is_valid(vector) -> bool:
    if len(vector) != 4:
        return False
    hold, flight, p2p, p2r = vector
    for v in (hold, flight, p2p, p2r):
        if v < 0:
            return False
        if v > 0 and v < MIN_TIMING_US:
            return False
    if hold > MAX_HOLD_US or flight > MAX_GAP_US or p2p > MAX_GAP_US or p2r > MAX_GAP_US:
        return False
    return True
