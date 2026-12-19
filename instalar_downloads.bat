@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Execute instalar.bat primeiro.
    pause
    exit /b 1
)
.venv\Scripts\python.exe -m pip install --upgrade -r requirements-downloads.txt
if errorlevel 1 (
    echo Falha ao instalar yt-dlp. Cheque a internet.
    pause
    exit /b 1
)
where ffmpeg >nul 2>nul
if errorlevel 1 echo Instale FFmpeg completo: winget install --id Gyan.FFmpeg -e
where ffprobe >nul 2>nul
if errorlevel 1 echo Instale FFprobe junto ao FFmpeg: winget install --id Gyan.FFmpeg -e
where deno >nul 2>nul
if errorlevel 1 echo Instale Deno: winget install --id DenoLand.Deno -e
echo Execute os comandos indicados, se houver. Feche o Studio e todos os terminais e reabra iniciar.bat.
echo Para atualizar o downloader futuramente, execute este arquivo novamente.
pause
