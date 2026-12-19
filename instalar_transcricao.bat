@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    echo Execute instalar.bat primeiro.
    pause
    exit /b 1
)
.venv\Scripts\python.exe -m pip install -r requirements-transcricao.txt
if errorlevel 1 (
    echo Falha na instalacao. Confira a internet, Python 3.11/3.12 64 bits e espaco em disco.
    pause
    exit /b 1
)
echo Instalado. Na primeira analise o modelo Whisper sera baixado. Reinicie o Studio.
pause
