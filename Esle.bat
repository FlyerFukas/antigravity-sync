@echo off
chcp 65001 >nul
title Antigravity Hesap Esleme
cd /d "%~dp0"
where python >nul 2>nul && (python "%~dp0agsync.py" %*) || (py -3 "%~dp0agsync.py" %*)
echo.
pause
