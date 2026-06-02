"""System tray icon and menu."""

import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QColor, QPixmap, QPainter, QCursor
from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QMessageBox

APP_DIR = Path(__file__).resolve().parent
ENGINE_DIR = APP_DIR.parent / "engine"
for p in (str(APP_DIR), str(ENGINE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from artifacts import profile_exists, verify_profile_owner
from config import is_paused, set_paused
from startup_task import start_background_service, stop_background_service

WARN_FLAG = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth" / "warn.flag"


def _make_icon(color: QColor) -> QIcon:
    px = QPixmap(32, 32)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setBrush(color)
    p.setPen(Qt.NoPen)
    p.drawEllipse(4, 4, 24, 24)
    p.end()
    return QIcon(px)


class TrayController(QSystemTrayIcon):
    def __init__(self, app, main_window=None):
        super().__init__()
        self._app = app
        self._main_window = main_window
        self._update_icon()

        self._menu = QMenu()
        self._menu.setTitle("Continuous Auth")

        self.action_open = QAction("Open Continuous Auth")
        self.action_open.triggered.connect(self._open_main_window)
        self._menu.addAction(self.action_open)

        self.action_settings = QAction("Settings…")
        self.action_settings.triggered.connect(self._open_settings)
        self._menu.addAction(self.action_settings)

        self.action_enroll = QAction("Set up typing profile…")
        self.action_enroll.triggered.connect(self._open_wizard)
        self._menu.addAction(self.action_enroll)

        self._menu.addSeparator()

        self.action_pause = QAction("Pause monitoring")
        self.action_pause.setCheckable(True)
        self.action_pause.setChecked(is_paused())
        self.action_pause.toggled.connect(self._toggle_pause)
        self._menu.addAction(self.action_pause)

        self.action_start = QAction("Start background protection")
        self.action_start.triggered.connect(self._start_service)
        self._menu.addAction(self.action_start)

        self.action_stop = QAction("Stop background protection")
        self.action_stop.triggered.connect(self._stop_service)
        self._menu.addAction(self.action_stop)

        self._menu.addSeparator()

        self.action_quit = QAction("Quit")
        self.action_quit.triggered.connect(self._quit)
        self._menu.addAction(self.action_quit)

        self.setContextMenu(self._menu)
        self.activated.connect(self._on_activated)
        self.setToolTip("Continuous Auth — double-click to open")

        self._warn_timer = QTimer(self)
        self._warn_timer.setInterval(3000)
        self._warn_timer.timeout.connect(self._check_warn_flag)
        self._warn_timer.start()

        if not QSystemTrayIcon.isSystemTrayAvailable():
            QMessageBox.critical(
                None,
                "Continuous Auth",
                "System tray is not available on this session.",
            )
        self.show()

    def _check_warn_flag(self):
        if not WARN_FLAG.is_file() or is_paused():
            return
        try:
            WARN_FLAG.unlink()
        except OSError:
            return
        self.showMessage(
            "Continuous Auth",
            "Unusual typing detected. If this is you, ignore; a lock may follow if it continues.",
            QSystemTrayIcon.MessageIcon.Warning,
            6000,
        )
        if self._main_window:
            self._main_window.refresh_status()

    def _status(self) -> str:
        if not profile_exists() or not verify_profile_owner():
            return "not_enrolled"
        if is_paused():
            return "paused"
        return "protected"

    def _update_icon(self):
        s = self._status()
        if s == "protected":
            self.setIcon(_make_icon(QColor(5, 150, 105)))
            self.setToolTip("Continuous Auth — Protected (right-click for menu)")
        elif s == "paused":
            self.setIcon(_make_icon(QColor(217, 119, 6)))
            self.setToolTip("Continuous Auth — Paused")
        else:
            self.setIcon(_make_icon(QColor(156, 163, 175)))
            self.setToolTip("Continuous Auth — Not enrolled")

    def _show_context_menu(self):
        self.action_pause.setChecked(is_paused())
        self._menu.popup(QCursor.pos())

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.Context:
            self._show_context_menu()
        elif reason == QSystemTrayIcon.DoubleClick:
            self._open_main_window()

    def _open_main_window(self):
        if self._main_window:
            self._main_window.show()
            self._main_window.raise_()
            self._main_window.activateWindow()
            self._main_window.refresh_status()

    def _open_wizard(self):
        if self._main_window:
            self._main_window.open_wizard()

    def _open_settings(self):
        if self._main_window:
            self._main_window.open_settings()

    def _toggle_pause(self, checked: bool):
        set_paused(checked)
        self._update_icon()
        if self._main_window:
            self._main_window.refresh_status()

    def _start_service(self):
        if not profile_exists():
            QMessageBox.information(
                None,
                "Continuous Auth",
                "Complete Setup / Re-enroll first.",
            )
            return
        set_paused(False)
        start_background_service()
        self._update_icon()
        if self._main_window:
            self._main_window.refresh_status()
        self.showMessage("Continuous Auth", "Background protection started.", 3000)

    def _stop_service(self):
        stop_background_service()
        self._update_icon()
        if self._main_window:
            self._main_window.refresh_status()

    def _quit(self):
        stop_background_service()
        if self._main_window:
            self._main_window.close()
        self._app.quit()
