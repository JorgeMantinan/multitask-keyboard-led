@echo off
rem Keybow Desk - arranque SIN consola (ventana negra).
rem
rem Doble clic normal: no se ve nada, la app sale sola con su icono.
rem Si prefieres VER la consola (para depurar), usa "depurar.bat".
rem
rem El icono no puede vivir en un .bat: usa el acceso directo
rem "Keybow Desk" del escritorio, que sí lleva icono propio.
cd /d "%~dp0"
wscript.exe "arrancar.vbs"
exit /b 0
