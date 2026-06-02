"""Runtime continuous authentication: score windows and lock on anomaly."""

import os
import collections
import time
from datetime import datetime
from pathlib import Path

import torch
import win32file

MONITOR_LOG = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth" / "monitor.log"

from pipe_client import connect_pipe, iter_lines, parse_event
from features import KeystrokeFeatureExtractor
from normalize import FeatureNormalizer
from model import KeystrokeTransformerAE, WINDOW_SIZE
from training import INFERENCE_STRIDE
from artifacts import (
    profile_exists,
    verify_profile_owner,
    get_model_path,
    get_norm_path,
    load_lock_threshold,
    get_profile_dir,
)
from config import is_paused, get_security_preset
from feature_guards import vector_is_valid
from scoring import DecisionEngine, Action
from session_unlock import SessionUnlockWatcher
from lock_screen import lock_workstation


def load_artifacts():
    if not profile_exists():
        print("No profile found. Run the Continuous Auth app to enroll.")
        raise SystemExit(1)
    if not verify_profile_owner():
        print("Profile belongs to another Windows user. Re-enroll on this account.")
        raise SystemExit(1)

    profile_dir = get_profile_dir()
    normalizer = FeatureNormalizer.load(get_norm_path(profile_dir))
    model = KeystrokeTransformerAE()
    model_path = get_model_path(profile_dir)
    try:
        state = torch.load(model_path, map_location="cpu", weights_only=True)
    except TypeError:
        state = torch.load(model_path, map_location="cpu")
    try:
        model.load_state_dict(state)
    except RuntimeError as e:
        print(
            "Model file does not match this app version. "
            "Open Continuous Auth and run Re-enroll to train a new profile."
        )
        print(f"Details: {e}")
        raise SystemExit(1) from e
    model.eval()
    lock_threshold = load_lock_threshold(profile_dir)
    return model, normalizer, lock_threshold


def score_window(model, window_tensor):
    with torch.no_grad():
        recon = model(window_tensor)
        return torch.mean((window_tensor - recon) ** 2).item()


def _log_monitor(line: str):
    MONITOR_LOG.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(MONITOR_LOG, "a", encoding="utf-8") as f:
        f.write(f"{ts} {line}\n")


def run():
    model, normalizer, lock_threshold = load_artifacts()
    extractor = KeystrokeFeatureExtractor()
    window = collections.deque(maxlen=WINDOW_SIZE)
    engine = DecisionEngine(lock_threshold)
    unlock_watcher = SessionUnlockWatcher()
    keystrokes_since_score = 0

    _log_monitor(
        f"Monitoring started preset={get_security_preset()} "
        f"lock_line={lock_threshold:.6f} stride={INFERENCE_STRIDE}"
    )
    handle = connect_pipe()
    print(f"Connected. Monitoring (preset={get_security_preset()})...\n")

    try:
        for line in iter_lines(handle):
            if is_paused():
                time.sleep(0.5)
                continue

            if unlock_watcher.poll_unlocked():
                engine.reset_after_unlock()
                window.clear()
                extractor.__init__()
                keystrokes_since_score = 0
                _log_monitor("Session unlock — scoring state reset")

            event = parse_event(line)
            if event is None:
                continue
            action, key_code, timestamp = event
            features = extractor.process_event(action, key_code, timestamp)
            if not features:
                continue

            vec = features.as_vector()
            if not vector_is_valid(vec):
                continue

            engine.on_keystroke_feature()
            window.append(normalizer.transform(vec))
            keystrokes_since_score += 1

            if len(window) < WINDOW_SIZE:
                continue
            if keystrokes_since_score < INFERENCE_STRIDE:
                continue
            keystrokes_since_score = 0

            input_tensor = torch.tensor([list(window)], dtype=torch.float32)
            raw_score = score_window(model, input_tensor)
            decision, info = engine.process_score(raw_score)

            log_line = (
                f"raw={raw_score:.6f} ewma={info.get('ewma', 0):.6f} "
                f"line={info.get('threshold', 0):.6f} "
                f"pct={info.get('pct_of_line', 0):.0f}% [{info.get('status')}]"
            )
            print(log_line)
            _log_monitor(log_line)

            if decision == Action.CLEAR_WINDOW:
                print("Anomaly detected — locking workstation.")
                _log_monitor("LOCK triggered")
                lock_workstation()
                window.clear()
                extractor.__init__()
                keystrokes_since_score = 0

            elif decision == Action.WARN:
                warn_path = (
                    Path(os.environ.get("LOCALAPPDATA", "."))
                    / "ContinuousAuth"
                    / "warn.flag"
                )
                warn_path.parent.mkdir(parents=True, exist_ok=True)
                warn_path.write_text(str(time.time()), encoding="utf-8")
                print("Warning: unusual typing pattern detected.")
                _log_monitor("WARN unusual typing")

    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        win32file.CloseHandle(handle)


if __name__ == "__main__":
    run()
