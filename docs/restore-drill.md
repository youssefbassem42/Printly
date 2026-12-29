# Restore drill

The shop's restore procedure is performed once on a temporary restore target so
the live database is not touched. Replace placeholder paths with the machine's
actual paths.

## Procedure

1. Stop the app before copying: in an elevated PowerShell run
   `Stop-ScheduledTask -TaskName "PrintShop-App"`, or stop the waitress process.
2. Pick the newest snapshot in `D:\printshop-backups` if that disk exists;
   otherwise use the newest file in `C:\printshop\backups`. Record its name.
3. Create a temporary restore folder, for example `C:\printshop\restore-drill`,
   and copy the snapshot into it as `db.sqlite3`.
4. Point the app at the temporary target and verify migrations without changing
   the snapshot:
   ```powershell
   $env:SHOP_DATA_DIR = "C:\printshop\restore-drill"
   $env:SHOP_FILES_DIR = "C:\printshop\restore-drill"
   Set-Location C:\printshop\app
   .\.venv\Scripts\python.exe manage.py migrate --check
   ```
5. Check database integrity and compare row counts with the live database before
   the drill:
   ```powershell
   .\.venv\Scripts\python.exe -c "import os, sqlite3; c=sqlite3.connect(os.path.join(os.environ['SHOP_DATA_DIR'],'db.sqlite3')); print(c.execute('PRAGMA integrity_check').fetchone()[0]); print({t: c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ['shop_order','shop_customer','shop_payment','shop_impositionrun']})"
   ```
6. Start a temporary instance against the restore target on another port, for
   example `.\.venv\Scripts\waitress-serve.exe --listen=127.0.0.1:8001 config.wsgi:application`,
   sign in, and open an existing order and its invoice.
7. Record start time, end time, elapsed time, and any failure below. Stop the
   temporary instance and delete `C:\printshop\restore-drill` when finished.
8. Start the normal app again with `Start-ScheduledTask -TaskName "PrintShop-App"`.

## Local drill record (not the shop PC)

This drill was performed in the development environment on Linux against a
temporary restore target, using a fresh database seeded with `seed_demo`. It is
**not** the shop PC and its timing must not be presented as the shop's timing.
The timed shop-PC drill at install replaces this record.

- Date (UTC): 2026-12-29
- Snapshot used: `/tmp/opencode/printly-restore-snapshots/printly-20261229-183810.sqlite3`
- Restore target: `/tmp/opencode/printly-restore-target/db.sqlite3`
- Timed start (UTC): `2026-12-29T16:38:21Z`
- Timed finish (UTC): `2026-12-29T16:38:21Z`
- Measured elapsed time: `0.679 seconds`
- Integrity check result: `ok`
- Row counts after restore: `shop_cardsize=7`, `shop_papertype=4`,
  `shop_pricerule=1`, `shop_sheetsize=1`, `shop_shopsettings=1`,
  `shop_template=1`
- Migrations check: `manage.py migrate --check` succeeded
- Where it broke: nowhere during the timed local restore; the commands above
  completed without error.
- Shop-PC timed drill: **not yet performed** (requires the physical shop PC at
  install).
