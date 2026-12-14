@echo off
rem Keybow Desk - arranque CON consola (para depurar).
rem Aqui se ven los print() y los errores de arranque.
cd /d "%~dp0"
title Keybow Desk (depuracion)
where python >nul 2>nul
if errorlevel 1 (
  echo No se encontro "python" en el PATH.
  pause
  exit /b 1
)
rem --replace cierra la instancia anterior (libera COM4) y arranca con el
rem ultimo codigo: doble clic = reiniciar y aplicar los cambios.
python -m keybow_desk --replace
if errorlevel 1 pause
