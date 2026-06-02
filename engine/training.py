"""Train and save per-user keystroke profile with hold-out calibration."""

from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn

from model import KeystrokeTransformerAE, WINDOW_SIZE, NUM_FEATURES
from normalize import FeatureNormalizer
from artifacts import (
    get_profile_dir,
    get_model_path,
    get_norm_path,
    save_threshold_calibration,
    save_profile_metadata,
    build_default_metadata,
    MODEL_VERSION,
)
from config import get_preset_config, get_security_preset
from scoring import compute_lock_threshold_from_holdout

WINDOW_STRIDE = 10
INFERENCE_STRIDE = 10
EPOCHS = 80
LEARNING_RATE = 1e-3
MIN_VECTORS = 150
MIN_WINDOWS = 15
HOLDOUT_RATIO = 0.2
MIN_HOLDOUT_WINDOWS = 3


def build_windows(vectors, window_size=WINDOW_SIZE, stride=WINDOW_STRIDE):
    normalized = np.asarray(vectors, dtype=np.float32)
    windows = []
    for i in range(0, len(normalized) - window_size + 1, stride):
        windows.append(normalized[i : i + window_size])
    if not windows:
        return np.empty((0, window_size, NUM_FEATURES))
    return np.stack(windows, axis=0)


def split_train_holdout(windows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Time-ordered split: last 20% held out for calibration."""
    n = len(windows)
    split = max(MIN_WINDOWS, int(n * (1.0 - HOLDOUT_RATIO)))
    split = min(split, n - MIN_HOLDOUT_WINDOWS)
    if split < 1 or n - split < MIN_HOLDOUT_WINDOWS:
        split = max(1, n - MIN_HOLDOUT_WINDOWS)
    return windows[:split], windows[split:]


def train_model(windows: np.ndarray) -> KeystrokeTransformerAE:
    device = torch.device("cpu")
    model = KeystrokeTransformerAE().to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)
    criterion = nn.MSELoss()

    tensor = torch.tensor(windows, dtype=torch.float32)
    loader = torch.utils.data.DataLoader(
        torch.utils.data.TensorDataset(tensor), batch_size=16, shuffle=True
    )

    model.train()
    for _epoch in range(EPOCHS):
        for (batch,) in loader:
            batch = batch.to(device)
            optimizer.zero_grad()
            recon = model(batch)
            loss = criterion(recon, batch)
            loss.backward()
            optimizer.step()
    return model


def compute_window_errors(model: KeystrokeTransformerAE, windows: np.ndarray) -> list[float]:
    model.eval()
    errors = []
    with torch.no_grad():
        for i in range(0, len(windows), 16):
            batch = torch.tensor(windows[i : i + 16], dtype=torch.float32)
            recon = model(batch)
            mse = torch.mean((batch - recon) ** 2, dim=(1, 2))
            errors.extend(mse.tolist())
    return errors


def jitter_sanity_check(
    model: KeystrokeTransformerAE, holdout: np.ndarray, lock_threshold: float
) -> str | None:
    """Warn if model is too loose on perturbed hold-out windows."""
    if len(holdout) == 0:
        return None
    sample = holdout[: min(5, len(holdout))].copy()
    rng = np.random.default_rng(42)
    for w in sample:
        w[:, :] *= rng.uniform(0.9, 1.1, size=w.shape)
    errors = compute_window_errors(model, sample)
    if errors and max(errors) < lock_threshold * 0.5:
        return (
            "Model may be too loose — add more free typing during enrollment "
            "or try Strict preset."
        )
    return None


def train_profile(vectors: list) -> tuple[
    KeystrokeTransformerAE,
    FeatureNormalizer,
    dict,
    np.ndarray,
    str | None,
]:
    if len(vectors) < MIN_VECTORS:
        raise ValueError(
            f"Need at least {MIN_VECTORS} keystrokes, got {len(vectors)}."
        )

    normalizer = FeatureNormalizer()
    normalizer.fit(vectors)
    normalized = [normalizer.transform(v) for v in vectors]
    windows = build_windows(normalized)
    if len(windows) < MIN_WINDOWS + MIN_HOLDOUT_WINDOWS:
        raise ValueError(
            f"Need at least {MIN_WINDOWS + MIN_HOLDOUT_WINDOWS} windows, got {len(windows)}."
        )

    train_w, holdout_w = split_train_holdout(windows)
    model = train_model(train_w)
    holdout_errors = compute_window_errors(model, holdout_w)

    pct = get_preset_config()["holdout_percentile"]
    cal = compute_lock_threshold_from_holdout(holdout_errors, percentile=pct)
    cal["train_windows"] = len(train_w)
    cal["holdout_windows"] = len(holdout_w)
    cal["model_version"] = MODEL_VERSION
    cal["total_keystrokes"] = len(vectors)

    warn = jitter_sanity_check(model, holdout_w, cal["lock_threshold"])
    return model, normalizer, cal, windows, warn


def save_profile(
    vectors: list,
    model: KeystrokeTransformerAE,
    normalizer: FeatureNormalizer,
    calibration: dict,
    passages: list[dict[str, Any]] | None = None,
    profile_dir: Path | None = None,
):
    profile_dir = profile_dir or get_profile_dir()
    profile_dir.mkdir(parents=True, exist_ok=True)

    torch.save(model.state_dict(), get_model_path(profile_dir))
    normalizer.save(get_norm_path(profile_dir))
    save_threshold_calibration(calibration, profile_dir)

    aggregate = {
        "total_keystrokes": len(vectors),
        "mean_hold_us": float(np.mean([v[0] for v in vectors])),
        "mean_flight_us": float(np.mean([v[1] for v in vectors])),
        "sessions": len(passages) if passages else 1,
        "security_preset_at_enroll": get_security_preset(),
        "calibration": calibration,
    }
    metadata = build_default_metadata(passages=passages, aggregate=aggregate)
    save_profile_metadata(metadata, profile_dir)
    return profile_dir
