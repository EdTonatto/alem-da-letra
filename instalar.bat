@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
    echo Instale Python 3.11 ou 3.12 de https://www.python.org/downloads/windows/ e marque Add Python to PATH.
    pause
    exit /b 1
)
py -3.12 -m venv .venv
if errorlevel 1 py -3.11 -m venv .venv
if errorlevel 1 goto erro
.venv\Scripts\python.exe -m pip install --upgrade pip
if errorlevel 1 goto erro
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto erro
.venv\Scripts\python.exe -m playwright install chromium --only-shell
if errorlevel 1 goto erro
echo Instalado! Execute configurar.bat e depois iniciar.bat.
pause
exit /b 0
:erro
echo Nao foi possivel concluir a instalacao. Confira Python 3.11/3.12 e a internet.
pause
exit /b 1
