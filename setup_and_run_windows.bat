@echo off
setlocal enabledelayedexpansion

REM Django Fuel Route API - Windows setup and run helper
REM Place this file inside the django-fuel-route-api folder next to manage.py, then double-click it.

cd /d "%~dp0"

echo Current folder: %cd%
echo.

if not exist manage.py (
    echo ERROR: manage.py was not found in this folder.
    echo Put this .bat file in the same folder as manage.py, then run it again.
    pause
    exit /b 1
)

if not exist requirements.txt (
    echo ERROR: requirements.txt was not found in this folder.
    echo Put this .bat file in the same folder as requirements.txt, then run it again.
    pause
    exit /b 1
)

REM Find a Python command
set PYTHON_CMD=
py -3.12 --version >nul 2>&1
if %errorlevel%==0 set PYTHON_CMD=py -3.12

if "%PYTHON_CMD%"=="" (
    py --version >nul 2>&1
    if %errorlevel%==0 set PYTHON_CMD=py
)

if "%PYTHON_CMD%"=="" (
    python --version >nul 2>&1
    if %errorlevel%==0 set PYTHON_CMD=python
)

if "%PYTHON_CMD%"=="" (
    echo ERROR: Python was not found.
    echo Install Python 3.12 or newer from python.org and check "Add python.exe to PATH" during install.
    pause
    exit /b 1
)

echo Using Python command: %PYTHON_CMD%
echo.

if not exist .venv\Scripts\python.exe (
    echo Creating virtual environment...
    %PYTHON_CMD% -m venv .venv
    if %errorlevel% neq 0 (
        echo ERROR: Failed to create virtual environment.
        pause
        exit /b 1
    )
)

echo Installing dependencies...
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo ERROR: Failed to install requirements.
    pause
    exit /b 1
)

echo Running migrations...
.venv\Scripts\python.exe manage.py migrate
if %errorlevel% neq 0 (
    echo ERROR: Migration failed.
    pause
    exit /b 1
)

echo Loading fuel station data...
.venv\Scripts\python.exe manage.py load_fuel_stations --clear
if %errorlevel% neq 0 (
    echo ERROR: Fuel station import failed.
    pause
    exit /b 1
)

echo.
echo Starting Django server...
echo Open this URL in your browser: http://127.0.0.1:8000/api/health/
echo Press CTRL+C to stop the server.
echo.
.venv\Scripts\python.exe manage.py runserver

pause
