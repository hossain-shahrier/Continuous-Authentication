"""Main application window — primary UI."""

import json
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QSystemTrayIcon,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QMessageBox,
    QSizePolicy,
    QProgressBar,
)

APP_DIR = Path(__file__).resolve().parent
ENGINE_DIR = APP_DIR.parent / "engine"
for p in (str(APP_DIR), str(ENGINE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from artifacts import (
    profile_exists,
    verify_profile_owner,
    load_profile_metadata,
    get_profile_dir,
    load_lock_threshold,
)
from config import is_paused, is_startup_enabled, set_paused, get_security_preset, effective_threshold
from startup_task import (
    stop_background_service,
    is_collector_running,
    ensure_protection_running,
    read_service_log_tail,
)

from wizard import EnrollmentWizard
from settings_dialog import SettingsDialog

STATUS_PATH = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth" / "status.json"
WARN_FLAG = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth" / "warn.flag"
REENROLL_HINT_PATH = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth" / "reenroll_hint.sent"
WATCH_REENROLL_SEC = 15 * 60


class MainWindow(QMainWindow):
    def __init__(self, tray=None):
        super().__init__()
        self._tray = tray
        self._wizard = None
        self._watch_accum_sec = 0.0
        self._last_watch_tick = None
        self.setWindowTitle("Continuous Auth")
        self.setMinimumSize(440, 440)
        self.resize(480, 520)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setSpacing(20)
        root.setContentsMargins(28, 28, 28, 24)

        header = QVBoxLayout()
        header.setSpacing(4)
        title = QLabel("Continuous Auth")
        title.setObjectName("appTitle")
        header.addWidget(title)
        subtitle = QLabel("Typing rhythm verification for Windows")
        subtitle.setObjectName("appSubtitle")
        header.addWidget(subtitle)
        root.addLayout(header)

        self.card = QFrame()
        self.card.setObjectName("card")
        card_lay = QVBoxLayout(self.card)
        card_lay.setSpacing(8)
        card_lay.setContentsMargins(20, 18, 20, 18)

        self.status_badge = QLabel()
        self.status_badge.setObjectName("statusBadge")
        card_lay.addWidget(self.status_badge)

        self.status_detail = QLabel()
        self.status_detail.setObjectName("statusDetail")
        self.status_detail.setWordWrap(True)
        card_lay.addWidget(self.status_detail)

        self.monitor_row = QFrame()
        mon_lay = QVBoxLayout(self.monitor_row)
        mon_lay.setContentsMargins(0, 8, 0, 0)
        mon_lay.setSpacing(6)
        self.score_bar = QProgressBar()
        self.score_bar.setRange(0, 150)
        self.score_bar.setFormat("%p% of lock line")
        self.score_bar.setTextVisible(True)
        mon_lay.addWidget(self.score_bar)
        self.score_label = QLabel()
        self.score_label.setObjectName("muted")
        self.lock_line_label = QLabel()
        self.lock_line_label.setObjectName("muted")
        self.monitor_state = QLabel()
        self.monitor_state.setObjectName("statChip")
        mon_lay.addWidget(self.score_label)
        mon_lay.addWidget(self.lock_line_label)
        mon_lay.addWidget(self.monitor_state)
        card_lay.addWidget(self.monitor_row)
        self.monitor_row.setVisible(False)
        root.addWidget(self.card)

        self.btn_primary = QPushButton()
        self.btn_primary.setObjectName("primary")
        self.btn_primary.setMinimumHeight(44)
        self.btn_primary.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.btn_primary.clicked.connect(self._on_primary)
        root.addWidget(self.btn_primary)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_reenroll = QPushButton("Re-enroll")
        self.btn_reenroll.setObjectName("ghost")
        self.btn_reenroll.clicked.connect(self.open_wizard)
        row.addWidget(self.btn_reenroll)
        self.btn_settings = QPushButton("Settings")
        self.btn_settings.setObjectName("ghost")
        self.btn_settings.clicked.connect(self.open_settings)
        row.addWidget(self.btn_settings)
        row.addStretch()
        self.btn_tray = QPushButton("Hide to tray")
        self.btn_tray.setObjectName("ghost")
        self.btn_tray.clicked.connect(self.hide_to_tray)
        row.addWidget(self.btn_tray)
        root.addLayout(row)

        root.addStretch()

        foot = QLabel("Only key timing is recorded — never what you type.")
        foot.setObjectName("muted")
        foot.setWordWrap(True)
        root.addWidget(foot)

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(2000)
        self._status_timer.timeout.connect(self._poll_monitor_status)
        self._status_timer.start()

        self.refresh_status()

    def _on_primary(self):
        if not profile_exists() or not verify_profile_owner():
            self.open_wizard()
        elif is_paused():
            set_paused(False)
            self._start_protection()
            self.refresh_status()
        else:
            stop_background_service()
            set_paused(True)
            self.refresh_status()

    def _poll_monitor_status(self):
        if not profile_exists() or is_paused():
            self.monitor_row.setVisible(False)
            return

        self._check_warn_flag()

        if not STATUS_PATH.is_file():
            self.monitor_row.setVisible(False)
            return

        try:
            data = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return

        self.monitor_row.setVisible(True)
        raw = data.get("raw", 0) or 0
        ewma = data.get("ewma", 0) or 0
        thr = data.get("threshold", 0) or 0
        status = data.get("status", "—")
        cooldown = data.get("cooldown_sec", 0)
        pct = data.get("pct_of_line")
        if pct is None and thr > 0:
            pct = ewma / thr * 100
        pct = min(150, max(0, float(pct or 0)))

        self.score_bar.setValue(int(pct))
        self.score_label.setText(f"Score (EWMA): {ewma:.4f} · last window: {raw:.4f}")
        try:
            base = load_lock_threshold()
            eff = effective_threshold(base)
            self.lock_line_label.setText(
                f"Lock line: {eff:.4f} (enrolled {base:.4f}) · "
                f"profile: …\\profiles\\…\\threshold.json"
            )
            self.lock_line_label.setToolTip(str(get_profile_dir() / "threshold.json"))
        except Exception:
            self.lock_line_label.setText(f"Lock line: {thr:.4f}")

        extra = []
        if cooldown:
            extra.append(f"cooldown {cooldown}s")
        ch = data.get("consecutive_high", 0)
        if ch:
            extra.append(f"strikes {ch}")
        extra_s = " · ".join(extra)
        self.monitor_state.setText(
            f"Monitor: {status}" + (f" · {extra_s}" if extra_s else "")
        )

        if status == "Watch":
            import time

            now = time.time()
            if self._last_watch_tick is not None:
                self._watch_accum_sec += now - self._last_watch_tick
            self._last_watch_tick = now
            if (
                self._watch_accum_sec >= WATCH_REENROLL_SEC
                and not REENROLL_HINT_PATH.is_file()
            ):
                REENROLL_HINT_PATH.parent.mkdir(parents=True, exist_ok=True)
                REENROLL_HINT_PATH.write_text("1", encoding="utf-8")
                if self._tray:
                    self._tray.showMessage(
                        "Continuous Auth",
                        "Unusual typing has persisted. Consider re-enrolling.",
                        QSystemTrayIcon.MessageIcon.Warning,
                        8000,
                    )
        else:
            self._last_watch_tick = None

    def _check_warn_flag(self):
        if not WARN_FLAG.is_file():
            return
        try:
            WARN_FLAG.unlink()
        except OSError:
            return
        if self._tray:
            self._tray.showMessage(
                "Continuous Auth",
                "Unusual typing detected — lock follows if it continues.",
                QSystemTrayIcon.MessageIcon.Warning,
                6000,
            )

    def refresh_status(self):
        if not profile_exists() or not verify_profile_owner():
            self.status_badge.setText("Not set up")
            self.status_badge.setStyleSheet("color: #dc2626;")
            self.status_detail.setText(
                "Complete a short typing practice to enable protection."
            )
            self.btn_primary.setText("Set up typing profile")
            self.btn_primary.setEnabled(True)
            self.btn_reenroll.setVisible(False)
            self.monitor_row.setVisible(False)
        elif is_paused():
            meta = load_profile_metadata()
            user = meta.get("windows_username", "—")
            self.status_badge.setText("Paused")
            self.status_badge.setStyleSheet("color: #d97706;")
            self.status_detail.setText(f"Signed in as {user}. Monitoring is off.")
            self.btn_primary.setText("Turn protection on")
            self.btn_primary.setEnabled(True)
            self.btn_reenroll.setVisible(True)
            self.monitor_row.setVisible(False)
        else:
            meta = load_profile_metadata()
            user = meta.get("windows_username", "—")
            signin = "On" if is_startup_enabled() else "Off"
            self.status_badge.setText("Protected")
            self.status_badge.setStyleSheet("color: #059669;")
            mon = "active" if is_collector_running() else "not running — click Turn protection on"
            self.status_detail.setText(
                f"Signed in as {user} · Start at sign-in: {signin}\n"
                f"Background monitor: {mon}"
            )
            self.btn_primary.setText("Turn protection off")
            self.btn_primary.setEnabled(True)
            self.btn_reenroll.setVisible(True)
            self._poll_monitor_status()

        if self._tray:
            self._tray._update_icon()

    def _start_protection(self):
        ok, msg = ensure_protection_running(15.0)
        if not ok:
            tail = read_service_log_tail(6)
            detail = f"\n\n{msg}"
            if tail:
                detail += f"\n\nRecent log:\n{tail}"
            QMessageBox.warning(self, "Continuous Auth", detail)

    def open_wizard(self):
        if self._wizard and self._wizard.isVisible():
            self._wizard.raise_()
            self._wizard.activateWindow()
            return
        REENROLL_HINT_PATH.unlink(missing_ok=True)
        self._watch_accum_sec = 0.0
        self._wizard = EnrollmentWizard(self)
        self._wizard.setWindowModality(Qt.ApplicationModal)
        self._wizard.finished.connect(self._on_wizard_done)
        self._wizard.show()

    def _on_wizard_done(self, result):
        self.refresh_status()
        if result and profile_exists():
            set_paused(False)
            stop_background_service()
            time.sleep(0.5)
            ok, err = ensure_protection_running(18.0)
            self.refresh_status()
            if ok:
                QMessageBox.information(
                    self, "Done", "Your profile is saved. Protection is on."
                )
            else:
                QMessageBox.warning(
                    self,
                    "Profile saved",
                    f"Your profile was saved, but protection did not start.\n\n{err}\n\n"
                    "Click Turn protection on after fixing the issue.",
                )

    def open_settings(self):
        dlg = SettingsDialog(self)
        if dlg.exec():
            self.refresh_status()

    def hide_to_tray(self):
        self.hide()
        if self._tray:
            self._tray.showMessage(
                "Continuous Auth",
                "Running in the tray. Double-click the icon to reopen.",
                QSystemTrayIcon.MessageIcon.Information,
                3500,
            )

    def closeEvent(self, event):
        event.ignore()
        self.hide_to_tray()
