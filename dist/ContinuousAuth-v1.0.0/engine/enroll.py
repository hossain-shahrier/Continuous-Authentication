"""CLI enrollment (power users)."""

import sys
import time

import win32file

from pipe_client import connect_pipe, iter_lines, parse_event
from features import KeystrokeFeatureExtractor
from training import train_profile, save_profile, MIN_VECTORS
from artifacts import get_profile_dir

ENROLL_SECONDS = 180


def collect_vectors():
    extractor = KeystrokeFeatureExtractor()
    vectors = []
    handle = connect_pipe()
    print(f"Connected. Type naturally for ~{ENROLL_SECONDS // 60} minutes...")
    start = time.time()
    try:
        for line in iter_lines(handle):
            if time.time() - start >= ENROLL_SECONDS:
                break
            event = parse_event(line)
            if event is None:
                continue
            action, key_code, timestamp = event
            features = extractor.process_event(action, key_code, timestamp)
            if features:
                vectors.append(features.as_vector())
                if len(vectors) % 25 == 0:
                    print(f"  {len(vectors)} keystrokes ({int(time.time() - start)}s)")
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        win32file.CloseHandle(handle)
    return vectors


def main():
    vectors = collect_vectors()
    if len(vectors) < MIN_VECTORS:
        print(f"Need at least {MIN_VECTORS} keystrokes, got {len(vectors)}.")
        sys.exit(1)

    print(f"\nTraining on {len(vectors)} keystrokes...")
    model, normalizer, cal, _, warn = train_profile(vectors)
    profile_dir = save_profile(vectors, model, normalizer, cal)
    print(f"Saved profile to {profile_dir}")
    print(f"Lock line: {cal['lock_threshold']:.6f} (hold-out p{cal.get('holdout_percentile', 90):.0f})")
    if warn:
        print(f"Note: {warn}")


if __name__ == "__main__":
    main()
