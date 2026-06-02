"""Typing practice passage UI."""

import time

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QLabel,
    QProgressBar,
    QHBoxLayout,
    QFrame,
)

from keymap_us import vk_to_char, chars_match, is_ignorable_vk

PASSAGES = [
    {
        "id": "home_row",
        "title": "1 · Warm up",
        "text": "the quick brown fox jumps over the lazy dog",
    },
    {
        "id": "mixed_words",
        "title": "2 · Mixed text",
        "text": "stream every keystroke timing with precision and calm focus today",
    },
    {
        "id": "symbols",
        "title": "3 · Numbers and symbols",
        "text": "user 42 verified at 09:30 - rhythm test 100 percent local",
    },
]


class PracticeWidget(QWidget):
    passage_complete = Signal(dict)

    def __init__(self, passage: dict, parent=None):
        super().__init__(parent)
        self.passage = passage
        self.text = passage["text"]
        self.steps = [ch for ch in self.text if ch != "\n"]
        self.index = 0
        self.correct = 0
        self.attempts = 0
        self.start_time = None
        self.vectors_count = 0
        self._keys_down: set[int] = set()
        self._last_release_vk: int | None = None
        self._last_release_time: float = 0.0

        layout = QVBoxLayout(self)
        layout.setSpacing(14)

        self.title_label = QLabel(passage["title"])
        self.title_label.setObjectName("appSubtitle")
        layout.addWidget(self.title_label)

        typing_card = QFrame()
        typing_card.setObjectName("typingCard")
        card_lay = QVBoxLayout(typing_card)
        self.prompt_label = QLabel()
        self.prompt_label.setObjectName("typingPrompt")
        self.prompt_label.setWordWrap(True)
        card_lay.addWidget(self.prompt_label)
        layout.addWidget(typing_card)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.accuracy_label = QLabel("Accuracy —")
        self.accuracy_label.setObjectName("statChip")
        self.wpm_label = QLabel("WPM —")
        self.wpm_label.setObjectName("statChip")
        self.progress_label = QLabel("0%")
        self.progress_label.setObjectName("statChip")
        chips.addWidget(self.accuracy_label)
        chips.addWidget(self.wpm_label)
        chips.addStretch()
        chips.addWidget(self.progress_label)
        layout.addLayout(chips)

        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setMaximum(len(self.steps) or 1)
        layout.addWidget(self.progress_bar)

        hint = QLabel(
            "Type each character once at a normal pace. "
            "Focus on this line — do not hold keys (avoids double letters)."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._refresh_prompt()

    def _refresh_prompt(self):
        if self.index >= len(self.steps):
            self.prompt_label.setText("Done!")
            return
        done = self.text[: self.index]
        current_ch = self.steps[self.index]
        rest = self.text[self.index + 1 :]
        html = (
            f'<span style="color:#9ca3af;">{done}</span>'
            f'<span style="color:#2563eb;font-weight:600;">{current_ch}</span>'
            f'<span style="color:#374151;">{rest}</span>'
        )
        self.prompt_label.setText(html)

    def record_vector(self):
        self.vectors_count += 1

    def on_key_press(self, vk_code: int):
        if is_ignorable_vk(vk_code):
            return
        self._keys_down.add(vk_code)

    def on_key_release(self, vk_code: int):
        if is_ignorable_vk(vk_code):
            self._keys_down.discard(vk_code)
            return

        if vk_code not in self._keys_down:
            return
        self._keys_down.discard(vk_code)

        now = time.time()
        if (
            self._last_release_vk == vk_code
            and (now - self._last_release_time) < 0.08
        ):
            return
        self._last_release_vk = vk_code
        self._last_release_time = now

        if self.start_time is None:
            self.start_time = now
        if self.index >= len(self.steps):
            return

        typed = vk_to_char(vk_code)
        if typed is None:
            return

        expected = self.steps[self.index]
        self.attempts += 1

        if chars_match(typed, expected):
            self.correct += 1
            self.index += 1
            self._refresh_prompt()
            self.progress_bar.setValue(self.index)
            pct = int(100 * self.index / max(len(self.steps), 1))
            self.progress_label.setText(f"{pct}%")
            acc = 100.0 * self.correct / max(self.attempts, 1)
            self.accuracy_label.setText(f"Accuracy {acc:.0f}%")
            elapsed = time.time() - self.start_time
            if elapsed > 0:
                words = self.index / 5.0
                wpm = words / (elapsed / 60.0)
                self.wpm_label.setText(f"WPM {wpm:.0f}")

            if self.index >= len(self.steps):
                self._finish()

    def _finish(self):
        elapsed = max(time.time() - (self.start_time or time.time()), 0.1)
        words = len(self.text) / 5.0
        self.passage_complete.emit(
            {
                "id": self.passage["id"],
                "title": self.passage["title"],
                "target_chars": len(self.text),
                "completed_chars": self.index,
                "accuracy_pct": round(100.0 * self.correct / max(self.attempts, 1), 1),
                "duration_sec": round(elapsed, 1),
                "wpm": round(words / (elapsed / 60.0), 1),
                "keystrokes": self.vectors_count,
            }
        )
