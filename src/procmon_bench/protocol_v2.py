"""Confirmed start counts, observed active time, fault coverage, and paired inference."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import inf, isfinite, nextafter
from random import Random
from statistics import mean


@dataclass(frozen=True)
class AlarmPoint:
    time: float
    active: bool
    start: bool


@dataclass(frozen=True)
class Burden:
    eligible: int
    starts: int
    active: int
    observable_time: float
    active_time: float
    longest_episode: int
    units: int
    units_reviewed: int

    @property
    def elapsed_fraction(self):
        return self.active_time / self.observable_time if self.observable_time else None

    @property
    def endpoint_fraction(self):
        return self.active / self.eligible if self.eligible else None

    @property
    def review_fraction(self):
        return self.units_reviewed / self.units if self.units else None


@dataclass(frozen=True)
class OperatingPoint:
    threshold: float
    confirmation: int
    burden: Burden
    exact_start_budget: bool


def _validate(segments, consecutive):
    if type(consecutive) is not int or consecutive < 1:
        raise ValueError("confirmation must be a positive integer")
    material = tuple(tuple(s) for s in segments)
    last = -inf
    for segment in material:
        for time, score in segment:
            if not isfinite(time) or not isfinite(score) or time <= last:
                raise ValueError("scores and times must be finite and time must strictly increase")
            last = time
    return material


def _alarms(segments, threshold, consecutive):
    if not isfinite(threshold):
        raise ValueError("a finite frozen threshold is required")
    for segment in segments:
        def confirm(points):
            streak = 0
            for time, score in points:
                streak = streak + 1 if score > threshold else 0
                yield AlarmPoint(time, streak >= consecutive, streak == consecutive)
        yield tuple(confirm(segment))


def measure(units, threshold, consecutive=2):
    """Count one review per eligible unit. Do not include terminal or gap intervals."""
    eligible = starts = active = longest = scored = reviewed = 0
    active_time = observable_time = 0.
    for segments in units:
        tracks = tuple(_alarms(_validate(segments, consecutive), threshold, consecutive))
        reviewed += any(p.start for track in tracks for p in track)
        scored += any(tracks)
        for track in tracks:
            streak = 0
            for point in track:
                eligible += 1
                starts += point.start
                active += point.active
                streak = streak + 1 if point.active else 0
                longest = max(longest, streak)
            for a, b in zip(track, track[1:]):
                dt = b.time - a.time
                observable_time += dt
                active_time += dt * a.active
    return Burden(eligible, starts, active, observable_time, active_time, longest, scored, reviewed)


def fault_coverage(segments, threshold, onset, *, early, late, consecutive=2):
    """Assess new starts and coverage in an independently labeled fault run.

    Windows are half-open in the supplied clock. A late window is complete only
    when a single observable segment reaches both bounds. An incomplete window
    has None coverage, plus a separate zero-imputed sensitivity value.
    """
    if (not all(map(isfinite, (onset, early, *late))) or not 0 < early <= late[0] < late[1]):
        raise ValueError("invalid onset or non ordered fault windows")
    data = _validate(segments, consecutive)
    confirmed = tuple(_alarms(data, threshold, consecutive))
    stop_early, left, right = onset + early, onset + late[0], onset + late[1]
    starts = [p.time for s in confirmed for p in s if p.start and onset <= p.time < stop_early]
    window = next((s for s in confirmed if s and s[0].time <= left and s[-1].time >= right), ())
    points = [p for p in window if left <= p.time < right]
    intervals = [(a.active, max(0., min(b.time, right) - max(a.time, left)))
                 for a, b in zip(window, window[1:])]
    active_time = sum(duration for active, duration in intervals if active)
    return dict(early_new_notice=bool(starts), early_delay=min(starts)-onset if starts else None,
                late_complete=bool(window), late_endpoints=len(points), late_active=sum(p.active for p in points),
                late_endpoint_fraction=sum(p.active for p in points)/len(points) if points else None,
                late_elapsed_fraction=active_time/(right-left) if window else None,
                late_elapsed_if_incomplete_zero=active_time/(right-left) if window else 0.)


def _sweep(units, k):
    # At each t subtract the occupancy ending at t and change start interval membership.
    event = defaultdict(lambda: [0, 0, 0., 0])
    starts = active = reviewed = 0
    active_time = 0.
    for unit in units:
        peaks = []
        for segment in unit:
            scores = [s for _, s in segment]
            for score in scores:
                event[score]
            if len(scores) < k:
                continue
            starts += 1
            peak = -inf
            for i in range(k-1, len(scores)):
                high = min(scores[i-k+1:i+1])
                peak = max(peak, high)
                dt = segment[i+1][0] - segment[i][0] if i+1 < len(scores) else 0.
                active += 1
                active_time += dt
                event[high][1] -= 1
                event[high][2] -= dt
                if i == k-1:
                    event[high][0] -= 1
                elif scores[i-k] < high:
                    event[scores[i-k]][0] += 1
                    event[high][0] -= 1
            peaks.append(peak)
        if peaks:
            reviewed += 1
            event[max(peaks)][3] -= 1
    if not event:
        yield 0., 0, 0, 0., 0
        return
    below = nextafter(min(event), -inf)
    if isfinite(below):
        yield below, starts, active, active_time, reviewed
    for threshold, delta in sorted(event.items()):
        starts += delta[0]
        active += delta[1]
        active_time += delta[2]
        reviewed += delta[3]
        yield threshold, starts, active, active_time, reviewed


def calibrate(normal_units, *, max_starts, max_active_time_fraction, consecutive=2,
              max_review_fraction=None, max_active_endpoint_fraction=None):
    """Freeze maximum attainable starts under registered independent normal caps.

    Ties choose the largest score breakpoint with the same feasible count.
    The selected point is remeasured directly to verify the sweep.
    """
    if type(max_starts) is not int or max_starts < 0:
        raise ValueError("max_starts must be a nonnegative integer")
    for cap in (max_active_time_fraction, max_review_fraction, max_active_endpoint_fraction):
        if cap is not None and not 0 <= cap <= 1:
            raise ValueError("burden caps must be between zero and one")
    if max_active_time_fraction is None:
        raise ValueError("register an active-time cap")
    units = tuple(_validate(sectors, consecutive) for sectors in normal_units)
    base = measure(units, 0., consecutive)
    if not base.observable_time:
        raise ValueError("no observable normal calibration time")
    limit = max_active_time_fraction * base.observable_time
    candidates = ((starts, threshold) for threshold, starts, active, elapsed, reviewed in _sweep(units, consecutive)
                  if starts <= max_starts and elapsed <= limit + 1e-12 * max(1., base.observable_time)
                  and (max_review_fraction is None or reviewed <= max_review_fraction * base.units)
                  and (max_active_endpoint_fraction is None or active <= max_active_endpoint_fraction * base.eligible))
    for starts, threshold in sorted(candidates, reverse=True):
        burden = measure(units, threshold, consecutive)
        if burden.starts != starts:
            raise RuntimeError("calibration sweep disagrees with direct start count")
        if burden.elapsed_fraction <= max_active_time_fraction:
            return OperatingPoint(threshold, consecutive, burden, starts == max_starts)
    raise RuntimeError("no feasible calibration threshold")


def _percentile(values, q):
    values = sorted(values)
    index = (len(values)-1) * q
    left = int(index)
    right = min(left+1, len(values)-1)
    return values[left] + (values[right]-values[left]) * (index-left)


def _differences(reference, candidate):
    if not reference or reference.keys() != candidate.keys():
        raise ValueError("paired estimates require identical nonempty independent cluster IDs")
    differences = [candidate[k] - reference[k] for k in sorted(reference)]
    if not all(map(isfinite, differences)):
        raise ValueError("non-finite paired estimate")
    return differences


def _bootstrap(values, confidence, reps, seed):
    if not 0 < confidence < 1 or type(reps) is not int or reps < 1:
        raise ValueError("invalid bootstrap confidence or repetitions")
    rng = Random(seed)
    distribution = [mean(rng.choices(values, k=len(values))) for _ in range(reps)]
    tail = (1-confidence)/2
    return _percentile(distribution, tail), _percentile(distribution, 1-tail)


def paired_equivalence(reference, candidate, *, margin, confidence=.90, reps=10000, seed=20261206):
    """Use an independently chosen symmetric margin on paired cluster aggregates."""
    if not isfinite(margin) or margin <= 0:
        raise ValueError("positive predeclared equivalence margin required")
    diffs = _differences(reference, candidate)
    lo, hi = _bootstrap(diffs, confidence, reps, seed)
    return dict(estimate=mean(diffs), interval=(lo, hi), clusters=len(diffs),
                equivalent=-margin <= lo and hi <= margin)


def _signed_rank(differences):
    """Exact two-sided sign randomization with average ranks for ties and zero removal."""
    nonzero = sorted((abs(d), d > 0) for d in differences if d)
    ranks = []
    observed = 0
    start = 0
    for stop, ((absolute, _), later) in enumerate(zip(nonzero, nonzero[1:] + [(inf, False)]), 1):
        if absolute == later[0]:
            continue
        doubled_rank = (start+1) + stop
        ranks.extend([doubled_rank]*(stop-start))
        observed += doubled_rank*sum(positive for _, positive in nonzero[start:stop])
        start = stop
    total = sum(ranks)
    tail = abs(total - 2*observed)
    distribution = Counter({0: 1})
    for rank in ranks:
        distribution = distribution + Counter({s+rank: n for s, n in distribution.items()})
    return sum(count for s, count in distribution.items() if abs(total-2*s) >= tail) / (2**len(ranks))


def paired_holm(contrasts, *, confidence=.95, reps=10000, seed=20261206):
    """Each named contrast maps to (reference, candidate) keyed by independent cluster."""
    rows = {}
    for name, (reference, candidate) in contrasts.items():
        diffs = _differences(reference, candidate)
        rows[name] = dict(estimate=mean(diffs), interval=_bootstrap(diffs, confidence, reps, seed),
                          clusters=len(diffs), wilcoxon_p=_signed_rank(diffs))
    running = 0.
    for j, name in enumerate(sorted(rows, key=lambda key: (rows[key]["wilcoxon_p"], key))):
        row = rows[name]
        running = max(running, min(1., (len(rows)-j)*row["wilcoxon_p"]))
        row["holm_p"] = running
    return rows
