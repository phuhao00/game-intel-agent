@echo off
REM Start Game Intel Dashboard API on :8787
cd /d "%~dp0.."
python -m uvicorn api.main:app --host 127.0.0.1 --port 8787 --reload
