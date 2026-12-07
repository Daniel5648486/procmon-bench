from dataclasses import replace
from hashlib import sha256

import numpy as np
import pytest

from procmon_bench.data_contract import (Segment, Telemetry, Truth, Unit, digest, load_bosch,
                                         load_lam, load_tep, reveal_truth, seal, validate_split)
from procmon_bench.demo import demo
from procmon_bench.generators.random_onset import schedule, simulate
from procmon_bench.monitors import CallableMonitor, RidgeMonitor, score_trace
from procmon_bench.workflow import load_normal_role, score_holdout


@pytest.fixture
def units():
    return [Unit(role, role, role, digest(role), None if role == "test" else digest(role + " normal"))
            for role in ("train", "validation", "calibration", "test")]


@pytest.mark.parametrize("alteration", [
    {"unit_id": "train"}, {"group": "train"}, {"raw_sha256": digest("train")},
    {"normal_evidence_sha256": digest("leaked test label")},
])
def test_split_refuses_test_leakage(units, alteration):
    units[-1] = replace(units[-1], **alteration)
    with pytest.raises(ValueError):
        validate_split(units)


def test_normal_roles_require_attestation_and_do_not_load_test(units):
    assert load_normal_role(units, "train", lambda u: u.unit_id) == ("train",)
    with pytest.raises(ValueError):
        load_normal_role(units, "test", lambda u: pytest.fail("holdout opened"))
    units[1] = replace(units[1], normal_evidence_sha256=None)
    with pytest.raises(ValueError, match="normal-only"):
        validate_split(units)


@pytest.mark.parametrize("loader", [load_tep, load_lam, load_bosch])
def test_load_pinned_telemetry_with_step_and_gap(loader, units, tmp_path):
    text = "time,step,XMV1,XMEAS1\n0,a,1,10\n1,a,2,11\n2,b,3,12\n6,b,5,11\n"
    path = tmp_path / "trace.csv"
    path.write_bytes(text.encode())
    unit = replace(units[-1], raw_sha256=sha256(path.read_bytes()).hexdigest())
    trace = loader(path, unit, columns=("XMEAS1", "XMV1"), max_gap=2)
    assert tuple(s.time for s in trace.segments) == ((0., 1.), (2.,), (6.,))
    assert trace.segments[0].values == ((10., 1.), (11., 2.))
    with path.open("ab") as f:
        f.write(b"\n")
    with pytest.raises(ValueError, match="digest"):
        loader(path, unit, columns=("XMEAS1", "XMV1"))


@pytest.mark.parametrize("column", ["fault_label", "FaultLabel", "truth", "wafer_id", "IDV5"])
def test_loader_rejects_truth_even_if_allowlisted(column, units, tmp_path):
    path = tmp_path / "trace.csv"
    path.write_bytes(f"time,X,{column}\n0,1,0\n".encode())
    unit = replace(units[-1], raw_sha256=sha256(path.read_bytes()).hexdigest())
    for columns in (("X",), ("X", column)):
        with pytest.raises(ValueError):
            load_tep(path, unit, columns=columns)


def test_freeze_gate_precedes_data_loading_and_truth_join(units):
    model = CallableMonitor(lambda x: x[0], context=1, task="forecast")
    hashes = {"a": (digest("a"), digest("ta")), "b": (digest("b"), digest("tb"))}
    with pytest.raises(ValueError, match="every planned"):
        seal(units, ("a", "b"), {"a": hashes["a"]})
    frozen = seal(units, ("a", "b"), hashes)
    read = lambda _: pytest.fail("an invalid freeze must stop before loading")
    arms = {k: (model, *v) for k, v in hashes.items()}
    with pytest.raises(ValueError):
        score_holdout(units, frozen, frozen.sha256, {"a": arms["a"]}, read)
    with pytest.raises(ValueError):
        score_holdout(units, frozen, digest("wrong"), arms, read)
    with pytest.raises(ValueError):
        score_holdout(units, frozen, frozen.sha256, arms | {"b": (model, digest("changed"), hashes["b"][1])}, read)
    out, blind = score_holdout(units, frozen, frozen.sha256, arms,
                               lambda u: Telemetry(u.unit_id, ("X",), (Segment((0., 1.), ((1.,), (3.,))),)))
    assert out["a", "test"] == (((1., 4.),),)
    with pytest.raises(ValueError, match="complete blind"):
        reveal_truth(units, frozen, frozen.sha256, arms, {("a", "test"): blind["a", "test"]},
                     {"test": Truth(False)})
    assert reveal_truth(units, frozen, frozen.sha256, arms, blind, {}) == {"test": None}
    assert reveal_truth(units, frozen, frozen.sha256, arms, blind, {"test": Truth(False)}) == {"test": Truth(False)}


def test_causal_forecast_and_reconstruct_endpoint():
    seen = []
    def predict(window):
        seen.append(window)
        return window[-1]
    trace = Telemetry("t", ("X",), (Segment((0, 1, 2), ((1,), (2,), (7,))),
                                    Segment((5, 6), ((310,), (400,)))))
    assert score_trace(CallableMonitor(predict, context=2, task="forecast"), trace) == (((2, 25.),), ())
    assert seen == [((1,), (2,))]
    assert score_trace(CallableMonitor(predict, context=2, task="reconstruct"), trace)[0] == ((1, 0.), (2, 0.))
    assert seen[-1] == ((310,), (400,))


def test_ridge_on_constant_column_and_failed_fit():
    stack = np.array([(i, 1) for i in range(16)], dtype=float)
    reg = RidgeMonitor(context=3, alpha=.01).fit([stack[:8], stack[8:]])
    actual = reg.predict(tuple(map(tuple, stack[-3:])))
    assert actual[0] == pytest.approx(16, abs=.1)
    assert actual[1] == 1
    with pytest.raises(ValueError):
        reg.fit([stack[:2]])
    assert reg.predict(tuple(map(tuple, stack[-3:]))) == pytest.approx(actual)


def test_schedule_stable_under_input_order_and_no_prefix_contamination():
    params = dict(seed=941, first_row=3, last_row=5, horizon_rows=14, late_end_rows=8)
    a = schedule(["b", "a"], ["f2", "f1"], **params)
    assert a == schedule(["a", "b"], ["f1", "f2"], **params)
    assert [r.onset_row for r in a] == [5, 5, 3, 3]
    def good(_bg, fault, row):
        arr = np.arange(14., dtype=float).reshape(-1, 1)
        if fault:
            arr[row:] += 10
        return arr
    normal, faults = simulate(a, good)
    assert len(normal) == 2 and len(faults) == 4
    with pytest.raises(ValueError, match="prefix"):
        simulate(a, lambda bg, f, row: good(bg, f, row - 1 if row else row))
    with pytest.raises(ValueError):
        schedule(["a"], ["f"], **(params | {"last_row": 6}))


def test_demo_deterministic_receipt():
    first = demo()
    assert first == demo()
    assert first["normal"]["starts"] == 0
    assert first["fault"]["early_new_notice"] and first["fault"]["late_elapsed_fraction"] == 1
