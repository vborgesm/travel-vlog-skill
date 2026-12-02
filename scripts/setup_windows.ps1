# Instala as dependencias locais da skill travel-vlog no Windows 10/11 (executar uma unica vez).
# Uso: powershell -ExecutionPolicy Bypass -File setup_windows.ps1
$ErrorActionPreference = "Stop"

function Update-SessionPath {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
              [Environment]::GetEnvironmentVariable("Path", "User") + ";" +
              "$env:LOCALAPPDATA\Microsoft\WinGet\Links;" + $env:Path
}

# Pacotes em cada gerenciador: winget (Windows 10/11), Scoop ou Chocolatey (alternativas
# quando o winget nao existe, como no Windows Server e em Windows 10 antigos).
$Packages = @{
  ffmpeg = @{ winget = "Gyan.FFmpeg"; scoop = "ffmpeg"; choco = "ffmpeg" }
  python = @{ winget = "Python.Python.3.12"; scoop = "versions/python312"; choco = "python312" }
}

function Install-Package([string]$name) {
  $p = $Packages[$name]
  if (Get-Command winget -ErrorAction SilentlyContinue) {
    Write-Host "Instalando $name com winget ..."
    winget install --id $p.winget -e --source winget --accept-source-agreements --accept-package-agreements
  } elseif (Get-Command scoop -ErrorAction SilentlyContinue) {
    Write-Host "Instalando $name com Scoop ..."
    if ($p.scoop -like "versions/*") { scoop bucket add versions 2>$null | Out-Null }
    scoop install $p.scoop
  } elseif (Get-Command choco -ErrorAction SilentlyContinue) {
    Write-Host "Instalando $name com Chocolatey ..."
    choco install $p.choco -y --no-progress
  } else {
    throw "Nenhum gerenciador de pacotes encontrado (winget, Scoop ou Chocolatey). Instale o 'Instalador de Aplicativo' pela Microsoft Store para ter o winget, ou instale $name manualmente, e rode de novo."
  }
  Update-SessionPath
}

function Find-Python {
  # ignora o atalho da Microsoft Store, que existe mesmo sem o Python instalado
  $cands = @(@("py", "-3.12"), @("py", "-3.13"), @("py", "-3.11"), @("python"))
  # caminhos usados pelo instalador oficial, Chocolatey e Scoop (podem estar fora do PATH)
  foreach ($d in @("$env:LOCALAPPDATA\Programs\Python\Python312", "$env:SystemDrive\Python312",
                   "$env:ProgramFiles\Python312", "$env:USERPROFILE\scoop\apps\python312\current")) {
    $exe = Join-Path $d "python.exe"
    if (Test-Path $exe) { $cands += ,@($exe) }
  }
  foreach ($c in $cands) {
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
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { Install-Package "ffmpeg" }
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { throw "ffmpeg ainda nao encontrado. Abra um novo terminal e rode de novo." }

$python = Find-Python
if (-not $python) { Install-Package "python"; $python = Find-Python }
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
