"""Lock decisions: EWMA display, consecutive strikes, cooldown, unlock reset."""

import json
import os
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

import numpy as np

from config import get_preset_config, get_threshold_multiplier, get_security_preset

STATUS_PATH = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth" / "status.json"


class Action(Enum):
    NONE = "none"
    WARN = "warn"
    LOCK = "lock"
    CLEAR_WINDOW = "clear_window"


@dataclass
class DecisionState:
    ewma: float | None = None
    consecutive_high: int = 0
    warmup_remaining: int = 2
    cooldown_until: float = 0.0
    keystroke_times: list = field(default_factory=list)
    base_threshold: float = 0.0
    effective_threshold: float = 0.0
    last_raw_score: float = 0.0


class DecisionEngine:
    """Simple scoring: smoothed score vs lock line, N consecutive breaches → lock."""

    def __init__(self, lock_threshold: float):
        self.preset = get_preset_config()
        self.state = DecisionState(
            warmup_remaining=self.preset["warmup_windows"],
            base_threshold=lock_threshold,
        )
        self._update_effective_threshold()

    def _update_effective_threshold(self):
        self.state.effective_threshold = (
            self.state.base_threshold * get_threshold_multiplier()
        )

    def reload_preset(self, lock_threshold: float):
        self.preset = get_preset_config()
        self.state.base_threshold = lock_threshold
        self._update_effective_threshold()

    def reset_after_unlock(self):
        """Clear post-lock state when Windows session is unlocked."""
        self.state.cooldown_until = 0.0
        self.state.warmup_remaining = self.preset["warmup_windows"]
        self.state.consecutive_high = 0
        self.state.ewma = None
        self.state.keystroke_times.clear()

    def reset_after_lock(self):
        self.state.cooldown_until = time.time() + self.preset["cooldown_sec"]
        self.state.warmup_remaining = self.preset["warmup_windows"]
        self.state.consecutive_high = 0
        self.state.ewma = None
        self.state.keystroke_times.clear()

    def on_keystroke_feature(self):
        now = time.time()
        self.state.keystroke_times.append(now)
        cutoff = now - self.preset["idle_window_sec"]
        self.state.keystroke_times = [
            t for t in self.state.keystroke_times if t >= cutoff
        ]

    def _idle_ok(self) -> bool:
        return len(self.state.keystroke_times) >= self.preset["idle_min_vectors"]

    def process_score(self, raw_mse: float) -> tuple[Action, dict]:
        s = self.state
        now = time.time()
        alpha = self.preset["ewma_alpha"]
        thresh = s.effective_threshold

        if s.ewma is None:
            s.ewma = raw_mse
        else:
            s.ewma = alpha * raw_mse + (1 - alpha) * s.ewma

        s.last_raw_score = raw_mse
        score_for_decision = s.ewma if s.ewma is not None else raw_mse
        pct = (score_for_decision / thresh * 100) if thresh > 0 else 0.0

        info = {
            "raw": raw_mse,
            "ewma": s.ewma,
            "threshold": thresh,
            "lock_line": s.base_threshold,
            "pct_of_line": round(pct, 1),
            "preset": get_security_preset(),
            "warmup_remaining": s.warmup_remaining,
            "cooldown_sec": max(0, int(s.cooldown_until - now)),
            "consecutive_high": s.consecutive_high,
            "status": "OK",
            "action": "none",
        }

        if not self._idle_ok():
            info["status"] = "Idle"
            self._write_status(info)
            return Action.NONE, info

        if s.warmup_remaining > 0:
            s.warmup_remaining -= 1
            info["status"] = "Warm-up"
            info["warmup_remaining"] = s.warmup_remaining
            self._write_status(info)
            return Action.NONE, info

        high = score_for_decision > thresh
        if high:
            s.consecutive_high += 1
            info["consecutive_high"] = s.consecutive_high
            strikes = self.preset["consecutive_strikes"]
            if s.consecutive_high >= strikes:
                info["status"] = "Alert"
            else:
                info["status"] = "Watch"
        else:
            s.consecutive_high = 0
            info["consecutive_high"] = 0
            info["status"] = "OK"

        action = Action.NONE
        can_lock = now >= s.cooldown_until
        strikes_needed = self.preset["consecutive_strikes"]

        if high and s.consecutive_high >= strikes_needed and can_lock:
            action = Action.CLEAR_WINDOW
            info["action"] = "lock"
            info["status"] = "Locking"
            self.reset_after_lock()
        elif high and s.consecutive_high == 1 and can_lock:
            action = Action.WARN
            info["action"] = "warn"
        elif not can_lock and high:
            info["status"] = "Watch"
            info["cooldown_note"] = "cooldown active — lock suppressed"

        self._write_status(info)
        return action, info

    def _write_status(self, info: dict):
        STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {**info, "updated_at": time.time()}
        STATUS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


# Backward compatibility
ScoringEngine = DecisionEngine


def compute_lock_threshold_from_holdout(
    errors: list[float], percentile: float = 90.0
) -> dict:
    arr = np.asarray(errors, dtype=np.float64)
    if len(arr) == 0:
        return {
            "holdout_mean": 0.0,
            "holdout_std": 1.0,
            "holdout_percentile": percentile,
            "lock_threshold": 1.0,
            "method": "holdout_percentile",
            "holdout_windows": 0,
        }
    lock = float(np.percentile(arr, percentile))
    return {
        "holdout_mean": float(arr.mean()),
        "holdout_std": float(arr.std()) if len(arr) > 1 else 1e-9,
        "holdout_p90": float(np.percentile(arr, 90)),
        "holdout_percentile": percentile,
        "lock_threshold": lock,
        "method": "holdout_percentile",
        "holdout_windows": len(arr),
    }


def compute_lock_threshold_from_errors(errors: list[float], sigma_k: float = 3.5) -> dict:
    """Legacy; prefer hold-out calibration."""
    arr = np.asarray(errors, dtype=np.float64)
    if len(arr) == 0:
        return {"mean": 0.0, "std": 1.0, "lock_threshold": 1.0, "method": "legacy"}
    mean = float(arr.mean())
    std = float(arr.std()) or 1e-9
    lock = min(float(np.percentile(arr, 99)), mean + sigma_k * std)
    return {
        "mean": mean,
        "std": std,
        "lock_threshold": lock,
        "method": "legacy_in_sample",
    }
