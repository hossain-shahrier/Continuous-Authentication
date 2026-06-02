"""Start/stop collector.exe for enrollment wizard."""

import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLLECTOR_EXE = ROOT / "collector" / "collector.exe"
CREATE_NO_WINDOW = 0x08000000


def find_mingw_bin() -> Path | None:
    packages = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if not packages.is_dir():
        return None
    for d in packages.glob("BrechtSanders.WinLibs*"):
        bin_dir = d / "mingw64" / "bin"
        if (bin_dir / "g++.exe").is_file():
            return bin_dir
    return None


def collector_built() -> bool:
    return COLLECTOR_EXE.is_file()


def env_with_mingw():
    env = os.environ.copy()
    mingw = find_mingw_bin()
    if mingw:
        env["PATH"] = str(mingw) + os.pathsep + env.get("PATH", "")
    return env


class CollectorManager:
    def __init__(self):
        self._proc: subprocess.Popen | None = None

    def start(self) -> bool:
        if not collector_built():
            return False
        if self._proc and self._proc.poll() is None:
            return True
        # Only one collector can own the pipe and keyboard hook
        subprocess.run(
            ["taskkill", "/IM", "collector.exe", "/F"],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
        )
        time.sleep(0.5)
        self._proc = subprocess.Popen(
            [str(COLLECTOR_EXE)],
            cwd=str(COLLECTOR_EXE.parent),
            env=env_with_mingw(),
            creationflags=CREATE_NO_WINDOW,
        )
        time.sleep(1.2)
        return self._proc.poll() is None

    def stop(self):
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None
