@echo off
rem Back up the database to Documents\PurEnLonyo_Backups (keeps 30 days).
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" backup_database.py
) else (
    python backup_database.py
)
pause
