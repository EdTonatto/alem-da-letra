param([string]$Tag = 'tauri-v6.0.2')
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot
$packages = Join-Path $PSScriptRoot 'packages'
$work = Join-Path $env:RUNNER_TEMP ('studio-modules-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force $packages,$work | Out-Null
function Check { if ($LASTEXITCODE -ne 0) { throw "Command failed: $LASTEXITCODE" } }
function Install-Wheels($target,$requirements) {
    python -m pip install --disable-pip-version-check --only-binary=:all: --no-compile --target $target -r $requirements
    Check
}
function Fetch($url,$name) {
    $file = Join-Path $work $name
    Invoke-WebRequest $url -OutFile $file
    return $file
}
try {
    $core = Join-Path $work 'core'
    New-Item -ItemType Directory -Force $core | Out-Null
    Expand-Archive (Fetch 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip' 'python.zip') $core
    @('python312.zip','.','Lib/site-packages','import site') | Set-Content "$core/python312._pth" -Encoding ascii
    Install-Wheels "$core/Lib/site-packages" "$PSScriptRoot/requirements-core.txt"
    # Embedded Python also needs component paths in child processes.
    @'
import os
import sys
for path in os.environ.get("STUDIO_MODULE_PATHS", "").split(os.pathsep):
    if path and path not in sys.path:
        sys.path.append(path)
'@ | Set-Content "$core/Lib/site-packages/sitecustomize.py" -Encoding ascii
    $vs = Join-Path $env:ProgramFiles 'Microsoft Visual Studio/2022'
    $crt = Get-ChildItem $vs -Directory -Recurse -Filter 'Microsoft.VC143.CRT' -ErrorAction SilentlyContinue | Where-Object { $_.FullName -match '[\\/]x64[\\/]' } | Select-Object -First 1
    if ($crt) { Copy-Item "$($crt.FullName)/*.dll" $core -Force }
    $media = Join-Path $work 'media'
    New-Item -ItemType Directory -Force $media | Out-Null
    Expand-Archive (Fetch 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' 'ffmpeg.zip') "$work/ffmpeg"
    foreach ($name in @('ffmpeg.exe','ffprobe.exe')) {
      $file = Get-ChildItem "$work/ffmpeg" -Recurse -Filter $name | Select-Object -First 1
      if (!$file) { throw "Missing $name" }; Copy-Item $file.FullName $media
    }
    if ($env:GITHUB_PATH) {
        $ciMedia = Join-Path $env:RUNNER_TEMP 'studio-ci-media'
        New-Item -ItemType Directory -Force $ciMedia | Out-Null
        Copy-Item "$media/ffmpeg.exe","$media/ffprobe.exe" $ciMedia -Force
        $ciMedia | Out-File -FilePath $env:GITHUB_PATH -Append -Encoding utf8
    }
    Get-ChildItem "$work/ffmpeg" -Recurse -File | Where-Object { $_.Name -match '^LICENSE' } | Select-Object -First 1 | Copy-Item -Destination "$media/LICENSE.txt"
    Install-Wheels "$work/transcription" "$repo/requirements-transcricao.txt"
    Install-Wheels "$work/renderer" "$PSScriptRoot/requirements-renderer.txt"
    $env:PYTHONPATH = "$work/renderer"
    $env:PLAYWRIGHT_BROWSERS_PATH = "$work/chromium"
    python -m playwright install chromium --only-shell
    Check
    Remove-Item Env:PYTHONPATH
    Remove-Item Env:PLAYWRIGHT_BROWSERS_PATH
    Install-Wheels "$work/import-tools/Lib" "$repo/requirements-downloads.txt"
    New-Item -ItemType Directory -Force "$work/import-tools/bin" | Out-Null
    Expand-Archive (Fetch 'https://github.com/denoland/deno/releases/download/v2.6.0/deno-x86_64-pc-windows-msvc.zip' 'deno.zip') "$work/import-tools/bin"
    # Build/runtime smoke test using the exact separated directory layout.
    $env:STUDIO_MODULE_PATHS = "$work/renderer;$work/transcription;$work/import-tools/Lib"
    & "$core/python.exe" -c "import os,sys; sys.path.extend(os.environ['STUDIO_MODULE_PATHS'].split(';')); import fastapi,uvicorn,playwright,faster_whisper,av,yt_dlp; print('Modular imports OK')"
    Check
    Remove-Item Env:STUDIO_MODULE_PATHS
    python "$PSScriptRoot/package-modules.py" $work $packages $Tag "$PSScriptRoot/src-tauri/modules.json"
    Check
} finally {
    Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
}
