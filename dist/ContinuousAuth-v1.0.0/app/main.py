"""Continuous Auth desktop application entry point."""

import os
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
ENGINE_DIR = ROOT / "engine"
for p in (str(APP_DIR), str(ENGINE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.chdir(ROOT)

from artifacts import profile_exists, migrate_legacy_artifacts, verify_profile_owner
from startup_task import ensure_protection_running, read_service_log_tail
from config import is_paused

from main_window import MainWindow
from tray import TrayController


def load_styles(app: QApplication):
    qss = APP_DIR / "styles.qss"
    if qss.is_file():
        app.setStyleSheet(qss.read_text(encoding="utf-8"))


def acquire_single_instance() -> bool:
    lock = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth" / "app.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    if lock.is_file():
        try:
            pid = int(lock.read_text(encoding="utf-8").strip())
            os.kill(pid, 0)
            return False
        except (OSError, ValueError):
            pass
    lock.write_text(str(os.getpid()), encoding="utf-8")
    return True


def release_single_instance():
    lock = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth" / "app.lock"
    try:
        if lock.is_file() and lock.read_text(encoding="utf-8").strip() == str(os.getpid()):
            lock.unlink(missing_ok=True)
    except OSError:
        pass


def main():
    if not acquire_single_instance():
        QMessageBox.warning(
            None,
            "Continuous Auth",
            "Another instance is already running.\n"
            "Check the system tray or end the other process.",
        )
        return 1

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("Continuous Auth")
    app.setQuitOnLastWindowClosed(False)
    load_styles(app)

    migrate_legacy_artifacts()

    window = MainWindow()
    tray = TrayController(app, main_window=window)
    window._tray = tray

    window.show()
    window.raise_()
    window.activateWindow()

    if profile_exists() and verify_profile_owner() and not is_paused():
        ok, msg = ensure_protection_running(15.0)
        if not ok:
            tail = read_service_log_tail(6)
            detail = msg + (f"\n\nRecent log:\n{tail}" if tail else "")
            QMessageBox.warning(window, "Continuous Auth", detail)
    else:
        QMessageBox.information(
            window,
            "Set up",
            "Complete the short typing setup to turn on protection.",
        )
        window.open_wizard()

    code = app.exec()
    release_single_instance()
    return code


if __name__ == "__main__":
    sys.exit(main())
