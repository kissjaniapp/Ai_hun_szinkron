"""Timing policy: preserve complete speech, borrow silence, avoid excessive speed."""
import math

def speech_window(start, end, next_start, total, rate=24000):
    """Return original end and available end in samples; reserve 80 ms before next speech."""
    natural = min(total, max(start, round(end * rate)))
    limit = total if next_start is None else min(total, max(natural, round((next_start - 0.08) * rate)))
    return natural, limit

def tempo_plan(length, original_slot, available_slot, preferred=1.25, maximum=1.65):
    """Return tempo and required output duration; never request truncation."""
    if not all(math.isfinite(x) for x in (length, original_slot, available_slot)) or length <= 0 or available_slot <= 0:
        raise ValueError("Érvénytelen beszédidő.")
    original_slot = max(0.001, original_slot)
    available_slot = max(original_slot, available_slot)
    if length <= original_slot:
        speed = 1.0
    elif length <= original_slot * preferred:
        speed = length / original_slot
    elif length <= available_slot:
        speed = 1.0
    else:
        speed = min(maximum, length / available_slot)
    return speed, length / speed

def equivalent_candidates(original, alternatives):
    """Reject empty/duplicate alternatives; model ranking is not proof of equivalence."""
    seen = {original.strip().casefold()}
    result = []
    for value in alternatives:
        value = value.strip()
        key = value.casefold()
        if value and key not in seen and len(value) < len(original):
            seen.add(key)
            result.append(value)
    return result
