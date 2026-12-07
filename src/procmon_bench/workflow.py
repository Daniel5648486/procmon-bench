"""Normal-role loading and an all-arm frozen blind scoring entry point."""

from .data_contract import authorize_scoring, digest, validate_split
from .monitors import score_trace


def load_normal_role(units, role, loader):
    """Pass only the names and digests of verified normal units to a loader."""
    if role not in ("train", "validation", "calibration"):
        raise ValueError("normal training, selection or calibration role required")
    return tuple(loader(u) for u in validate_split(units) if u.role == role)


def score_holdout(units, frozen, freeze_sha256, arms, loader):
    """Authorize all arms before any holdout inputs are passed to an arm.

    arms maps IDs to monitor, model artifact digest, and policy digest.
    The caller constructs monitors from those pinned artifacts.
    """
    units = validate_split(units)
    authorize_scoring(units, frozen, freeze_sha256, arms)
    if tuple((key, *arms[key][1:]) for key in sorted(arms)) != frozen.arms:
        raise ValueError("loaded models or policies differ from the freeze")
    scored = {}
    for unit in units:
        if unit.role == "test":
            trace = loader(unit)
            if trace.unit_id != unit.unit_id:
                raise ValueError("the loader returned an unregistered holdout unit")
            for key, (monitor, _, _) in arms.items():
                points = score_trace(monitor, trace)
                scored[key, unit.unit_id] = points
    return scored, {key: digest(points) for key, points in scored.items()}
