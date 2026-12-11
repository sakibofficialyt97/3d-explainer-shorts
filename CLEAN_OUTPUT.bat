@echo off
rem Double-click: deletes regenerable footage in output\ (frames, previews, logs), keeps final MP4s.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\clean_output.ps1"
echo.
pause
