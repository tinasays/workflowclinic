@echo off
powershell -ExecutionPolicy Bypass -File "%~dp0package_submission.ps1" %*
