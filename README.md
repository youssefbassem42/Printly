# Printly — shop PC install and local demo

Printly runs on the shop's PC at `C:\printshop\app` with its database and generated
files in `C:\printshop\data` and logs in `C:\printshop\logs`. It binds to loopback
`127.0.0.1:8000` using `waitress`; no Docker, free host, or external service is
needed for the real shop system.

## Fresh shop PC install (two commands)

Clone or copy the repository to `C:\printshop\app`, then run from an elevated
PowerShell in that directory:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\run.ps1
```

`scripts\setup.ps1`:

- creates `.venv` and runs `pip install -r requirements.txt`;
- creates `C:\printshop\data` and `C:\printshop\logs`, and writes a machine-local
  `.env` with a generated secret key if one does not exist;
- runs `migrate` and `seed_demo`;
- runs `create_operator` interactively so the operator enters their own password
  through `getpass`. Do not put a password in the repo, seed data, `.env`, or docs;
- registers `PrintShop-App` and `PrintShop-Backup` when run as Administrator (or run
  `scripts\install_tasks.ps1` separately from an elevated PowerShell).

`scripts\run.ps1` starts waitress hidden, waits for the login screen, opens the
default browser at `http://127.0.0.1:8000/`, and stays attached while waitress
runs. No console window is left open.

If the shop needs LAN access, change the run listener to `0.0.0.0:8000` (for
example `scripts\run.ps1 -Listen 0.0.0.0:8000`), add the PC's LAN address to
`DJANGO_ALLOWED_HOSTS`, and add a Windows Firewall inbound rule for TCP 8000 only
on the private network. The default remains loopback-only.

## Configuration

Copy `.env.example` to `.env` to review or edit the machine settings. `.env` is
git-ignored. The important variables:

- `DJANGO_SECRET_KEY`: long random value generated on the machine.
- `DJANGO_DEBUG`: `False` for the shop and demo.
- `DJANGO_ALLOWED_HOSTS`: comma-separated host names.
- `DJANGO_CSRF_TRUSTED_ORIGINS`: comma-separated HTTPS origins when opened through
  a tunnel.
- `SHOP_DATA_DIR`, `SHOP_FILES_DIR`, `SHOP_LOG_DIR`: paths for the SQLite database,
  generated files, and logs.
- `SHOP_DEMO_BANNER`: `True` only for the demo; displays the exact Arabic banner
  `نسخة تجريبية، البيانات للعرض فقط` at the top of every screen.
- `DESIGN_UPLOAD_ENABLED`: `False` by default; `True` only for the design-upload
  demo, replacing the template card-data screen with an upload screen for the
  finished Photoshop-exported design.
- `SHOP_OFFSITE_DIR`: existing Google Drive synced folder for the off-machine copy.

## Scheduled tasks and backup

`scripts\install_tasks.ps1` registers:

- `PrintShop-App`: at logon, hidden; runs `scripts\run.ps1`.
- `PrintShop-Backup`: daily at `23:30`, hidden; runs `scripts\backup.ps1`.

`scripts\backup.ps1` calls `scripts\backup.py`, which uses SQLite `VACUUM INTO`
to write a snapshot. If `D:\` exists, snapshots go to `D:\printshop-backups`;
otherwise they go to `C:\printshop\backups` and the second-disk step is marked
unavailable in the log. If `SHOP_OFFSITE_DIR` points to an existing Google Drive
for desktop synced folder, the snapshot is copied there. No Google credentials
live in the code.

Restore procedure and the measured local drill are in
[`docs/restore-drill.md`](docs/restore-drill.md). The timed shop-PC drill at
install replaces the local timing.

## Local demo only

The demo runs the same code with configuration only. On a machine with sample
data, set `.env` to `DJANGO_DEBUG=False`, `SHOP_DEMO_BANNER=True`,
`DESIGN_UPLOAD_ENABLED=True`, a generated `DJANGO_SECRET_KEY`, and local allowed
hosts, then run `scripts\run.ps1`. Verify the banner is visible at
`http://127.0.0.1:8000/`.

If remote viewing is needed, a temporary Cloudflare quick tunnel can expose the
loopback server without a hosting account:

```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```

Set `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` to the tunnel host
before using it. Never use the demo for real orders: use sample data only.
Free hosts sleep and have ephemeral disks, so redeploying them loses the SQLite
database and uploaded/generated files. That is harmless for a demo with seeded
sample data and fatal for real shop data, so the real system stays on the shop
PC. This deployment does not use Docker or a free host.

## First real-order trial

[`docs/trial-1.md`](docs/trial-1.md) is intentionally unfilled until the owner
and operator run the first real order on the shop PC with the shop printer and
record the comparison against the manual method. It contains empty fields and a
checklist only; no numbers or timings have been invented.
