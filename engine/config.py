"""Runtime settings (security preset, pause, startup)."""

import json
import os
from pathlib import Path

STATE_DIR = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth"
SETTINGS_PATH = STATE_DIR / "settings.json"

# holdout_percentile: lock line from hold-out reconstruction errors
# consecutive_strikes: scored windows above line in a row → lock
SECURITY_PRESETS = {
    "relaxed": {
        "holdout_percentile": 93,
        "consecutive_strikes": 3,
        "ewma_alpha": 0.4,
        "warmup_windows": 2,
        "cooldown_sec": 45,
        "idle_min_vectors": 3,
        "idle_window_sec": 60,
    },
    "balanced": {
        "holdout_percentile": 90,
        "consecutive_strikes": 2,
        "ewma_alpha": 0.4,
        "warmup_windows": 2,
        "cooldown_sec": 30,
        "idle_min_vectors": 3,
        "idle_window_sec": 60,
    },
    "strict": {
        "holdout_percentile": 85,
        "consecutive_strikes": 2,
        "ewma_alpha": 0.4,
        "warmup_windows": 1,
        "cooldown_sec": 20,
        "idle_min_vectors": 3,
        "idle_window_sec": 60,
    },
}

DEFAULT_PRESET = "balanced"
DEFAULT_THRESHOLD_MULTIPLIER = 1.0


def _load() -> dict:
    if not SETTINGS_PATH.is_file():
        return {}
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _save(data: dict):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def get_security_preset() -> str:
    p = _load().get("security_preset", DEFAULT_PRESET)
    return p if p in SECURITY_PRESETS else DEFAULT_PRESET


def set_security_preset(name: str):
    if name not in SECURITY_PRESETS:
        name = DEFAULT_PRESET
    data = _load()
    data["security_preset"] = name
    _save(data)


def get_preset_config() -> dict:
    return SECURITY_PRESETS[get_security_preset()].copy()


def get_threshold_multiplier() -> float:
    return float(_load().get("threshold_multiplier", DEFAULT_THRESHOLD_MULTIPLIER))


def set_threshold_multiplier(value: float):
    data = _load()
    data["threshold_multiplier"] = max(0.1, float(value))
    _save(data)


def is_paused() -> bool:
    return bool(_load().get("paused", False))


def set_paused(value: bool):
    data = _load()
    data["paused"] = bool(value)
    _save(data)


def is_startup_enabled() -> bool:
    return bool(_load().get("startup_enabled", False))


def set_startup_enabled(value: bool):
    data = _load()
    data["startup_enabled"] = bool(value)
    _save(data)


def effective_threshold(base_threshold: float) -> float:
    return base_threshold * get_threshold_multiplier()
