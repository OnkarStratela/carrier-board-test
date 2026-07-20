Snapshot of Pi SD-card runtime files from `/opt/cb_test/results/`.

| File | Purpose |
|------|---------|
| `pi_sid_map.json` | CM4 serial → PI-ID slot mapping (shared SD) |
| `sync_queue.db` | Offline results queue when bench PC unreachable |
| `first_boot_identity.log` | First-boot identity setup log |

Refresh with: `python tools/pull_pi_runtime.py`
