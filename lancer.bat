@echo off
cd /d "%~dp0"
if exist "dist\ArbreGenealogique\ArbreGenealogique.exe" (
  start "" "dist\ArbreGenealogique\ArbreGenealogique.exe"
  exit /b 0
)
if not exist ".venv\Scripts\python.exe" (
  echo Lance d'abord installer.bat
  pause
  exit /b 1
)
rem Sans executable : lancement direct depuis les sources (console visible pour les messages d'erreur)
".venv\Scripts\python.exe" arbre_genealogique.py
if errorlevel 1 pause
