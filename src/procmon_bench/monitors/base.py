"""Pluggable causal monitors and a small normal-only Ridge reference."""

from abc import ABC, abstractmethod
from math import isfinite

import numpy as np


class BaseMonitor(ABC):
    """The score driver passes only the registered window and current target."""

    def __init__(self, context, task):
        if type(context) is not int or context < 1 or task not in ("forecast", "reconstruct"):
            raise ValueError("positive context and task required")
        self.context = context
        self.task = task

    @abstractmethod
    def predict(self, window):
        """Return a forecast or reconstruction of the scored endpoint."""


class CallableMonitor(BaseMonitor):
    """Wrap a supplied pretrained deep or classical endpoint predictor."""

    def __init__(self, predict, *, context, task):
        super().__init__(context, task)
        if not callable(predict):
            raise TypeError("predictor must be callable")
        self._predict = predict

    def predict(self, window):
        return self._predict(window)


class RidgeMonitor(BaseMonitor):
    """Global training-only standardization and regularized multioutput forecasting."""

    def __init__(self, *, context=25, alpha=1.):
        super().__init__(context, "forecast")
        if not isfinite(alpha) or alpha <= 0:
            raise ValueError("positive finite ridge penalty required")
        self.alpha = alpha
        self.coefficient = None

    def fit(self, segments):
        segments = [np.asarray(segment, dtype=float) for segment in segments]
        if (not segments or any(x.ndim != 2 or not x.size or not np.isfinite(x).all() for x in segments)
                or len({x.shape[1] for x in segments}) != 1):
            raise ValueError("finite normal segments with a common feature shape required")
        array = np.concatenate(segments)
        center, spread = array.mean(axis=0), array.std(axis=0)
        spread[spread == 0] = 1
        histories, targets = [], []
        for segment in segments:
            values = (segment - center) / spread
            for i in range(self.context, len(values)):
                histories.append(values[i-self.context:i].ravel())
                targets.append(values[i])
        if not histories:
            raise ValueError("normal training segments are too short for this context")
        x = np.asarray(histories)
        y = np.asarray(targets)
        x_mean, y_mean = x.mean(axis=0), y.mean(axis=0)
        centered = x-x_mean
        xx = centered.T @ centered
        xx.flat[::len(xx)+1] += self.alpha
        coefficient = np.linalg.solve(xx, centered.T @ (y-y_mean))
        self.coefficient = coefficient
        self.intercept = y_mean - x_mean @ coefficient
        self.center, self.spread = center, spread
        return self

    def predict(self, window):
        if self.coefficient is None:
            raise ValueError("fit and freeze the monitor before prediction")
        scaled = (np.asarray(window) - self.center) / self.spread
        return (scaled.ravel() @ self.coefficient + self.intercept) * self.spread + self.center

    def score_residual(self, residual):
        return residual / self.spread


def score_trace(monitor, telemetry):
    """Return (time, MSE) tracks. Never cross steps, gaps or wafer boundaries."""
    include = int(monitor.task == "reconstruct")
    tracks = []
    for part in telemetry.segments:
        rows = []
        for i in range(monitor.context-include, len(part.time)):
            window = part.values[i-monitor.context+include:i+include]
            predicted = np.asarray(monitor.predict(window), dtype=float)
            target = np.asarray(part.values[i], dtype=float)
            if predicted.shape != target.shape or not np.isfinite(predicted).all():
                raise ValueError("predictor returned an invalid endpoint vector")
            residual = predicted - target
            if isinstance(monitor, RidgeMonitor):
                residual = monitor.score_residual(residual)
            score = float(np.mean(residual**2))
            if not isfinite(score):
                raise ValueError("nonfinite score")
            rows.append((part.time[i], score))
        tracks.append(tuple(rows))
    return tuple(tracks)
