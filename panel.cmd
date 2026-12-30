@echo off
cd /d "%~dp0"
title Panel MCP Trade
".venv\Scripts\python.exe" -m panel --abrir
pause
