"""Keystroke timing feature extraction from raw pipe events."""

from dataclasses import dataclass
from typing import Optional


@dataclass
class KeystrokeFeatures:
    hold_time: int
    flight_time: int
    press_to_press: int
    press_to_release: int

    def as_vector(self):
        return [
            self.hold_time,
            self.flight_time,
            self.press_to_press,
            self.press_to_release,
        ]


class KeystrokeFeatureExtractor:
    def __init__(self):
        self.pending = {}
        self.prev_press_ts: Optional[int] = None
        self.prev_release_ts: Optional[int] = None

    def process_event(
        self, action: str, key_code: int, timestamp: int
    ) -> Optional[KeystrokeFeatures]:
        if action == "PRESS":
            flight_time = (
                timestamp - self.prev_release_ts
                if self.prev_release_ts is not None
                else 0
            )
            press_to_press = (
                timestamp - self.prev_press_ts
                if self.prev_press_ts is not None
                else 0
            )
            prior_press_ts = self.prev_press_ts
            self.pending[key_code] = {
                "press_ts": timestamp,
                "flight_time": flight_time,
                "press_to_press": press_to_press,
                "prior_press_ts": prior_press_ts,
            }
            self.prev_press_ts = timestamp
            return None

        if action == "RELEASE":
            pending = self.pending.pop(key_code, None)
            if pending is None:
                return None

            press_ts = pending["press_ts"]
            hold_time = timestamp - press_ts
            prior_press_ts = pending.get("prior_press_ts")
            press_to_release = (
                timestamp - prior_press_ts
                if prior_press_ts is not None
                else 0
            )
            self.prev_release_ts = timestamp

            return KeystrokeFeatures(
                hold_time=hold_time,
                flight_time=pending["flight_time"],
                press_to_press=pending["press_to_press"],
                press_to_release=press_to_release,
            )

        return None
