# Aid Station Resource Management — OS Concurrency & Deadlock Avoidance

**Course:** Operating Systems (Group 2)  
**Core Concepts:** Concurrency, Mutexes, Counting Semaphores, Condition Variables, Deadlock Avoidance, & SQLite Audit Tracking

---

## Overview

This web application models marathon/event aid station logistics using Operating System synchronization primitives:

- **Stations A, B, C (Consumers):** Volunteer-operated stations that dispense **Drinks**, **Snacks**, and **Meds/Gels** via single-tap (`-1 Tap`) or batch numeric input (`Remove`), protected by per-station **Mutex Locks**.
- **Central Vault (The Bank):** Master supply reserve bounded by **Counting Semaphores** (`threading.Semaphore`).
- **Station D (Producer / Master Operator):** Password-protected central controller that sleeps on a **Condition Variable** (`wait()` / `notify()`), approves/removes station operators, dispatches restocks using strict lock ordering (**Vault Mutex $\rightarrow$ Station Mutex**) to eliminate circular wait, and monitors the **SQLite Audit Database**.

---

## Quick Start (Local or Global 4G/5G)

### 1. Configure Station D Password
Copy `password.example.txt` to `password.txt` and put your desired Station D password inside (if `password.txt` is omitted, it defaults to `AdminOnly1234@`).

### 2. Run Locally
```bash
python app.py 5000
```
Open `http://localhost:5000` in your browser.

### 3. Run Globally for Mobile Devices (Optional)
Download `cloudflared.exe` (Windows) into the project root and double-click `START_EVENT_ONLINE.bat` (or run `npx localtunnel --port 5000`). A public `https://...` link will appear at the top of the page for volunteers to open on 4G/5G.

---

## Testing
Run the built-in test suites to verify OS primitives, authentication, registration removal, and SQLite auditing:
```bash
python test_simulation.py
python test_app_features.py
```

---

## Project Structure

```text
├── app.py                  # Multi-threaded HTTP server, REST API & OS concurrency engine
├── database.py             # Thread-safe SQLite persistence & audit transaction logger
├── DATABASE_NOTES.md       # Detailed guide on database schema & data tracking
├── DEPLOYMENT_GUIDE.md     # Local Wi-Fi, tunnel, and cloud hosting instructions
├── password.example.txt    # Template for password.txt (Station D master password)
├── requirements.txt        # Uses Python 3.11 standard library only (no pip installs needed)
├── Dockerfile / Procfile   # Optional cloud deployment configs
├── run.bat                 # 1-click local launcher (Windows)
├── START_EVENT_ONLINE.bat  # 1-click launcher with Cloudflare Tunnel (Windows)
├── test_simulation.py      # OS primitives unit test suite
├── test_app_features.py    # End-to-end app & database test suite
└── static/
    ├── index.html          # Role selection, Station A/B/C view, Station D terminal
    ├── style.css           # Minimalist black, white & yellow responsive theme
    ├── app.js              # Frontend state polling, auth, & stress-test UI
    └── manifest.json       # Mobile PWA manifest
```
