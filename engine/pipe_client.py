"""Windows named-pipe client for the C++ collector."""

import time

import win32file
import pywintypes

PIPE_NAME = r"\\.\pipe\ContinuousAuthPipe"
CONNECT_RETRY_SEC = 1.0


def connect_pipe():
    """Connect to collector pipe; retry until available."""
    while True:
        try:
            handle = win32file.CreateFile(
                PIPE_NAME,
                win32file.GENERIC_READ,
                0,
                None,
                win32file.OPEN_EXISTING,
                0,
                None,
            )
            return handle
        except pywintypes.error as e:
            if e.winerror in (2, 231):  # FILE_NOT_FOUND, pipe busy
                print(
                    f"Waiting for collector at {PIPE_NAME} "
                    f"(start collector.exe first)..."
                )
                time.sleep(CONNECT_RETRY_SEC)
                continue
            raise


def iter_lines(handle):
    """Yield decoded lines from the pipe."""
    buffer = b""
    while True:
        try:
            _, data = win32file.ReadFile(handle, 4096)
        except pywintypes.error:
            break
        if not data:
            break
        buffer += data
        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            text = line.decode("utf-8", errors="replace").strip()
            if text:
                yield text


def parse_event(line):
    """Parse 'ACTION,vkCode,timestamp_us' -> (action, key_code, timestamp) or None."""
    parts = line.split(",")
    if len(parts) != 3:
        return None
    action, key_str, ts_str = parts
    if action not in ("PRESS", "RELEASE"):
        return None
    try:
        return action, int(key_str), int(ts_str)
    except ValueError:
        return None
