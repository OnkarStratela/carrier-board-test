# Stratela Bin Test Results

Live recording for 150-bin carrier board QA.  
**Pi → bench PC API → SQLite → Excel (auto-updated).**

---

## Folder layout

```
results/
  start_server.bat          ← run on bench PC
  clear_results.py          ← wipe all test runs
  config/server.json
  server/                   ← API + Excel export
  data/results.db           ← database
  sheets/
    live_results.xlsx           ← every test run
    bin_test_register_150.xlsx  ← 150 slots
```

---

## Step-by-step

### 1. Bench PC (this Windows machine)

```powershell
cd C:\Users\Onkar\Desktop\results
.\start_server.bat
```

Leave the window open. Server listens on **http://0.0.0.0:8787**.

Open Excel files in `sheets\` — refresh (close/reopen or Data → Refresh) after each test run.

### 2. Pi config (already set in `/opt/cb_test/config.json`)

```json
"results_reporting": {
  "api_url": "http://10.50.4.143:8787",
  "api_key": "stratela-bench-2026",
  "sid_default": "Prototype"
}
```

If bench PC IP changes, edit `api_url` only.

### 3. Operator workflow (each bin)

1. Plug test SD into bin, power on.
2. **SID** — type metalwork number (default demo: `Prototype`).
3. **NID + Serial** — enter from Ecobin website login (pre-filled with current credentials).
4. Click **Run All**.
5. Each test updates Excel on the bench PC within ~5 s.
6. Unplug SD → next bin.

### 4. Identity rules

| Field | Source |
|-------|--------|
| SID | Physical number from metalwork (label on bin) |
| NID | Operator — Ecobin website login |
| Ecobin Serial | Operator — Ecobin website login |

---

## Bulletproof behaviour

- **UUID per run** — retries never duplicate rows.
- **Offline queue** on Pi (`results/sync_queue.db`) — tests continue if network drops; syncs when PC is reachable.
- **Append-only DB** — audit trail preserved.
- **API key** — `stratela-bench-2026` (change in both `config/server.json` and Pi `config.json`).

---

## Excel files

| File | Purpose |
|------|---------|
| `live_results.xlsx` | Chronological log of all runs |
| `bin_test_register_150.xlsx` | 150 rows; fills row matching SID when tested |

---

## Verify server

```powershell
curl http://127.0.0.1:8787/health
```

---

## Deploy Pi changes

Copy updated files to the Pi:

- `config.json` (results_reporting section only)
- `cb_test_gui.py`
- `hwtests/results_reporter.py`

Or redeploy from git after push.

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| Sync: offline | Start `start_server.bat`; check Pi can ping `10.50.4.143` |
| Excel not updating | Close and reopen workbook |
| SID required error | Enter metalwork number before Run All |
| Wrong NID on sheet | Update NID/Serial fields after Ecobin login, before Run All |
