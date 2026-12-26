$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$runtime = Join-Path $here 'runtime'
$python = Join-Path $runtime 'python'
$bin = Join-Path $runtime 'bin'
$temp = Join-Path ([System.IO.Path]::GetTempPath()) ('alem-runtime-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $python,$bin,$temp -Force | Out-Null
try {
    $version = '3.12.10'
    Invoke-WebRequest "https://www.python.org/ftp/python/$version/python-$version-embed-amd64.zip" -OutFile "$temp/python.zip"
    Expand-Archive "$temp/python.zip" -DestinationPath $python -Force
    @('python312.zip','.','Lib/site-packages','../../backend','import site') | Set-Content "$python/python312._pth" -Encoding ascii
    $repo = Split-Path $here
    $packages = Join-Path $python 'Lib/site-packages'
    & python -m pip install --disable-pip-version-check --only-binary=:all: --target $packages -r "$repo/requirements.txt" -r "$repo/requirements-transcricao.txt" -r "$repo/requirements-downloads.txt"
    if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed' }
    $env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $runtime 'chromium'
    & "$python/python.exe" -m playwright install chromium --only-shell
    if ($LASTEXITCODE -ne 0) { throw 'Chromium installation failed' }
    Invoke-WebRequest 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile "$temp/ffmpeg.zip"
    Expand-Archive "$temp/ffmpeg.zip" -DestinationPath "$temp/ffmpeg" -Force
    foreach($name in @('ffmpeg.exe','ffprobe.exe')) {
      $file = Get-ChildItem "$temp/ffmpeg" -Recurse -Filter $name | Select-Object -First 1
      if (!$file) { throw "Missing $name" }
      Copy-Item $file.FullName "$bin/$name" -Force
    }
    Invoke-WebRequest 'https://github.com/denoland/deno/releases/download/v2.6.0/deno-x86_64-pc-windows-msvc.zip' -OutFile "$temp/deno.zip"
    Expand-Archive "$temp/deno.zip" -DestinationPath $bin -Force
    $vs = Join-Path $env:ProgramFiles 'Microsoft Visual Studio/2022'
    $crt = Get-ChildItem $vs -Directory -Recurse -Filter 'Microsoft.VC143.CRT' -ErrorAction SilentlyContinue | Where-Object { $_.FullName -match '[\\/]x64[\\/]' } | Select-Object -First 1
    if ($crt) { Copy-Item "$($crt.FullName)/*.dll" $python -Force }
    $env:PATH = "$bin;$env:PATH"
    if ($env:GITHUB_PATH) { $bin | Out-File -FilePath $env:GITHUB_PATH -Append -Encoding utf8 }
    & "$python/python.exe" -c "import fastapi, uvicorn, faster_whisper, av, yt_dlp, importlib.metadata; print(importlib.metadata.version('yt-dlp-ejs'))"
    if($LASTEXITCODE -ne 0) {throw 'Bundled Python import smoke test failed'}
    # Render frames on the same bundled host that will be shipped to Windows.
    $env:STUDIO_TEST_HTML = '1'
    & "$python/python.exe" -c "import sys, unittest; sys.path.insert(0, sys.argv[1]); suite=unittest.defaultTestLoader.discover(sys.argv[1]+'/tests', pattern='test_quiz_motion.py'); sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())" $repo
    if($LASTEXITCODE -ne 0) {throw 'Bundled HTML render smoke test failed'}
} finally { Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue }
