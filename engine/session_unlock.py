"""Detect Windows console session unlock to reset scoring state."""

try:
    import win32ts
except ImportError:
    win32ts = None

WTS_ACTIVE = 0


class SessionUnlockWatcher:
    """Fire once when console session returns to Active from a non-active state."""

    def __init__(self):
        self._last_state: int | None = None

    def poll_unlocked(self) -> bool:
        if win32ts is None:
            return False
        try:
            session_id = win32ts.WTSGetActiveConsoleSessionId()
            if session_id == 0xFFFFFFFF:
                return False
            state = win32ts.WTSQuerySessionInformation(
                win32ts.WTS_CURRENT_SERVER_HANDLE,
                session_id,
                win32ts.WTSConnectState,
            )
            unlocked = (
                self._last_state is not None
                and self._last_state != WTS_ACTIVE
                and state == WTS_ACTIVE
            )
            self._last_state = state
            return unlocked
        except Exception:
            return False
