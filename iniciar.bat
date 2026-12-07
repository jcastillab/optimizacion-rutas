@echo off
rem Arranca la app: reconstruye el frontend, levanta el servidor (se reinicia solo al cambiar app/)
rem y abre el navegador. Cierra la ventana o pulsa Ctrl+C para detenerlo.
setlocal
cd /d "%~dp0"
title Transporte de personal

if not exist "venv\Scripts\python.exe" (
  echo No existe el entorno virtual. Ejecuta: python -m venv venv ^&^& venv\Scripts\python.exe -m pip install -r requirements.txt
  pause & exit /b 1
)

echo [1/2] Reconstruyendo el frontend...
pushd frontend
if not exist node_modules call npm install || (popd & echo Fallo npm install. & pause & exit /b 1)
call npm run build || (popd & echo Fallo la compilacion del frontend; no se inicia con una version vieja. & pause & exit /b 1)
popd

echo [2/2] Iniciando el servidor en http://127.0.0.1:8000 ...
"venv\Scripts\python.exe" scripts\iniciar_app.py --abrir --recargar
if errorlevel 1 pause
