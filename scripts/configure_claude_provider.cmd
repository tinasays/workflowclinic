@echo off
powershell -ExecutionPolicy Bypass -File "%~dp0configure_claude_provider.ps1" %*
