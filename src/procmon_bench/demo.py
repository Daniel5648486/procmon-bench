"""Produce an explicitly synthetic end-to-end benchmark table."""

import argparse
from dataclasses import asdict
import json

from .data_contract import Segment, Telemetry, Truth, Unit, digest, reveal_truth, seal
from .generators.random_onset import schedule
from .monitors import CallableMonitor, score_trace
from .protocol_v2 import calibrate, fault_coverage, measure
from .workflow import load_normal_role, score_holdout


def demo():
    (injection,) = schedule(("fixture",), ("fault",), seed=43, first_row=5,
                            last_row=6, horizon_rows=16, late_end_rows=8)
    rows = {
        "train": (0, 0, 0, 0),
        "validation": (0, 1, 0, 0),
        "calibration": (0, 1, 0, 0, 0, 0, 0, 0),
        "normal_test": (0, 0, 1, 0, 0, 0, 0, 0, 0),
        "fault_test": tuple(0 if i < injection.onset_row else 3*(i-injection.onset_row+1) for i in range(16)),
    }
    # Fixture digests serve as stand-ins for actual raw inputs and normal attestations.
    units = [Unit(k, "fixture" if k.endswith("_test") else k, "test" if k.endswith("_test") else k,
                  digest(v), None if k.endswith("_test") else digest({"known_normal": k})) for k,v in rows.items()]
    def load(unit):
        vector = rows[unit.unit_id]
        if digest(vector) != unit.raw_sha256:
            raise ValueError("synthetic fixture digest mismatch")
        return Telemetry(unit.unit_id, ("X",), (Segment(tuple(range(len(vector))), tuple((x,) for x in vector)),))

    monitor = CallableMonitor(lambda window: window[-1], context=1, task="forecast")
    arm = "persistence"
    calibration = load_normal_role(units, "calibration", load)
    point = calibrate((score_trace(monitor, v) for v in calibration),
                      max_starts=0, max_active_time_fraction=.1)
    weight_hash, policy_hash = digest("persistence_v1"), digest(asdict(point))
    freeze = seal(units, (arm,), {arm: (weight_hash, policy_hash)})
    scores, blind = score_holdout(units, freeze, freeze.sha256, {arm: (monitor, weight_hash, policy_hash)}, load)
    truth = reveal_truth(units, freeze, freeze.sha256, (arm,), blind,
                         {"normal_test": Truth(False), "fault_test": Truth(True, injection.onset_row, "fault")})
    normal = measure((scores[arm, k] for k, label in truth.items() if label and not label.positive),
                     point.threshold, point.confirmation)
    fault = fault_coverage(scores[arm, "fault_test"], point.threshold, truth["fault_test"].onset,
                           early=3, late=(3, 8), consecutive=point.confirmation)
    return dict(scope="synthetic demonstration", freeze_sha256=freeze.sha256, arm=arm,
                threshold=point.threshold, normal=asdict(normal), fault=fault)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    args = parser.parse_args()
    table = demo()
    if args.format == "json":
        print(json.dumps(table, indent=2, allow_nan=False))
    else:
        n, f = table["normal"], table["fault"]
        print("Synthetic demonstration\n")
        print("| Monitor | Normal starts | Normal active / observed time | Early new notice | Late confirmed points |")
        print("| --- | ---: | ---: | --- | ---: |")
        print(f"| {table['arm']} | {n['starts']} | {n['active_time']:g}/{n['observable_time']:g} "
              f"| {f['early_new_notice']} | {f['late_active']}/{f['late_endpoints']} |")


if __name__ == "__main__":
    main()
