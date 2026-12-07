"""Pin locally supplied telemetry, keep truth separate, and enforce split/freeze gates."""

from collections.abc import Iterable, Mapping
import csv
from dataclasses import asdict, dataclass
from hashlib import sha256
from io import StringIO
import json
from math import isfinite
from pathlib import Path
import re

ROLES = ("train", "validation", "calibration", "test")
DATASETS = ("TEP", "LAM", "BOSCH")
PRIVATE_COLUMN = re.compile(
    r"(^|[\W_])(y|target|truth|label|fault|idv|normal|anomaly|class|onset|quality|metrology|outcome)([\W_]|\d|$)",
    re.IGNORECASE,
)
IDENTITY_COLUMN = re.compile(r"^(id|index|timestamp|run_id|wafer_id|campaign|lot|seed|step|split_group)$", re.IGNORECASE)
TIME_COLUMN = "time"
STEP_COLUMN = "step"


def digest(value):
    """Return a stable SHA-256 for a JSON-compatible value."""
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode("utf-8")).hexdigest()


def _hash(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


def _key(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


@dataclass(frozen=True)
class Unit:
    unit_id: str
    group: str
    role: str
    raw_sha256: str
    normal_evidence_sha256: str | None = None


@dataclass(frozen=True)
class Segment:
    time: tuple[float, ...]
    values: tuple[tuple[float, ...], ...]


@dataclass(frozen=True)
class Telemetry:
    unit_id: str
    columns: tuple[str, ...]
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class Truth:
    positive: bool
    onset: float | None = None
    fault_class: str | None = None


@dataclass(frozen=True)
class Freeze:
    split_sha256: str
    arms: tuple[tuple[str, str, str], ...]

    @property
    def sha256(self):
        return digest(asdict(self))


def validate_split(units: Iterable[Unit]):
    """One unit/content per manifest; each independence group belongs to one role."""
    units = tuple(units)
    groups = {}
    ids = set()
    hashes = set()
    for unit in units:
        if not _key(unit.unit_id) or not _key(unit.group) or unit.role not in ROLES:
            raise ValueError("invalid unit ID, independence group, or role")
        if not _hash(unit.raw_sha256) or unit.unit_id in ids or unit.raw_sha256 in hashes:
            raise ValueError("duplicate unit ID, duplicate telemetry digest, or invalid digest")
        if groups.setdefault(unit.group, unit.role) != unit.role:
            raise ValueError("independence group crosses split roles")
        if unit.role != "test" and not _hash(unit.normal_evidence_sha256):
            raise ValueError("normal-only roles require a pinned evidence digest")
        if unit.role == "test" and unit.normal_evidence_sha256 is not None:
            raise ValueError("keep test labels out of the telemetry manifest")
        ids.add(unit.unit_id)
        hashes.add(unit.raw_sha256)
    if {u.role for u in units} != set(ROLES):
        raise ValueError("train, validation, calibration, and test roles are required")
    return tuple(sorted(units, key=lambda u: u.unit_id))


def seal(units, planned_arms, fitted: Mapping[str, tuple[str, str]]):
    """Bind all planned weights and policies before scoring the holdout."""
    units = validate_split(units)
    arms = tuple(planned_arms)
    if not arms or not all(map(_key, arms)) or len(set(arms)) != len(arms) or set(arms) != set(fitted):
        raise ValueError("every planned arm requires one fitted artifact and one policy")
    if any(len(pair) != 2 or not all(map(_hash, pair)) for pair in fitted.values()):
        raise ValueError("fitted weight and policy SHA-256 required for every arm")
    return Freeze(digest([asdict(u) for u in units]),
                  tuple((arm, *fitted[arm]) for arm in sorted(arms)))


def authorize_scoring(units, frozen, expected_freeze_sha256, planned_arms):
    # Revalidate the entire manifest and complete arm list at the scoring entry point.
    fitted = {arm: (weight, policy) for arm, weight, policy in frozen.arms}
    if seal(units, planned_arms, fitted) != frozen or frozen.sha256 != expected_freeze_sha256:
        raise ValueError("holdout, planned arms, or fitted policies differ from the registered freeze")


def reveal_truth(units, frozen, expected_freeze_sha256, planned_arms, blind_scores, truth):
    """Join a separate evaluator truth map after each arm reports every test unit.

    Each score receipt is a SHA-256 of that arm/unit's blind score record.
    Missing truth remains None and must be counted separately by the evaluator.
    """
    units = tuple(units)
    planned_arms = tuple(planned_arms)
    authorize_scoring(units, frozen, expected_freeze_sha256, planned_arms)
    test_ids = {u.unit_id for u in units if u.role == "test"}
    expected = {(arm, unit_id) for arm in planned_arms for unit_id in test_ids}
    if set(blind_scores) != expected or not all(map(_hash, blind_scores.values())):
        raise ValueError("complete blind score receipts required before truth join")
    if not set(truth) <= test_ids:
        raise ValueError("truth contains units outside the test split")
    for item in truth.values():
        if (not isinstance(item, Truth) or type(item.positive) is not bool
                or (item.onset is not None and not isfinite(item.onset))
                or (not item.positive and (item.onset is not None or item.fault_class is not None))):
            raise ValueError("invalid separate truth record")
    return {key: truth.get(key) for key in sorted(test_ids)}


def load_telemetry(path, unit: Unit, *, columns, dataset, max_gap=None):
    """Normalize one pinned CSV. BOSCH and LAM require an explicit segment column.

    Native source headers/metadata belong in the data owner's conversion step.
    The normalized CSV has only time, optional step, and the registered features.
    """
    columns = tuple(columns)
    if (dataset not in DATASETS or not columns or not all(map(_key, columns))
            or len({c.casefold() for c in columns}) != len(columns)
            or any(c.casefold() in (TIME_COLUMN, STEP_COLUMN) or PRIVATE_COLUMN.search(re.sub(r"(?<=[a-z])(?=[A-Z])", "_", c))
                   or IDENTITY_COLUMN.fullmatch(c) for c in columns)):
        raise ValueError("register distinct telemetry features without targets or identifiers")
    if max_gap is not None and (not isfinite(max_gap) or max_gap <= 0):
        raise ValueError("max_gap must be positive and finite")
    blob = Path(path).read_bytes()
    if sha256(blob).hexdigest() != unit.raw_sha256:
        raise ValueError("telemetry content disagrees with the registered digest")
    source = csv.DictReader(StringIO(blob.decode("utf-8-sig")), strict=True)
    header = source.fieldnames or []
    step_required = dataset in ("LAM", "BOSCH")
    expected = {TIME_COLUMN, *columns}
    if STEP_COLUMN in header or step_required:
        expected.add(STEP_COLUMN)
    if set(header) != expected or len(header) != len(expected):
        raise ValueError("unexpected telemetry schema or hidden truth column")
    result, times, features = [], [], []
    last_time, last_step = None, None
    for row in source:
        if None in row or any(value is None for value in row.values()):
            raise ValueError("malformed telemetry row")
        time = float(row[TIME_COLUMN])
        values = tuple(float(row[c]) for c in columns)
        step = row.get(STEP_COLUMN, "")
        if (step_required and not _key(step) or not isfinite(time)
                or not all(map(isfinite, values)) or last_time is not None and time <= last_time):
            raise ValueError("invalid telemetry values or unordered clock")
        if times and (step != last_step or (max_gap is not None and time - last_time > max_gap)):
            result.append(Segment(tuple(times), tuple(features)))
            times, features = [], []
        times.append(time)
        features.append(values)
        last_time, last_step = time, step
    if not times:
        raise ValueError("empty telemetry")
    result.append(Segment(tuple(times), tuple(features)))
    return Telemetry(unit.unit_id, columns, tuple(result))


def load_tep(path, unit, *, columns, max_gap=None):
    return load_telemetry(path, unit, columns=columns, dataset="TEP", max_gap=max_gap)


def load_lam(path, unit, *, columns, max_gap=None):
    return load_telemetry(path, unit, columns=columns, dataset="LAM", max_gap=max_gap)


def load_bosch(path, unit, *, columns, max_gap=None):
    return load_telemetry(path, unit, columns=columns, dataset="BOSCH", max_gap=max_gap)
