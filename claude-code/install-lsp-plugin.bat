@echo off
REM JSON generation and path quoting are handled by the PowerShell installer.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-lsp-plugin.ps1" %*
exit /b %errorlevel%
