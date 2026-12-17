@echo off
setlocal
cd /d "%~dp0"
where arduino-cli >nul 2>nul
if errorlevel 1 (
  echo Arduino CLI was not found on PATH.
  exit /b 1
)
if not exist build mkdir build
arduino-cli compile --fqbn arduino:avr:uno firmware\wokwi_sim --output-dir build
if errorlevel 1 exit /b 1
echo Wokwi-only firmware built in build\wokwi_sim.ino.hex
endlocal
