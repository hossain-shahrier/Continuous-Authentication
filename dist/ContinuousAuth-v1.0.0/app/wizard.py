"""Enrollment wizard: welcome, practice passages, optional free typing, train, finish."""

import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QWizard,
    QWizardPage,
    QLabel,
    QVBoxLayout,
    QMessageBox,
    QCheckBox,
    QProgressBar,
    QPushButton,
    QHBoxLayout,
)

APP_DIR = Path(__file__).resolve().parent
ENGINE_DIR = APP_DIR.parent / "engine"
for p in (str(APP_DIR), str(ENGINE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from training import train_profile, save_profile, MIN_VECTORS
from artifacts import get_profile_dir

from collector_manager import CollectorManager, collector_built, ROOT
from pipe_reader_thread import PipeReaderThread
from practice_widget import PracticeWidget, PASSAGES
from startup_task import install_logon_task, stop_background_service, ensure_protection_running
from config import set_startup_enabled, get_preset_config

FREE_TYPING_SECONDS = 60


class WelcomePage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("Set up your profile")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        t = QLabel("Welcome")
        t.setObjectName("appTitle")
        lay.addWidget(t)
        body = QLabel(
            "You'll complete three short typing exercises, then optionally "
            f"type freely for {FREE_TYPING_SECONDS} seconds to capture more of your rhythm.\n\n"
            f"We need at least {MIN_VECTORS} keystrokes for a reliable profile. "
            "We learn timing only — not passwords or message content.\n\n"
            "Windows sign-in stays the same. This adds protection after you've unlocked."
        )
        body.setWordWrap(True)
        body.setObjectName("appSubtitle")
        lay.addWidget(body)


class PrerequisitesPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("Ready check")
        lay = QVBoxLayout(self)
        if collector_built():
            msg = QLabel("System collector is ready.")
            msg.setStyleSheet("color: #059669; font-weight: 500;")
        else:
            msg = QLabel(
                f"Build the collector first:\n{ROOT / 'collector' / 'build.bat'}"
            )
            msg.setStyleSheet("color: #dc2626;")
            msg.setWordWrap(True)
        lay.addWidget(msg)


class PracticePage(QWizardPage):
    def __init__(self, collector: CollectorManager, vectors: list, passages_meta: list):
        super().__init__()
        self.collector = collector
        self.all_vectors = vectors
        self.passages_meta = passages_meta
        self.passage_index = 0
        self.pipe_thread = None
        self.practice_widget = None

        self.setTitle("Typing practice")
        self.setSubTitle("Three short passages")
        self.layout = QVBoxLayout(self)
        self.status = QLabel("Starting collector...")
        self.layout.addWidget(self.status)

    def initializePage(self):
        if not collector_built():
            self.status.setText("Build collector first.")
            return
        stop_background_service()
        if not self.collector.start():
            self.status.setText("Failed to start collector. Try Run as Administrator.")
            return
        self._ensure_pipe_thread()
        self._start_passage(0)

    def _ensure_pipe_thread(self):
        if self.pipe_thread and self.pipe_thread.isRunning():
            return
        self.pipe_thread = PipeReaderThread(self)
        self.pipe_thread.key_press.connect(self._on_key_press)
        self.pipe_thread.key_release.connect(self._on_key_release)
        self.pipe_thread.feature_ready.connect(self._on_feature)
        self.pipe_thread.connected.connect(
            lambda: self.status.setText("Connected — type the highlighted text.")
        )
        self.pipe_thread.error.connect(
            lambda e: self.status.setText(f"Pipe error: {e}")
        )
        self.status.setText("Connecting to collector...")
        self.pipe_thread.start()

    def _on_key_press(self, vk_code: int):
        if self.practice_widget:
            self.practice_widget.on_key_press(vk_code)

    def _on_key_release(self, vk_code: int):
        if self.practice_widget:
            self.practice_widget.on_key_release(vk_code)

    def _start_passage(self, idx: int):
        if self.practice_widget:
            self.layout.removeWidget(self.practice_widget)
            self.practice_widget.deleteLater()
            self.practice_widget = None

        self.passage_index = idx
        if idx >= len(PASSAGES):
            self.status.setText("All passages complete.")
            return

        self.setSubTitle(PASSAGES[idx]["title"])
        self.practice_widget = PracticeWidget(PASSAGES[idx], self)
        self.practice_widget.passage_complete.connect(self._on_passage_done)
        self.layout.addWidget(self.practice_widget)
        if self.pipe_thread and self.pipe_thread.isRunning():
            self.status.setText(
                f"Passage {idx + 1}/{len(PASSAGES)} — type the highlighted text."
            )
        else:
            self._ensure_pipe_thread()

    def _on_feature(self, features):
        self.all_vectors.append(features.as_vector())
        if self.practice_widget:
            self.practice_widget.record_vector()

    def _on_passage_done(self, meta: dict):
        self.passages_meta.append(meta)
        next_idx = self.passage_index + 1
        if next_idx < len(PASSAGES):
            self._start_passage(next_idx)
        else:
            self.status.setText("Practice complete.")
            self.completeChanged.emit()

    def isComplete(self) -> bool:
        return len(self.passages_meta) >= len(PASSAGES)

    def cleanupPage(self):
        if self.pipe_thread:
            self.pipe_thread.stop()
            self.pipe_thread.wait(2000)
            self.pipe_thread = None


class FreeTypingPage(QWizardPage):
    """Optional 60s free typing for enrollment diversity."""

    def __init__(self, collector: CollectorManager, vectors: list, passages_meta: list):
        super().__init__()
        self.collector = collector
        self.all_vectors = vectors
        self.passages_meta = passages_meta
        self.pipe_thread = None
        self._started_at = 0.0
        self._done = False
        self._skipped = False
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)

        self.setTitle("Free typing")
        self.setSubTitle(f"Type anything for {FREE_TYPING_SECONDS} seconds")
        lay = QVBoxLayout(self)
        self.hint = QLabel(
            "Open a document, email, or chat and type naturally — any content. "
            "This improves detection when your daily typing differs from the passages."
        )
        self.hint.setWordWrap(True)
        self.hint.setObjectName("appSubtitle")
        lay.addWidget(self.hint)
        self.status = QLabel("")
        lay.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, FREE_TYPING_SECONDS)
        lay.addWidget(self.bar)
        btn_row = QHBoxLayout()
        self.skip_btn = QPushButton("Skip this step")
        self.skip_btn.setObjectName("ghost")
        self.skip_btn.clicked.connect(self._skip)
        btn_row.addStretch()
        btn_row.addWidget(self.skip_btn)
        lay.addLayout(btn_row)

    def initializePage(self):
        self._done = False
        self._skipped = False
        self._started_at = time.time()
        self.bar.setValue(0)
        self.status.setText(f"Keystrokes collected: {len(self.all_vectors)}")
        if not self.collector.is_running() and collector_built():
            stop_background_service()
            if not self.collector.start():
                self.status.setText("Collector failed to start.")
                return
        self._ensure_pipe_thread()
        self._timer.start()

    def _ensure_pipe_thread(self):
        if self.pipe_thread and self.pipe_thread.isRunning():
            return
        self.pipe_thread = PipeReaderThread(self)
        self.pipe_thread.feature_ready.connect(self._on_feature)
        self.pipe_thread.connected.connect(
            lambda: self.status.setText(
                f"Connected — type anything ({len(self.all_vectors)} keys so far)."
            )
        )
        self.pipe_thread.error.connect(
            lambda e: self.status.setText(f"Pipe error: {e}")
        )
        self.pipe_thread.start()

    def _on_feature(self, features):
        self.all_vectors.append(features.as_vector())
        self.status.setText(f"Keystrokes collected: {len(self.all_vectors)}")

    def _tick(self):
        elapsed = int(time.time() - self._started_at)
        self.bar.setValue(min(elapsed, FREE_TYPING_SECONDS))
        if elapsed >= FREE_TYPING_SECONDS:
            self._finish()

    def _skip(self):
        self._skipped = True
        self._finish()

    def _finish(self):
        if self._done:
            return
        self._done = True
        self._timer.stop()
        if self.pipe_thread:
            self.pipe_thread.stop()
            self.pipe_thread.wait(2000)
            self.pipe_thread = None
        if not self._skipped:
            self.passages_meta.append(
                {
                    "id": "free_typing",
                    "title": "Free typing",
                    "duration_sec": FREE_TYPING_SECONDS,
                    "vectors": len(self.all_vectors),
                }
            )
        self.status.setText(
            f"Done — {len(self.all_vectors)} keystrokes total."
            + ("" if len(self.all_vectors) >= MIN_VECTORS else f" (need {MIN_VECTORS}+)")
        )
        self.completeChanged.emit()

    def isComplete(self) -> bool:
        return self._done

    def cleanupPage(self):
        self._timer.stop()
        if self.pipe_thread:
            self.pipe_thread.stop()
            self.pipe_thread.wait(2000)
            self.pipe_thread = None


class ProcessingPage(QWizardPage):
    def __init__(self, vectors: list, passages_meta: list):
        super().__init__()
        self.vectors = vectors
        self.passages_meta = passages_meta
        self.done_ok = False
        self.setTitle("Saving profile")
        self.setFinalPage(False)
        lay = QVBoxLayout(self)
        self.label = QLabel("Training on your typing samples…")
        self.label.setObjectName("appSubtitle")
        self.label.setWordWrap(True)
        lay.addWidget(self.label)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        lay.addWidget(self.bar)
        self.open_folder_btn = QPushButton("Open profile folder")
        self.open_folder_btn.setObjectName("ghost")
        self.open_folder_btn.setVisible(False)
        self.open_folder_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(get_profile_dir())))
        )
        lay.addWidget(self.open_folder_btn)

    def initializePage(self):
        try:
            if len(self.vectors) < MIN_VECTORS:
                raise ValueError(
                    f"Need at least {MIN_VECTORS} keystrokes, got {len(self.vectors)}. "
                    "Go back and complete free typing, or redo the passages."
                )
            self.label.setText(f"Training on {len(self.vectors)} keystrokes...")
            model, normalizer, cal, _, warn = train_profile(self.vectors)
            save_profile(
                self.vectors,
                model,
                normalizer,
                cal,
                passages=self.passages_meta,
            )
            pct = cal.get("holdout_percentile", get_preset_config()["holdout_percentile"])
            strikes = get_preset_config()["consecutive_strikes"]
            text = (
                f"Profile saved for this Windows account.\n\n"
                f"Trained on {cal.get('train_windows', '?')} windows; "
                f"lock line set from {cal.get('holdout_windows', '?')} hold-out windows.\n\n"
                f"Your lock line: {cal['lock_threshold']:.4f} "
                f"({pct:.0f}th percentile of your normal error).\n\n"
                f"When smoothed score stays above this line for {strikes} checks "
                f"(~{strikes * 10} keystrokes), the PC locks.\n\n"
                f"Saved to:\n{get_profile_dir()}\n"
                f"(threshold.json — not in your browser)"
            )
            if warn:
                text += f"\n\nNote: {warn}"
            self.label.setText(text)
            self.open_folder_btn.setVisible(True)
            self.done_ok = True
        except Exception as e:
            self.label.setText(f"Training failed: {e}")
            self.open_folder_btn.setVisible(False)
            self.done_ok = False
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.completeChanged.emit()

    def isComplete(self) -> bool:
        return self.done_ok


class FinishPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("All set")
        self.setFinalPage(True)
        lay = QVBoxLayout(self)
        done = QLabel("Your profile is saved for this Windows account.")
        done.setObjectName("appSubtitle")
        done.setWordWrap(True)
        lay.addWidget(done)
        self.startup_cb = QCheckBox("Start when I sign in to Windows")
        self.startup_cb.setChecked(True)
        lay.addWidget(self.startup_cb)

    def initializePage(self):
        if self.startup_cb.isChecked():
            ok, msg = install_logon_task()
            set_startup_enabled(ok)
            if not ok:
                QMessageBox.warning(self, "Startup", msg)


class EnrollmentWizard(QWizard):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Set up Continuous Auth")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.resize(520, 560)
        self.vectors: list = []
        self.passages_meta: list = []
        self.collector = CollectorManager()

        self.addPage(WelcomePage())
        self.addPage(PrerequisitesPage())
        self.practice = PracticePage(self.collector, self.vectors, self.passages_meta)
        self.addPage(self.practice)
        self.free_typing = FreeTypingPage(
            self.collector, self.vectors, self.passages_meta
        )
        self.addPage(self.free_typing)
        self.processing = ProcessingPage(self.vectors, self.passages_meta)
        self.addPage(self.processing)
        self.addPage(FinishPage())

    def done(self, result):
        self.collector.stop()
        super().done(result)
