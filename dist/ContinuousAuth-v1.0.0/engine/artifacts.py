"""Per-Windows-user profile paths and artifact I/O."""

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from windows_user import get_sid_string, get_username, get_machine_name

APP_VERSION = "1.0.0"
MODEL_VERSION = "3"

STATE_DIR = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth"
PROFILES_DIR = STATE_DIR / "profiles"
LEGACY_ARTIFACTS_DIR = Path(__file__).resolve().parent.parent / "artifacts"

PROFILE_JSON = "profile.json"
MODEL_FILE = "model.pt"
NORM_FILE = "norm.json"
THRESHOLD_FILE = "threshold.txt"
THRESHOLD_JSON = "threshold.json"


def get_current_sid() -> str:
    return get_sid_string()


def get_profile_dir(sid: str | None = None) -> Path:
    sid = sid or get_current_sid()
    return PROFILES_DIR / sid


def get_model_path(profile_dir: Path | None = None) -> Path:
    return (profile_dir or get_profile_dir()) / MODEL_FILE


def get_norm_path(profile_dir: Path | None = None) -> Path:
    return (profile_dir or get_profile_dir()) / NORM_FILE


def get_threshold_path(profile_dir: Path | None = None) -> Path:
    return (profile_dir or get_profile_dir()) / THRESHOLD_FILE


def get_threshold_json_path(profile_dir: Path | None = None) -> Path:
    return (profile_dir or get_profile_dir()) / THRESHOLD_JSON


def get_profile_json_path(profile_dir: Path | None = None) -> Path:
    return (profile_dir or get_profile_dir()) / PROFILE_JSON


def _has_threshold(profile_dir: Path) -> bool:
    return get_threshold_json_path(profile_dir).is_file() or get_threshold_path(
        profile_dir
    ).is_file()


def profile_exists(sid: str | None = None) -> bool:
    d = get_profile_dir(sid)
    return (
        (d / MODEL_FILE).is_file()
        and (d / NORM_FILE).is_file()
        and _has_threshold(d)
    )


def artifacts_exist() -> bool:
    migrate_legacy_artifacts()
    return profile_exists()


def migrate_legacy_artifacts():
    if not LEGACY_ARTIFACTS_DIR.is_dir():
        return
    legacy_model = LEGACY_ARTIFACTS_DIR / MODEL_FILE
    if not legacy_model.is_file():
        return
    profile_dir = get_profile_dir()
    if profile_exists():
        return
    profile_dir.mkdir(parents=True, exist_ok=True)
    for name in (MODEL_FILE, NORM_FILE, THRESHOLD_FILE):
        src = LEGACY_ARTIFACTS_DIR / name
        if src.is_file():
            shutil.copy2(src, profile_dir / name)
    meta = {
        "windows_username": get_username(),
        "windows_sid": get_current_sid(),
        "machine_name": get_machine_name(),
        "enrolled_at": datetime.now(timezone.utc).isoformat(),
        "app_version": APP_VERSION,
        "model_version": MODEL_VERSION,
        "passages": [],
        "aggregate": {"total_keystrokes": 0, "migrated_from_legacy": True},
    }
    get_profile_json_path(profile_dir).write_text(
        json.dumps(meta, indent=2), encoding="utf-8"
    )


def load_threshold_calibration(profile_dir: Path | None = None) -> dict:
    profile_dir = profile_dir or get_profile_dir()
    json_path = get_threshold_json_path(profile_dir)
    if json_path.is_file():
        return json.loads(json_path.read_text(encoding="utf-8"))
    # Migrate from threshold.txt
    txt_path = get_threshold_path(profile_dir)
    if txt_path.is_file():
        val = float(txt_path.read_text(encoding="utf-8").strip())
        return {
            "mean": val * 0.7,
            "std": val * 0.2,
            "p95": val,
            "p99": val * 1.1,
            "lock_threshold": val,
        }
    raise FileNotFoundError("No threshold calibration found")


def load_lock_threshold(profile_dir: Path | None = None) -> float:
    return float(load_threshold_calibration(profile_dir)["lock_threshold"])


def save_threshold_calibration(cal: dict, profile_dir: Path | None = None):
    profile_dir = profile_dir or get_profile_dir()
    profile_dir.mkdir(parents=True, exist_ok=True)
    get_threshold_json_path(profile_dir).write_text(
        json.dumps(cal, indent=2), encoding="utf-8"
    )
    get_threshold_path(profile_dir).write_text(
        f"{cal['lock_threshold']}\n", encoding="utf-8"
    )


def load_threshold(profile_dir: Path | None = None) -> float:
    return load_lock_threshold(profile_dir)


def save_threshold(value: float, profile_dir: Path | None = None):
    profile_dir = profile_dir or get_profile_dir()
    try:
        cal = load_threshold_calibration(profile_dir)
    except FileNotFoundError:
        cal = {"mean": value * 0.7, "std": value * 0.2, "p95": value, "p99": value * 1.1}
    cal["lock_threshold"] = value
    save_threshold_calibration(cal, profile_dir)


def load_profile_metadata(profile_dir: Path | None = None) -> dict:
    path = get_profile_json_path(profile_dir)
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_profile_metadata(metadata: dict, profile_dir: Path | None = None):
    profile_dir = profile_dir or get_profile_dir()
    profile_dir.mkdir(parents=True, exist_ok=True)
    get_profile_json_path(profile_dir).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )


def verify_profile_owner() -> bool:
    migrate_legacy_artifacts()
    if not profile_exists():
        return False
    meta = load_profile_metadata()
    enrolled_sid = meta.get("windows_sid")
    if enrolled_sid and enrolled_sid != get_current_sid():
        return False
    return True


def build_default_metadata(passages: list | None = None, aggregate: dict | None = None) -> dict:
    return {
        "windows_username": get_username(),
        "windows_sid": get_current_sid(),
        "machine_name": get_machine_name(),
        "enrolled_at": datetime.now(timezone.utc).isoformat(),
        "app_version": APP_VERSION,
        "model_version": MODEL_VERSION,
        "passages": passages or [],
        "aggregate": aggregate or {},
    }
