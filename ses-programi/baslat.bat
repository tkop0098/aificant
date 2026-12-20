@echo off
chcp 65001 >nul
title AIficant ses programi
echo AIficant ses programi aciliyor. Bu pencere acik kaldigi surece AIficant senin sesinle konusur.
echo Ilk acilista sesin 1-2 dakikada hazirlanir.
"%LOCALAPPDATA%\AIficantSes\venv\Scripts\python.exe" "%LOCALAPPDATA%\AIficantSes\ses_sunucusu.py" --http
pause
