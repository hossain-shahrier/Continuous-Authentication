"""QThread: read named pipe and emit keystroke events + feature vectors."""

import sys
from pathlib import Path

from PySide6.QtCore import QThread, Signal

ENGINE_DIR = Path(__file__).resolve().parent.parent / "engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from pipe_client import connect_pipe, iter_lines, parse_event
from features import KeystrokeFeatureExtractor


class PipeReaderThread(QThread):
    feature_ready = Signal(object)  # KeystrokeFeatures
    key_press = Signal(int)
    key_release = Signal(int)
    connected = Signal()
    error = Signal(str)
    finished_reading = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop = False
        self.extractor = KeystrokeFeatureExtractor()

    def stop(self):
        self._stop = True

    def run(self):
        try:
            handle = connect_pipe()
        except Exception as e:
            self.error.emit(str(e))
            return

        import win32file

        self.connected.emit()
        try:
            for line in iter_lines(handle):
                if self._stop:
                    break
                event = parse_event(line)
                if event is None:
                    continue
                action, key_code, timestamp = event
                if action == "PRESS":
                    self.key_press.emit(key_code)
                elif action == "RELEASE":
                    self.key_release.emit(key_code)
                features = self.extractor.process_event(action, key_code, timestamp)
                if features:
                    self.feature_ready.emit(features)
        except Exception as e:
            self.error.emit(str(e))
        finally:
            try:
                win32file.CloseHandle(handle)
            except Exception:
                pass
            self.finished_reading.emit()
