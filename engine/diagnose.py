"""CLI diagnostics: profile calibration, live status, recent monitor log."""

import json
import os
import sys
from pathlib import Path

STATE_DIR = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth"
STATUS_PATH = STATE_DIR / "status.json"
MONITOR_LOG = STATE_DIR / "monitor.log"


def _tail_lines(path: Path, n: int = 20) -> list[str]:
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return lines[-n:]


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from artifacts import (
        profile_exists,
        get_profile_dir,
        load_threshold_calibration,
        load_profile_metadata,
    )
    from config import get_security_preset, get_threshold_multiplier, effective_threshold

    print("=== Continuous Auth Diagnostics ===\n")
    print(f"Preset: {get_security_preset()} · sensitivity: {get_threshold_multiplier():.2f}×")

    if not profile_exists():
        print("\nNo profile enrolled for this Windows user.")
        return

    profile_dir = get_profile_dir()
    print(f"\nProfile: {profile_dir}")

    meta = load_profile_metadata()
    print(f"Enrolled: {meta.get('enrolled_at', '—')} · model v{meta.get('model_version', '?')}")

    try:
        cal = load_threshold_calibration()
    except FileNotFoundError:
        print("No threshold.json found.")
        cal = {}

    lock_line = cal.get("lock_threshold", 0)
    eff = effective_threshold(lock_line)
    print(f"\nLock line (enrolled): {lock_line:.6f}")
    print(f"Effective lock line:   {eff:.6f}")
    print(f"Method: {cal.get('method', 'unknown')}")
    if cal.get("holdout_windows"):
        print(
            f"Hold-out: {cal['holdout_windows']} windows · "
            f"p{cal.get('holdout_percentile', 90):.0f} = {lock_line:.6f}"
        )
        print(f"Hold-out mean/std: {cal.get('holdout_mean', 0):.6f} / {cal.get('holdout_std', 0):.6f}")

    if STATUS_PATH.is_file():
        try:
            st = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
            ewma = st.get("ewma", 0)
            thr = st.get("threshold", eff)
            pct = st.get("pct_of_line", (ewma / thr * 100) if thr else 0)
            print(f"\nLive status ({st.get('status', '—')}):")
            print(f"  Raw: {st.get('raw', 0):.6f} · EWMA: {ewma:.6f}")
            print(f"  vs line: {pct:.0f}% · consecutive high: {st.get('consecutive_high', 0)}")
            if st.get("cooldown_sec"):
                print(f"  Cooldown: {st['cooldown_sec']}s remaining")
        except json.JSONDecodeError:
            print("\nstatus.json is invalid JSON.")
    else:
        print("\nNo live status (inference not running or paused).")

    log_lines = _tail_lines(MONITOR_LOG)
    if log_lines:
        print(f"\nLast {len(log_lines)} monitor.log lines:")
        for line in log_lines:
            print(f"  {line}")
    else:
        print("\nNo monitor.log entries yet.")


if __name__ == "__main__":
    main()
