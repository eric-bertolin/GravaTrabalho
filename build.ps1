# Gera dist\GravaTrabalho\GravaTrabalho.exe (com o FFmpeg embutido).
# Uso:  powershell -ExecutionPolicy Bypass -File build.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    python -m venv .venv
    & $py -m pip install -r requirements-dev.txt
}

# 1) FFmpeg: copia ffmpeg.exe e ffprobe.exe do PATH para vendor\ffmpeg
New-Item -ItemType Directory -Force vendor\ffmpeg | Out-Null
foreach ($t in "ffmpeg", "ffprobe") {
    if (-not (Test-Path "vendor\ffmpeg\$t.exe")) {
        $src = (Get-Command $t -ErrorAction SilentlyContinue).Source
        if (-not $src) { throw "$t.exe não encontrado. Instale com: winget install Gyan.FFmpeg" }
        Copy-Item $src "vendor\ffmpeg\$t.exe"
    }
}

# 2) Ícone
& $py tools\make_icon.py

# 3) Testes
& $py -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Testes falharam" }

# 4) Empacotamento
& $py -m PyInstaller --noconfirm --clean --windowed --name GravaTrabalho `
    --icon assets\icon.ico `
    --add-binary "vendor\ffmpeg\ffmpeg.exe;ffmpeg" `
    --add-binary "vendor\ffmpeg\ffprobe.exe;ffmpeg" `
    --collect-data soundcard `
    --hidden-import pynput.mouse._win32 --hidden-import pynput.keyboard._win32 `
    --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets `
    --exclude-module PySide6.QtPdf --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick `
    --exclude-module PySide6.QtQml --exclude-module tkinter --exclude-module pytest `
    run.py
Write-Host "`nPronto: dist\GravaTrabalho\GravaTrabalho.exe" -ForegroundColor Green
