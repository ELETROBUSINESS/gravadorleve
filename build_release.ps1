# Build e empacotamento de release do Gravador Leve
# Uso:
#   .\build_release.ps1
#   .\build_release.ps1 -RepoSlug "SEU_USUARIO/gravador-leve"
#   .\build_release.ps1 -SkipBundleFFmpeg

param(
    [string]$RepoSlug = "",
    [switch]$SkipBundleFFmpeg
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectDir

# 1. Ler versao diretamente de version.py (fonte unica da verdade)
$versionOutput = python -c "import version; print(version.APP_VERSION)"
$AppVersion = ($versionOutput | Select-Object -Last 1).Trim()
if (-not $AppVersion) {
    throw "Nao foi possivel ler APP_VERSION de version.py"
}
Write-Host "==> Versao detectada: $AppVersion" -ForegroundColor Cyan

# 2. Preparar vendor\ffmpeg.exe (opcional, mas habilitado por padrao)
$VendorDir = Join-Path $ProjectDir "vendor"
$VendorFFmpeg = Join-Path $VendorDir "ffmpeg.exe"
if (-not $SkipBundleFFmpeg) {
    if (-not (Test-Path $VendorFFmpeg)) {
        $found = (Get-Command ffmpeg.exe -ErrorAction SilentlyContinue).Source
        if (-not $found) {
            $found = (Get-Command ffmpeg -ErrorAction SilentlyContinue).Source
        }
        if ($found -and (Test-Path $found)) {
            New-Item -ItemType Directory -Force -Path $VendorDir | Out-Null
            Write-Host "==> Copiando FFmpeg para vendor\ffmpeg.exe ($found)" -ForegroundColor Cyan
            Copy-Item -Path $found -Destination $VendorFFmpeg -Force
        } else {
            Write-Warning "ffmpeg.exe nao encontrado no PATH. O instalador sera gerado sem FFmpeg embutido."
        }
    } else {
        Write-Host "==> Usando vendor\ffmpeg.exe existente" -ForegroundColor Cyan
    }
} else {
    Write-Host "==> -SkipBundleFFmpeg ativo: instalador nao incluira vendor\ffmpeg.exe" -ForegroundColor Yellow
}

# 3. Gerar build PyInstaller
Write-Host "==> Executando PyInstaller..." -ForegroundColor Cyan
pyinstaller --noconfirm --clean GravadorLeve.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller falhou com codigo $LASTEXITCODE"
}

# 4. Localizar Inno Setup Compiler
$iscc = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $iscc) {
    throw "Inno Setup 6 (ISCC.exe) nao encontrado."
}

# 5. Compilar instalador
Write-Host "==> Compilando instalador Inno Setup..." -ForegroundColor Cyan
& $iscc "/DMyAppVersion=$AppVersion" "installer.iss"
if ($LASTEXITCODE -ne 0) {
    throw "ISCC.exe falhou com codigo $LASTEXITCODE"
}

# 6. Gerar manifest.json com SHA-256 para GitHub Releases
$SetupName = "GravadorLeve-Setup-$AppVersion.exe"
$SetupPath = Join-Path $ProjectDir "installer_output\$SetupName"
if (-not (Test-Path $SetupPath)) {
    throw "Instalador esperado nao encontrado em $SetupPath"
}

$hash = (Get-FileHash -Path $SetupPath -Algorithm SHA256).Hash.ToLowerInvariant()
$downloadUrl = if ($RepoSlug) {
    "https://github.com/$RepoSlug/releases/download/v$AppVersion/$SetupName"
} else {
    "https://github.com/SEU_USUARIO/SEU_REPO/releases/download/v$AppVersion/$SetupName"
}

$manifest = [ordered]@{
    version = $AppVersion
    download_url = $downloadUrl
    sha256 = $hash
    notes = "Atualizacao v$AppVersion do Gravador Leve."
}

$ManifestPath = Join-Path $ProjectDir "installer_output\manifest.json"
$manifestJson = $manifest | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText($ManifestPath, $manifestJson, [System.Text.UTF8Encoding]::new($false))

$sizeMb = [math]::Round((Get-Item $SetupPath).Length / 1MB, 2)
Write-Host "`n==> Release gerado com sucesso!" -ForegroundColor Green
Write-Host "    Instalador : $SetupPath ($sizeMb MB)"
Write-Host "    Manifesto  : $ManifestPath"
Write-Host "    SHA-256    : $hash"
