# Build e empacotamento de release do Gravador Leve
# Gera dois instaladores:
#   - GravadorLeve-Setup-X.Y.Z.exe  (instalacao nova, com FFmpeg embutido)
#   - GravadorLeve-Update-X.Y.Z.exe (update leve ~10 MB, sem reempacotar FFmpeg)
# O manifest.json do auto-update aponta sempre para o pacote leve (Update).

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

# 2. Preparar vendor\ffmpeg.exe para o Setup completo
$VendorDir = Join-Path $ProjectDir "vendor"
$VendorFFmpeg = Join-Path $VendorDir "ffmpeg.exe"
$HasFFmpeg = $false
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
            $HasFFmpeg = $true
        } else {
            Write-Warning "ffmpeg.exe nao encontrado no PATH. O Setup completo sera gerado sem FFmpeg embutido."
        }
    } else {
        Write-Host "==> Usando vendor\ffmpeg.exe existente" -ForegroundColor Cyan
        $HasFFmpeg = $true
    }
}

# 3. Limpar instaladores antigos em installer_output para nao lotar o disco
$OutDir = Join-Path $ProjectDir "installer_output"
if (Test-Path $OutDir) {
    Get-ChildItem $OutDir -Filter "GravadorLeve-*.exe" -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
} else {
    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
}

# 4. Gerar build PyInstaller
Write-Host "==> Executando PyInstaller..." -ForegroundColor Cyan
pyinstaller --noconfirm --clean GravadorLeve.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller falhou com codigo $LASTEXITCODE"
}

# 5. Localizar Inno Setup Compiler
$iscc = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $iscc) {
    throw "Inno Setup 6 (ISCC.exe) nao encontrado."
}

# 6. Compilar pacote de UPDATE leve (sem FFmpeg)
Write-Host "==> Compilando pacote de update leve (sem FFmpeg)..." -ForegroundColor Cyan
& $iscc "/DMyAppVersion=$AppVersion" "/DBundleFFmpeg=0" "/DOutputPrefix=GravadorLeve-Update" "installer.iss"
if ($LASTEXITCODE -ne 0) {
    throw "ISCC.exe (Update leve) falhou com codigo $LASTEXITCODE"
}

# 7. Compilar pacote SETUP completo (com FFmpeg embutido, se disponivel)
if ($HasFFmpeg) {
    Write-Host "==> Compilando instalador completo (com FFmpeg)..." -ForegroundColor Cyan
    & $iscc "/DMyAppVersion=$AppVersion" "/DBundleFFmpeg=1" "/DOutputPrefix=GravadorLeve-Setup" "installer.iss"
    if ($LASTEXITCODE -ne 0) {
        throw "ISCC.exe (Setup completo) falhou com codigo $LASTEXITCODE"
    }
}

# 8. Gerar manifest.json (UTF-8 sem BOM) apontando para o UPDATE leve
$UpdateName = "GravadorLeve-Update-$AppVersion.exe"
$UpdatePath = Join-Path $OutDir $UpdateName
if (-not (Test-Path $UpdatePath)) {
    throw "Pacote de update esperado nao encontrado em $UpdatePath"
}

$hash = (Get-FileHash -Path $UpdatePath -Algorithm SHA256).Hash.ToLowerInvariant()
$downloadUrl = if ($RepoSlug) {
    "https://github.com/$RepoSlug/releases/download/v$AppVersion/$UpdateName"
} else {
    "https://github.com/SEU_USUARIO/SEU_REPO/releases/download/v$AppVersion/$UpdateName"
}

$manifest = [ordered]@{
    version = $AppVersion
    download_url = $downloadUrl
    sha256 = $hash
    notes = "Atualizacao v$AppVersion do Gravador Leve."
}

$ManifestPath = Join-Path $OutDir "manifest.json"
$manifestJson = $manifest | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText($ManifestPath, $manifestJson, [System.Text.UTF8Encoding]::new($false))

$updateMb = [math]::Round((Get-Item $UpdatePath).Length / 1MB, 2)
Write-Host "`n==> Release gerado com sucesso!" -ForegroundColor Green
Write-Host "    Update leve: $UpdatePath ($updateMb MB)"
$SetupPath = Join-Path $OutDir "GravadorLeve-Setup-$AppVersion.exe"
if (Test-Path $SetupPath) {
    $setupMb = [math]::Round((Get-Item $SetupPath).Length / 1MB, 2)
    Write-Host "    Setup full : $SetupPath ($setupMb MB)"
}
Write-Host "    Manifesto  : $ManifestPath"
Write-Host "    SHA-256    : $hash"
