@echo off
chcp 65001 >nul
title VLA 웹 UI 서버 (이 창을 닫으면 서버가 꺼집니다)
cd /d "%~dp0.."
echo VLA 웹 UI 서버를 켭니다. 이 창을 닫으면 서버도 꺼집니다.
echo PC 접속: https://localhost:8443
echo.
start "" https://localhost:8443
".venv\Scripts\python.exe" webui_v2\server.py %*
echo.
echo 서버가 종료되었습니다.
pause
