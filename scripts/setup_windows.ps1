# Instala as dependencias locais da skill travel-vlog no Windows 10/11 (executar uma unica vez).
# Uso: powershell -ExecutionPolicy Bypass -File setup_windows.ps1
$ErrorActionPreference = "Stop"

function Update-SessionPath {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
              [Environment]::GetEnvironmentVariable("Path", "User") + ";" +
              "$env:LOCALAPPDATA\Microsoft\WinGet\Links;" + $env:Path
}

function Install-Package([string]$id) {
  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    throw "winget nao encontrado. Instale o 'Instalador de Aplicativo' pela Microsoft Store, ou instale $id manualmente, e rode de novo."
  }
  Write-Host "Instalando $id ..."
  winget install --id $id -e --source winget --accept-source-agreements --accept-package-agreements
  Update-SessionPath
}

function Find-Python {
  # ignora o atalho da Microsoft Store, que existe mesmo sem o Python instalado
  foreach ($c in @(@("py", "-3.12"), @("py", "-3.13"), @("py", "-3.11"), @("python"))) {
    if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
    $rest = @($c | Select-Object -Skip 1)
    $old = $ErrorActionPreference; $ErrorActionPreference = "SilentlyContinue"
    $exe = & $c[0] @rest -c "import sys; print(sys.executable if (3,10) <= sys.version_info[:2] <= (3,13) and sys.maxsize > 2**32 else '')" 2>$null
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $old
    if ($ok -and $exe) { return "$exe".Trim() }
  }
  return $null
}

Update-SessionPath
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { Install-Package "Gyan.FFmpeg" }
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { throw "ffmpeg ainda nao encontrado. Abra um novo terminal e rode de novo." }

$python = Find-Python
if (-not $python) { Install-Package "Python.Python.3.12"; $python = Find-Python }
if (-not $python) { throw "Python 3.10 a 3.13 (64 bits) nao encontrado. Abra um novo terminal e rode de novo." }

$venv = Join-Path $env:USERPROFILE ".travel-vlog-venv"
$py = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $py)) {
  & $python -m venv $venv
  if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o ambiente Python." }
}
& $py -m pip install --upgrade pip -q
& $py -m pip install -q numpy opencv-python-headless pillow faster-whisper
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar as dependencias Python." }

Write-Host ""
Write-Host "Verificando filtros do ffmpeg:"
$filters = & ffmpeg -hide_banner -filters
foreach ($f in "zscale", "tonemap", "vidstabdetect", "lut3d", "loudnorm") {
  if ($filters | Select-String -SimpleMatch " $f " -Quiet) { Write-Host "  ok  $f" } else { Write-Host "  --  $f (opcional, sera contornado)" }
}
Write-Host ""
Write-Host "Pronto. Interpretador da skill: $py"
exit 0
