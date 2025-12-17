@echo off
echo ========================================
echo AI Web Automation Platform - Setup
echo ========================================
echo.

REM Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed. Please install Python 3.11+
    pause
    exit /b 1
)

REM Check Node
node --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Node.js is not installed. Please install Node.js 18+
    pause
    exit /b 1
)

echo [1/5] Creating Python virtual environment...
cd backend
python -m venv venv
if errorlevel 1 (
    echo ERROR: Failed to create virtual environment
    pause
    exit /b 1
)

echo [2/5] Installing Python dependencies...
call venv\Scripts\activate
pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: Failed to install Python dependencies
    pause
    exit /b 1
)

echo [3/5] Installing Playwright browsers...
playwright install chromium
if errorlevel 1 (
    echo WARNING: Failed to install Playwright browsers
    echo You may need to run: playwright install chromium
)

cd ..

echo [4/5] Installing Node.js dependencies...
cd frontend
call npm install
if errorlevel 1 (
    echo ERROR: Failed to install Node.js dependencies
    pause
    exit /b 1
)

cd ..

echo [5/5] Creating necessary directories...
mkdir backend\screenshots 2>nul
mkdir backend\videos 2>nul

echo.
echo ========================================
echo Setup Complete!
echo ========================================
echo.
echo IMPORTANT: Make sure MongoDB is running on localhost:27017
echo.
echo To start the application:
echo   1. Open Terminal 1: cd backend ^& venv\Scripts\activate ^& uvicorn app.main:app --reload
echo   2. Open Terminal 2: cd frontend ^& npm run dev
echo.
echo Then open http://localhost:3000 in your browser
echo.
pause
