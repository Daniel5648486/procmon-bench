"""Draw pre-registered, clock-aligned fault onsets independently by background."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256


@dataclass(frozen=True)
class Injection:
    background: str
    fault: str
    onset_row: int


def _index(seed, background, width):
    # Rejection sampling avoids modulo bias and does not depend on Python's RNG version.
    limit = (1 << 256) - (1 << 256) % width
    counter = 0
    while True:
        token = f"procmon-onset-v1:{seed}:{len(background)}:{background}:{counter}"
        r = int.from_bytes(sha256(token.encode("utf-8")).digest(), "big")
        if r < limit:
            return r % width
        counter += 1


def schedule(backgrounds, faults, *, seed, first_row, last_row, horizon_rows, late_end_rows):
    """Use one onset per background so fault/control comparisons stay paired."""
    backgrounds, faults = tuple(backgrounds), tuple(faults)
    for items in (backgrounds, faults):
        if not items or any(not isinstance(x, str) or not x.strip() for x in items) or len(set(items)) != len(items):
            raise ValueError("backgrounds and faults require unique nonempty IDs")
    if (not all(type(i) is int for i in (seed, first_row, last_row, horizon_rows, late_end_rows))
            or not 0 <= first_row <= last_row or not 0 < late_end_rows
            or last_row + late_end_rows >= horizon_rows or horizon_rows >= (1 << 63)):
        raise ValueError("integer schedule bounds must leave room for the complete late window")
    width = last_row-first_row+1
    return tuple(Injection(bg, fault, first_row + _index(seed, bg, width))
                 for bg in sorted(backgrounds) for fault in sorted(faults))


def simulate(injections, simulator: Callable, *, normal_token=None):
    """Run the supplied simulator and verify bit-identical pre-onset prefixes.

    simulator(background, fault, onset_row) returns ordered finite telemetry.
    Normal calls receive normal_token and onset_row=None.
    """
    import numpy as np

    normal = {}
    faults = {}
    for plan in injections:
        if plan.background not in normal:
            normal[plan.background] = np.asarray(simulator(plan.background, normal_token, None)).copy()
        ref = normal[plan.background]
        got = np.asarray(simulator(plan.background, plan.fault, plan.onset_row)).copy()
        key = (plan.background, plan.fault)
        if (ref.ndim != 2 or got.ndim != 2 or ref.shape[1] != got.shape[1]
                or not np.isfinite(ref).all() or not np.isfinite(got).all()
                or not 0 <= plan.onset_row < min(len(ref), len(got)) or key in faults):
            raise ValueError("malformed simulator output, early termination, or duplicate injection")
        a, b = ref[:plan.onset_row], got[:plan.onset_row]
        if a.dtype != b.dtype or a.tobytes() != b.tobytes():
            raise ValueError("fault and normal pre-onset prefixes differ")
        faults[key] = got
    return normal, faults
