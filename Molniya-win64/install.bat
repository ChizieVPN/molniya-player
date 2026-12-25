@echo off
rem Molniya installer launcher (ASCII-safe wrapper for install.ps1)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
