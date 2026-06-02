"""Lock the Windows workstation via Win32 API."""

import ctypes


def lock_workstation() -> bool:
    result = ctypes.windll.user32.LockWorkStation()
    return bool(result)
