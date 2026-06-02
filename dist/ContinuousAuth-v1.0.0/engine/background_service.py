"""
Background supervisor: keeps collector + inference running (no visible windows).
Started at logon via scripts/install_startup.ps1, or manually with pythonw background_service.py
"""

import logging
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLLECTOR_EXE = ROOT / "collector" / "collector.exe"
ENGINE_DIR = ROOT / "engine"
INFERENCE_SCRIPT = ENGINE_DIR / "inference.py"
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth"
LOG_FILE = STATE_DIR / "service.log"
COLLECTOR_PID = STATE_DIR / "collector.pid"
INFERENCE_PID = STATE_DIR / "inference.pid"
SUPERVISOR_PID = STATE_DIR / "supervisor.pid"

CREATE_NO_WINDOW = 0x08000000
MONITOR_INTERVAL_SEC = 5
RESTART_DELAY_SEC = 3

if sys.platform == "win32":
    import msvcrt

    def _lock_file(f):
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False

    def _unlock_file(f):
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
else:

    def _lock_file(f):
        return True

    def _unlock_file(f):
        pass


def setup_logging():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler() if sys.stdout.isatty() else logging.NullHandler(),
        ],
    )


def find_mingw_bin() -> Path | None:
    packages = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if not packages.is_dir():
        return None
    for d in packages.glob("BrechtSanders.WinLibs*"):
        bin_dir = d / "mingw64" / "bin"
        if (bin_dir / "g++.exe").is_file():
            return bin_dir
    return None


def _write_pid(path: Path, pid: int):
    path.write_text(str(pid), encoding="utf-8")


def _read_pid(path: Path) -> int | None:
    if not path.is_file():
        return None
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except ValueError:
        return None


def _is_running(pid: int | None) -> bool:
    if pid is None:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _env_with_mingw():
    env = os.environ.copy()
    mingw = find_mingw_bin()
    if mingw:
        env["PATH"] = str(mingw) + os.pathsep + env.get("PATH", "")
    return env


def start_collector() -> subprocess.Popen | None:
    if not COLLECTOR_EXE.is_file():
        logging.error("collector.exe not found. Run collector\\build.bat first.")
        return None
    # Only one collector may own the hook/pipe
    subprocess.run(
        ["taskkill", "/IM", "collector.exe", "/F"],
        capture_output=True,
        creationflags=CREATE_NO_WINDOW,
    )
    time.sleep(0.35)
    proc = subprocess.Popen(
        [str(COLLECTOR_EXE)],
        cwd=str(COLLECTOR_EXE.parent),
        env=_env_with_mingw(),
        creationflags=CREATE_NO_WINDOW,
    )
    _write_pid(COLLECTOR_PID, proc.pid)
    logging.info("Started collector (pid %s)", proc.pid)
    return proc


def start_inference() -> subprocess.Popen | None:
    sys.path.insert(0, str(ENGINE_DIR))
    from artifacts import profile_exists, verify_profile_owner, migrate_legacy_artifacts

    migrate_legacy_artifacts()
    if not profile_exists():
        logging.error("No enrollment profile. Open Continuous Auth app to set up.")
        return None
    if not verify_profile_owner():
        logging.error("Profile SID does not match current Windows user.")
        return None

    python_exe = sys.executable
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Python" / "pythoncore-3.14-64" / "python.exe"
    if local.is_file():
        python_exe = str(local)

    proc = subprocess.Popen(
        [python_exe, str(INFERENCE_SCRIPT)],
        cwd=str(ENGINE_DIR),
        creationflags=CREATE_NO_WINDOW,
    )
    _write_pid(INFERENCE_PID, proc.pid)
    logging.info("Started inference (pid %s)", proc.pid)
    return proc


_lock_handle = None


def acquire_singleton_lock() -> bool:
    global _lock_handle
    lock_path = STATE_DIR / "service.lock"
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    lock_path.touch(exist_ok=True)
    f = open(lock_path, "a", encoding="utf-8")
    if not _lock_file(f):
        f.close()
        logging.error("Another background service instance is already running.")
        return False
    _lock_handle = f
    SUPERVISOR_PID.write_text(str(os.getpid()), encoding="utf-8")
    return True


def main():
    setup_logging()
    if not acquire_singleton_lock():
        return 1

    if not COLLECTOR_EXE.is_file():
        logging.error("Build the collector first: collector\\build.bat")
        return 1

    logging.info("Continuous Auth background service starting (root=%s)", ROOT)

    collector_proc = None
    inference_proc = None

    try:
        while True:
            if collector_proc is None or collector_proc.poll() is not None:
                if collector_proc is not None:
                    logging.warning("Collector exited (code %s); restarting...", collector_proc.returncode)
                    time.sleep(RESTART_DELAY_SEC)
                collector_proc = start_collector()
                if collector_proc:
                    time.sleep(1.5)

            if inference_proc is None or inference_proc.poll() is not None:
                if inference_proc is not None:
                    logging.warning(
                        "Inference exited (code %s); restarting...", inference_proc.returncode
                    )
                    time.sleep(RESTART_DELAY_SEC)
                inference_proc = start_inference()

            time.sleep(MONITOR_INTERVAL_SEC)
    except KeyboardInterrupt:
        logging.info("Stopping...")
    finally:
        for proc in (inference_proc, collector_proc):
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        for path in (COLLECTOR_PID, INFERENCE_PID, SUPERVISOR_PID):
            if path.is_file():
                path.unlink(missing_ok=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
