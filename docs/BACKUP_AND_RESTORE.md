# Backup & restore

All data (businesses, leads, messages, consent records, settings) lives in one file: `data\saleshunter.db`. Uploaded logos are in `data\uploads\`.

## Automatic backups

- Every time the system starts, a backup is made **if the newest one is older than 24 hours**.
- The **30 newest** backups are kept and older ones are removed automatically.
- Location: `data\backups\` inside the project folder. The exact path is shown in **Settings → Backups & demo data**.

## Backup now

Click **Backup now** on the Dashboard Overview, or in Settings → Backups & demo data. The backup is a complete, consistent copy, safe to make while the system is running. A file named like `saleshunter-20261120-213110.db` appears in the list, and **Download** saves a copy through the browser.

## Copy backups off the PC (recommended weekly)

A backup on the same PC does not protect against disk failure or theft.

**USB drive**
1. Plug in the USB drive.
2. Open File Explorer, go to the backups folder (shown in Settings) and copy the newest `saleshunter-….db` file.
3. Paste it onto the USB drive. Keep the drive somewhere safe.

**Google Drive**
1. Open https://drive.google.com and sign in with the business Google account.
2. Click **New → File upload** and choose the newest `saleshunter-….db` file from the backups folder.
3. Optional: put backups in a folder that is not shared with anyone.

> Backups contain customer and lead data. Do not email them or share the files publicly.

## Restore a backup

1. Run `STOP.bat`.
2. In `data\`, rename the current `saleshunter.db` to `saleshunter-before-restore.db` (keep it until you are sure).
   Also delete `saleshunter.db-wal` and `saleshunter.db-shm` if they exist.
3. Copy the backup you want into `data\` and rename it to `saleshunter.db`.
4. Run `START.bat` and check the dashboard.

Logos are not inside the database. To restore them, copy `data\uploads\` back as well, or click "Import logo from website" in Settings.
