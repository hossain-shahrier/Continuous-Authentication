# Continuous Auth

Continuous Auth is a behavioral security layer for Windows that keeps checking identity **after login** by watching typing rhythm.

Most systems only verify once (password/PIN/biometric), then trust the whole session. This project explores a different idea: if typing behavior no longer matches the enrolled user, the workstation can lock automatically.

---

## Why I built this

I wanted to build a practical ML + systems project that combines:

- real-time event collection
- local-first privacy
- anomaly detection
- desktop UX for non-technical users

The result is a full end-to-end Windows application with a C++ collector, a Python ML engine, and a PySide6 desktop app.

---

## What it does

- Captures keystroke **timing only** (never text content)
- Learns a personal typing baseline during enrollment
- Runs continuous scoring in the background
- Locks the workstation when sustained anomaly is detected
- Supports presets (Relaxed / Balanced / Strict)
- Shows live monitor status in the desktop UI

---

## Privacy and security model

- Windows sign-in flow is unchanged
- Data stays on the local machine
- Profiles are linked to the Windows SID
- No cloud dependency required for inference

Profile/calibration artifacts are stored at:

`%LOCALAPPDATA%\ContinuousAuth\profiles\{windows_sid}\`

---

## How detection works (simple version)

1. Enrollment collects typing features and trains a Transformer autoencoder.
2. Calibration uses a **hold-out** split (not training data) to compute a lock line.
3. During runtime, windows are scored and smoothed (EWMA).
4. If score stays above the lock line for consecutive checks, device locks.

Balanced mode currently uses:

- hold-out percentile: 90
- consecutive strikes: 2
- cooldown: 30s

---

## Project architecture

1. **collector (C++)**
   - low-level keyboard hook
   - named pipe streaming

2. **engine (Python)**
   - feature extraction and normalization
   - Transformer autoencoder training/inference
   - decision logic (threshold + cooldown + reset behavior)

3. **desktop app (PySide6)**
   - setup wizard
   - settings and presets
   - tray + status UI
   - startup/background control

---

## Tech stack

- Python (PySide6, PyTorch, NumPy, pywin32)
- C++ (Windows hook collector)
- PowerShell / batch scripts for startup and packaging

---

## Run locally

```powershell
pip install -r requirements.txt
cd collector
.\build.bat
cd ..
Launch Continuous Auth.bat
```

On first run:

1. Complete enrollment wizard
2. Turn protection on
3. Observe live score in the main window

---

## Useful commands

| Task | Command |
|------|---------|
| Enroll from CLI | `python engine\enroll.py` |
| Run inference from CLI | `python engine\inference.py` |
| Diagnostics | `python engine\diagnose.py` |
| Stop background service | `.\scripts\stop_background.ps1` |

---

## Deployment for portfolio/demo

Build a distributable package:

```powershell
.\deployment\build_release.ps1 -Version "v1.0.0"
```

Artifacts:

- `dist\ContinuousAuth-v1.0.0\`
- `dist\ContinuousAuth-v1.0.0.zip`

You can host releases for free using [GitHub Releases](https://github.com/features/releases).

---

## Limitations (current)

- Optimized around US keyboard layout during guided enrollment
- Single enrolled profile per Windows user per machine
- Not a replacement for Windows Credential Provider

---

## Portfolio highlights

If you are reviewing this as a project:

- demonstrates **real-time behavioral biometrics**
- includes **cross-language integration** (C++ + Python + Qt)
- shows **production concerns** (startup orchestration, logs, deployment packaging)
- balances ML logic with practical UX and safety controls
