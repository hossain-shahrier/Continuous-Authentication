"""Register / remove Windows logon scheduled task and background service control."""

import os
import subprocess
import sys
import time
from pathlib import Path

TASK_NAME = "ContinuousKeystrokeAuth"
ROOT = Path(__file__).resolve().parent.parent
ENGINE_DIR = ROOT / "engine"
COLLECTOR_EXE = ROOT / "collector" / "collector.exe"
LAUNCHER = ENGINE_DIR / "background_service.py"
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", ".")) / "ContinuousAuth"
SUPERVISOR_PID = STATE_DIR / "supervisor.pid"
CREATE_NO_WINDOW = 0x08000000


def _python_exe() -> str:
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Python" / "pythoncore-3.14-64" / "python.exe"
    if local.is_file():
        return str(local)
    return str(Path(sys.executable))


def _pythonw() -> str:
    exe = Path(_python_exe())
    pw = exe.parent / "pythonw.exe"
    return str(pw) if pw.is_file() else str(exe)


def collector_built() -> bool:
    return COLLECTOR_EXE.is_file()


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def is_supervisor_running() -> bool:
    pid = None
    if SUPERVISOR_PID.is_file():
        try:
            pid = int(SUPERVISOR_PID.read_text(encoding="utf-8").strip())
        except ValueError:
            pass
    if pid and _pid_alive(pid):
        return True
    if SUPERVISOR_PID.is_file():
        try:
            SUPERVISOR_PID.unlink(missing_ok=True)
        except OSError:
            pass
    return False


def is_collector_running() -> bool:
    pid_file = STATE_DIR / "collector.pid"
    if pid_file.is_file():
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
            if _pid_alive(pid):
                return True
        except ValueError:
            pass
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq collector.exe", "/NH"],
            capture_output=True,
            text=True,
            creationflags=CREATE_NO_WINDOW,
        )
        return "collector.exe" in (out.stdout or "")
    except Exception:
        return False


def _kill_stray_collectors():
    subprocess.run(
        ["taskkill", "/IM", "collector.exe", "/F"],
        capture_output=True,
        creationflags=CREATE_NO_WINDOW,
    )
    time.sleep(0.4)


def install_logon_task() -> tuple[bool, str]:
    if not LAUNCHER.is_file():
        return False, "background_service.py not found"
    ps = f"""
$action = New-ScheduledTaskAction -Execute '{_pythonw()}' -Argument '"{LAUNCHER}"' -WorkingDirectory '{ENGINE_DIR}'
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
"""
    r = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        return False, r.stderr or r.stdout or "Task registration failed"
    return True, "Installed"


def uninstall_logon_task() -> tuple[bool, str]:
    ps = f"Unregister-ScheduledTask -TaskName '{TASK_NAME}' -Confirm:$false -ErrorAction SilentlyContinue"
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        capture_output=True,
    )
    return True, "Removed"


def start_background_service(force_restart: bool = False) -> bool:
    """Start the background supervisor if needed. Returns True if supervisor is or was started."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)

    if force_restart:
        stop_background_service()
        time.sleep(0.8)

    if is_supervisor_running():
        return True

    if not LAUNCHER.is_file():
        return False

    _kill_stray_collectors()

    proc = subprocess.Popen(
        [_python_exe(), str(LAUNCHER)],
        cwd=str(ENGINE_DIR),
        creationflags=CREATE_NO_WINDOW,
    )
    time.sleep(0.6)
    if proc.poll() is not None:
        return is_supervisor_running()
    SUPERVISOR_PID.write_text(str(proc.pid), encoding="utf-8")
    return True


def stop_background_service():
    ps = str(ROOT / "scripts" / "stop_background.ps1")
    if Path(ps).is_file():
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
        )


def wait_for_collector(timeout_sec: float = 15.0) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if is_collector_running():
            return True
        if not is_supervisor_running() and time.time() > deadline - 5:
            start_background_service()
        time.sleep(0.4)
    return is_collector_running()


def ensure_protection_running(timeout_sec: float = 15.0) -> tuple[bool, str]:
    """
    Start supervisor + wait for collector. Returns (ok, user_message).
    """
    if not collector_built():
        return False, (
            "collector.exe is missing.\n\n"
            f"Run: {ROOT / 'collector' / 'build.bat'}"
        )

    if not start_background_service():
        return False, (
            "Could not start the background supervisor.\n\n"
            f"Check: {STATE_DIR / 'service.log'}"
        )

    if wait_for_collector(timeout_sec):
        return True, ""

    log_hint = STATE_DIR / "service.log"
    return False, (
        "Keyboard monitor (collector) did not start in time.\n\n"
        "Common fixes:\n"
        "• Run collector\\build.bat\n"
        "• Re-enroll if you see inference errors in service.log\n"
        "• Turn protection off, then on again\n\n"
        f"Details: {log_hint}"
    )


def read_service_log_tail(n: int = 8) -> str:
    path = STATE_DIR / "service.log"
    if not path.is_file():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-n:])
