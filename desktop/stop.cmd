@echo off
PowerShell -NoProfile -ExecutionPolicy Bypass -File "%~dp0GlazurDar.ps1" stop
timeout /t 3 >nul
