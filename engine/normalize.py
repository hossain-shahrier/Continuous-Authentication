"""Feature normalization: log-scale timings, z-score, clip."""

import json
from pathlib import Path
from typing import List, Sequence

import numpy as np

CLIP_SIGMA = 5.0


def preprocess_timings(vector: Sequence[float]) -> np.ndarray:
    """log1p on microsecond timings — stabilizes fast vs slow typing."""
    arr = np.asarray(vector, dtype=np.float64)
    return np.log1p(np.maximum(arr, 0.0))


class FeatureNormalizer:
    def __init__(self, mean=None, std=None, use_log: bool = True):
        self.mean = np.asarray(mean, dtype=np.float64) if mean is not None else None
        self.std = np.asarray(std, dtype=np.float64) if std is not None else None
        self.use_log = use_log

    def _to_features(self, vector: Sequence[float]) -> np.ndarray:
        if self.use_log:
            return preprocess_timings(vector)
        return np.asarray(vector, dtype=np.float64)

    def fit(self, vectors: Sequence[Sequence[float]]):
        arr = np.stack([self._to_features(v) for v in vectors], axis=0)
        self.mean = arr.mean(axis=0)
        self.std = arr.std(axis=0)
        self.std[self.std < 1e-6] = 1.0

    def transform(self, vector: Sequence[float]) -> List[float]:
        if self.mean is None or self.std is None:
            raise RuntimeError("Normalizer not fitted")
        x = (self._to_features(vector) - self.mean) / self.std
        x = np.clip(x, -CLIP_SIGMA, CLIP_SIGMA)
        return x.tolist()

    def to_dict(self):
        return {
            "mean": self.mean.tolist(),
            "std": self.std.tolist(),
            "use_log": self.use_log,
        }

    @classmethod
    def from_dict(cls, data):
        norm = cls(mean=data["mean"], std=data["std"], use_log=data.get("use_log", True))
        return norm

    def save(self, path: Path):
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path):
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
