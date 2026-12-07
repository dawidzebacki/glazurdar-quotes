@echo off
PowerShell -NoProfile -ExecutionPolicy Bypass -File "%~dp0GlazurDar.ps1" update
if errorlevel 1 pause
