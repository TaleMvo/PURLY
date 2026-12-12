@echo off
title Pur En Lonyo Cooperative System
cd /d "%~dp0"
echo.
echo  ===============================================
echo    Pur En Lonyo Cooperative Management System
echo  ===============================================
echo.
echo  Before continuing: open the XAMPP Control Panel and START MySQL.
echo.

if not exist ".env" copy ".env.example" ".env" >nul

rem ---- Find Python -------------------------------------------------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY ( where python >nul 2>nul && set "PY=python" )
if not defined PY goto nopython

rem ---- First run: private Python environment + packages -------------
if not exist ".venv\Scripts\python.exe" (
    echo  First run: setting up. This needs internet and takes a few minutes...
    %PY% -m venv .venv || goto nopython
)
if not exist ".venv\installed.flag" (
    ".venv\Scripts\python.exe" -m pip install --upgrade pip -q
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt -q || goto piperror
    echo ok> ".venv\installed.flag"
)

rem ---- Database --------------------------------------------------------
".venv\Scripts\python.exe" init_db.py || goto dberror

rem ---- Start -------------------------------------------------------------
start "" "http://127.0.0.1:8000/login"
".venv\Scripts\python.exe" run_server.py
pause
exit /b

:nopython
echo.
echo  Python was not found. Install Python 3.10 or newer from https://www.python.org/downloads/
echo  and tick "Add python.exe to PATH" during installation. Then run start.bat again.
pause
exit /b 1

:piperror
echo.
echo  Could not install the required packages. Check the internet connection and run start.bat again.
pause
exit /b 1

:dberror
echo.
echo  The database could not be prepared. Make sure MySQL is started in XAMPP, then run start.bat again.
pause
exit /b 1
