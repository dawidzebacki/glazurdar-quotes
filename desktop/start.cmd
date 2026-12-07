@echo off
PowerShell -NoProfile -ExecutionPolicy Bypass -File "%~dp0GlazurDar.ps1" start
if errorlevel 1 pause
