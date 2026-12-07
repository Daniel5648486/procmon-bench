from itertools import product
from math import inf, nextafter
from random import Random

import pytest

from procmon_bench.protocol_v2 import calibrate, fault_coverage, measure, paired_equivalence, paired_holm


def test_confirmation_duration_reset_and_review_denominator():
    units = [
        [[(0, 2), (1, 2), (4, 4)], [(13, 3), (14, 2), (15, 1)]],
        [[(0, 3), (1, 1)], [(6, 4)]],
        [],
    ]
    result = measure(units, 1., 2)
    assert (result.starts, result.active, result.longest_episode) == (2, 3, 2)
    assert result.review_fraction == .5
    assert result.observable_time == 7.
    assert result.active_time == 4.
    assert result.elapsed_fraction == 4/7
    assert result.endpoint_fraction == 3/9


def test_preexisting_alarm_is_not_early_and_gap_censors_late():
    data = [[[0, 3], [1, 3], [2, 3], [3, 3]], [[7, 3], [8, 3], [9, 3], [10, 3]]]
    a = fault_coverage(data, 1, 2, early=2, late=(3, 7))
    assert not a["early_new_notice"]
    assert not a["late_complete"] and a["late_elapsed_fraction"] is None
    assert a["late_elapsed_if_incomplete_zero"] == 0.
    b = fault_coverage(data, 1, 2, early=2, late=(5, 8))
    assert b["late_complete"] and b["late_elapsed_fraction"] == pytest.approx(2/3)


@pytest.mark.parametrize("k,max_starts,max_review", tuple(product((1, 2, 3), (0, 2, 6), (None, .5))))
def test_fast_calibration_matches_independent_exhaustive_search(k, max_starts, max_review):
    rng = Random(384)
    normals = [[[(i, rng.randint(0, 4)) for i in (0, 1, 3, 7)],
                [(i, rng.randint(1, 6)) for i in (10, 11, 15)]] for _ in range(4)]
    candidates = set(score for unit in normals for seg in unit for _, score in seg)
    candidates.add(nextafter(min(candidates), -inf))
    shortlist = []
    for t in candidates:
        r = measure(normals, t, k)
        if r.starts <= max_starts and r.elapsed_fraction <= .34 and (max_review is None or r.review_fraction <= max_review):
            shortlist.append((r.starts, t))
    act = calibrate(normals, max_starts=max_starts, max_active_time_fraction=.34,
                    max_review_fraction=max_review, consecutive=k)
    assert (act.burden.starts, act.threshold) == max(shortlist)
    assert act.burden == measure(normals, act.threshold, k)


def test_paired_cluster_inference_and_duplicate_independence_gate():
    ref = {i: 0. for i in range(8)}
    all_positive = {i: 1 for i in ref}
    mix = {i: (-1)**i for i in ref}
    contrasts = {"wins": (ref, all_positive), "ties": (ref, mix), "no change": (ref, ref)}
    r = paired_holm(contrasts, reps=40)
    assert r["wins"]["wilcoxon_p"] == 2 / 256
    assert r["wins"]["holm_p"] == 3 * 2 / 256
    assert r["ties"]["holm_p"] == r["no change"]["holm_p"] == 1.
    assert r["wins"]["interval"] == (1., 1.)
    assert paired_equivalence(ref, ref, margin=.1, reps=40)["equivalent"]
    assert not paired_equivalence(ref, all_positive, margin=.1, reps=40)["equivalent"]
    with pytest.raises(ValueError, match="identical"):
        paired_holm({"mismatch": (ref, {k: v for k, v in mix.items() if k})})


def test_absent_observation_is_missing():
    assert measure([[], [[(0, 0)]]], 1).elapsed_fraction is None
    with pytest.raises(ValueError, match="no observable"):
        calibrate([[[ (0, 1) ]]], max_starts=1, max_active_time_fraction=.1)
