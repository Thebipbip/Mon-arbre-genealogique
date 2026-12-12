@echo off
setlocal
cd /d "%~dp0"
title Arbre genealogique - installation
echo.
echo  ==============================================
echo     Arbre genealogique - installation
echo  ==============================================
echo.

rem ---------- 1. Python 3.12 ----------
call :find_python
if defined PY goto have_python

echo [1/4] Python 3.12 introuvable : installation...
where winget >nul 2>&1
if errorlevel 1 goto download_python
winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
call :find_python
if defined PY goto have_python

:download_python
echo       Telechargement de l'installateur depuis python.org...
set "PYINST=%TEMP%\python-3.12.8-amd64.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe' -OutFile (Join-Path $env:TEMP 'python-3.12.8-amd64.exe')"
if not exist "%PYINST%" goto fail_python
echo       Installation silencieuse (pour ton compte uniquement)...
"%PYINST%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0
call :find_python
if defined PY goto have_python
goto fail_python

:have_python
echo [1/4] Python trouve : %PY%

rem ---------- 2. Environnement virtuel ----------
echo [2/4] Preparation de l'environnement...
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if not exist ".venv\Scripts\python.exe" goto fail

rem ---------- 3. Dependances ----------
echo [3/4] Installation des bibliotheques (DuckDB, pywebview, PyInstaller)...
".venv\Scripts\python.exe" -m pip install --upgrade pip --disable-pip-version-check -q
".venv\Scripts\python.exe" -m pip install -r requirements.txt --disable-pip-version-check -q
if errorlevel 1 goto fail

rem ---------- 4. Executable ----------
echo [4/4] Construction de l'executable (1 a 3 minutes)...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed ^
  --name ArbreGenealogique --add-data "ui;ui" ^
  --collect-all duckdb --hidden-import clr ^
  arbre_genealogique.py >build.log 2>&1
if not exist "dist\ArbreGenealogique\ArbreGenealogique.exe" goto build_failed

powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut($d+'\Arbre genealogique.lnk'); $s.TargetPath=(Resolve-Path 'dist\ArbreGenealogique\ArbreGenealogique.exe').Path; $s.WorkingDirectory=(Resolve-Path 'dist\ArbreGenealogique').Path; $s.Save()"
echo.
echo  Termine ! Un raccourci "Arbre genealogique" est sur ton bureau.
echo  Executable : dist\ArbreGenealogique\ArbreGenealogique.exe
echo.
choice /m "Lancer l'application maintenant"
if errorlevel 2 goto end
start "" "dist\ArbreGenealogique\ArbreGenealogique.exe"
goto end

:build_failed
echo.
echo  L'executable n'a pas pu etre construit (details dans build.log).
echo  L'application reste utilisable avec lancer.bat.
echo.
pause
goto end

:fail_python
echo.
echo  Impossible d'installer Python automatiquement.
echo  Installe Python 3.12 depuis https://www.python.org/downloads/ puis relance ce script.
echo.
pause
exit /b 1

:fail
echo.
echo  Une etape a echoue. Verifie ta connexion internet puis relance installer.bat.
echo.
pause
exit /b 1

:end
endlocal
exit /b 0

rem ---------- recherche de Python 3.12 ----------
:find_python
set "PY="
py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 (
  set "PY=py -3.12"
  exit /b 0
)
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
exit /b 0
