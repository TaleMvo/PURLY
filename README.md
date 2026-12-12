# Pur En Lonyo Cooperative Management System

Public website + office system for **Itek Sub-County Pur En Lonyo Oil Seed Growers
Cooperative Society Ltd**. Built with Python (Flask) and the MySQL database that
comes with **XAMPP**.

## Run it on Windows with XAMPP

1. Install **XAMPP** (if not installed) and **Python 3.10+** from python.org
   (tick **"Add python.exe to PATH"** during install).
2. Open the **XAMPP Control Panel** and press **Start** next to **MySQL**.
3. Put this folder anywhere (e.g. `C:\xampp\htdocs\PurEnLonyo` or your Desktop).
4. Double-click **`start.bat`**.
   - First run downloads the Python packages (needs internet, a few minutes).
   - It creates the `pur_en_lonyo` database for you, then opens the browser.
5. Sign in at **http://127.0.0.1:8000/login**

| Username | Password |
|---|---|
| `admin` | `Admin@123` |

**Change this password straight away** under *Settings*.

Keep the black `start.bat` window open while using the system. Close it to stop.

### Prefer phpMyAdmin?
You can import `database.sql` at http://localhost/phpmyadmin (Import tab) instead.
It is safe to import again later: it never deletes data, only adds what is missing.

### Open it through XAMPP's Apache (optional)
To use **http://localhost/purenlonyo** instead of port 8000, follow the steps in
`xampp/purenlonyo-apache.conf`. `start.bat` must still be running.

### Use it from other office computers (optional)
In `.env` set `HOST=0.0.0.0`, restart `start.bat`, and open the address it prints
(e.g. `http://192.168.1.20:8000`) on the other computers. Allow Python through
Windows Firewall when asked.

## Put it online
See **`DEPLOY_RENDER.md`** for step-by-step Render hosting.

## Settings (`.env`)
The defaults already match XAMPP (`root`, no password). Change `DB_PASSWORD` if you
set a MySQL password. Fill the `SMTP_...` lines if you want an email when someone
applies, requests supply or sends a message.

## Backups
Double-click **`backup.bat`**. Backups go to `Documents\PurEnLonyo_Backups` and old
ones (30+ days) are removed. Restore a backup with phpMyAdmin → Import.

## What's in the system
**Website:** home, about, products (buyers send supply requests), membership
(online application, mobile money instructions, application tracking, printable
form), news & events, photo gallery, contact form.

**Office:** dashboard, members (add/edit, search, CSV import & export), membership
applications (review → confirm payment → register as member, with history),
products with photos, supply requests, advertisements, events with photo
galleries, contact messages, settings (password, staff accounts).

## Files
| File | Purpose |
|---|---|
| `app.py` | The whole application |
| `database.sql` | Database tables (+ default admin) |
| `start.bat` | One-click start on Windows |
| `init_db.py` | Creates/updates the database (start.bat runs it) |
| `run_server.py` | Starts the web server (port 8000) |
| `backup.bat` / `backup_database.py` | Database backup |
| `create_admin.py` | Extra way to add an admin account |
| `templates/` | Pages. `layout_admin.html` and `layout_public.html` hold the shared menus |
| `static/css/` | `admin.css` and `public.css` |
| `static/uploads/` | Photos uploaded in the system |
