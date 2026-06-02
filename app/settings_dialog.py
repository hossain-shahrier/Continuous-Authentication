"""Settings dialog."""

import sys
import subprocess
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QSlider,
    QComboBox,
    QCheckBox,
    QPushButton,
    QDialogButtonBox,
    QFrame,
)

APP_DIR = Path(__file__).resolve().parent
ENGINE_DIR = APP_DIR.parent / "engine"
for p in (str(APP_DIR), str(ENGINE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from artifacts import load_lock_threshold, load_threshold_calibration, get_profile_dir, profile_exists
from config import (
    get_security_preset,
    set_security_preset,
    SECURITY_PRESETS,
    get_threshold_multiplier,
    set_threshold_multiplier,
    is_paused,
    set_paused,
    is_startup_enabled,
    set_startup_enabled,
    effective_threshold,
    STATE_DIR,
)
from startup_task import install_logon_task, uninstall_logon_task

PRESET_LABELS = {
    "relaxed": "Relaxed — fewer false locks",
    "balanced": "Balanced (recommended)",
    "strict": "Strict — faster lock on impostors",
}


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.setSpacing(16)
        lay.setContentsMargins(24, 24, 24, 20)

        title = QLabel("Settings")
        title.setObjectName("appTitle")
        lay.addWidget(title)

        explain = QLabel(
            "The lock line is saved on disk when you enroll "
            f"(%LOCALAPPDATA%\\ContinuousAuth\\profiles\\…\\threshold.json). "
            "It is not stored in your browser."
        )
        explain.setWordWrap(True)
        explain.setObjectName("muted")
        lay.addWidget(explain)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(12)

        cl.addWidget(QLabel("Security preset"))
        self.preset_combo = QComboBox()
        for key in ("relaxed", "balanced", "strict"):
            self.preset_combo.addItem(PRESET_LABELS[key], key)
        idx = self.preset_combo.findData(get_security_preset())
        if idx >= 0:
            self.preset_combo.setCurrentIndex(idx)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        cl.addWidget(self.preset_combo)
        self.preset_hint = QLabel()
        self.preset_hint.setWordWrap(True)
        self.preset_hint.setObjectName("muted")
        cl.addWidget(self.preset_hint)
        self._update_preset_hint()

        if profile_exists():
            cal = load_threshold_calibration()
            base = load_lock_threshold()
            eff = effective_threshold(base)
            method = cal.get("method", "—")
            holdout = cal.get("holdout_windows", "—")
            pct = cal.get("holdout_percentile", cal.get("holdout_p90", "—"))
            cl.addWidget(
                QLabel(
                    f"Enrolled lock line: {base:.4f} · effective {eff:.4f}\n"
                    f"Calibration: {method} · hold-out windows: {holdout} · "
                    f"percentile: {pct}"
                )
            )
            row = QHBoxLayout()
            cl.addWidget(QLabel("Sensitivity (multiplies lock line)"))
            self.th_slider = QSlider(Qt.Horizontal)
            self.th_slider.setRange(50, 200)
            self.th_slider.setValue(int(get_threshold_multiplier() * 100))
            self.th_label = QLabel(f"{get_threshold_multiplier():.2f}×")
            self.th_label.setObjectName("statChip")
            row.addWidget(self.th_slider)
            row.addWidget(self.th_label)
            cl.addLayout(row)
            self.th_slider.valueChanged.connect(
                lambda v: self.th_label.setText(f"{v / 100:.2f}×")
            )
            cl.addWidget(
                QLabel("Re-enroll to recalculate the lock line for a new preset.")
            )
        else:
            cl.addWidget(QLabel("Enroll a typing profile first."))
            self.th_slider = None

        lay.addWidget(card)

        self.pause_cb = QCheckBox("Pause monitoring")
        self.pause_cb.setChecked(is_paused())
        lay.addWidget(self.pause_cb)

        self.startup_cb = QCheckBox("Start when I sign in to Windows")
        self.startup_cb.setChecked(is_startup_enabled())
        lay.addWidget(self.startup_cb)

        links = QHBoxLayout()
        for text, path in (
            ("Logs", STATE_DIR),
            ("Profile", get_profile_dir()),
        ):
            b = QPushButton(text)
            b.setObjectName("ghost")
            b.clicked.connect(lambda checked, p=path: subprocess.Popen(["explorer", str(p)]))
            links.addWidget(b)
        diag = QPushButton("Run diagnostics")
        diag.setObjectName("ghost")
        diag.clicked.connect(self._run_diagnose)
        links.addWidget(diag)
        links.addStretch()
        lay.addLayout(links)

        lay.addStretch()

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        save_btn = buttons.button(QDialogButtonBox.Save)
        if save_btn:
            save_btn.setObjectName("primary")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _run_diagnose(self):
        import subprocess

        root = Path(__file__).resolve().parent.parent
        script = root / "engine" / "diagnose.py"
        subprocess.Popen(
            ["cmd", "/c", "start", "cmd", "/k", f'python "{script}"'],
            cwd=str(root),
        )

    def _on_preset_changed(self):
        self._update_preset_hint()

    def _update_preset_hint(self):
        key = self.preset_combo.currentData()
        cfg = SECURITY_PRESETS.get(key, SECURITY_PRESETS["balanced"])
        self.preset_hint.setText(
            f"Hold-out percentile {cfg['holdout_percentile']}, "
            f"lock after {cfg['consecutive_strikes']} consecutive high scores, "
            f"cooldown {cfg['cooldown_sec']}s after lock, "
            f"warm-up {cfg['warmup_windows']} windows after start/unlock."
        )

    def _save(self):
        set_security_preset(self.preset_combo.currentData())
        if profile_exists() and self.th_slider is not None:
            set_threshold_multiplier(self.th_slider.value() / 100.0)
        set_paused(self.pause_cb.isChecked())
        if self.startup_cb.isChecked():
            ok, _ = install_logon_task()
            set_startup_enabled(ok)
        else:
            uninstall_logon_task()
            set_startup_enabled(False)
        self.accept()
