param([switch]$SoVerificar)

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
Set-Location -LiteralPath $PSScriptRoot
$Host.UI.RawUI.WindowTitle = "Selrach Translator - instalação"

$LunaUrl = "https://github.com/HIllya51/LunaTranslator/releases/download/v12.1.3.9/LunaTranslator_x64.zip"
$LunaArquivos = "LunaHost64.dll", "LunaHook32.dll", "LunaHook64.dll", "LunaSubprocess32.exe", "LunaSubprocess64.exe"
$VenvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

function Etapa([string]$texto) { Write-Host ""; Write-Host "==> $texto" -ForegroundColor Cyan }
function Ok([string]$texto) { Write-Host "    $texto" -ForegroundColor Green }
function Aviso([string]$texto) { Write-Host "    $texto" -ForegroundColor Yellow }
function Pergunta([string]$texto) {
    $r = Read-Host "    $texto [S/n]"
    return ($r -eq "" -or $r -match "^[sSyY]")
}

function Testar-Python([string]$exe, [string[]]$extra) {
    try {
        $saida = & $exe @extra -c "import sys; print(sys.executable if sys.version_info[:2] == (3, 11) else '')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $saida) { return ($saida | Select-Object -Last 1).Trim() }
    } catch { }
    return $null
}

function Achar-Python {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $p = Testar-Python "py" @("-3.11")
        if ($p) { return $p }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        $p = Testar-Python "python" @()
        if ($p) { return $p }
    }
    $padrao = Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe"
    if (Test-Path $padrao) { return Testar-Python $padrao @() }
    return $null
}

function Pip([string[]]$argumentos) {
    & $VenvPy -m pip @argumentos
    return ($LASTEXITCODE -eq 0)
}

Write-Host ""
Write-Host "  Selrach Translator" -ForegroundColor Magenta
Write-Host "  Instala tudo dentro desta pasta (.venv). Pode rodar de novo quando quiser: o que já está instalado é pulado."

Etapa "Python 3.11"
$python = Achar-Python
if ($python) { Ok "Encontrado: $python" } else { Aviso "Não encontrado." }
$temNvidia = [bool](Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -match "NVIDIA" })
if ($SoVerificar) {
    Etapa "Verificação"
    Write-Host "    Placa NVIDIA: $temNvidia"
    Write-Host "    Ambiente .venv: $(Test-Path $VenvPy)"
    Write-Host "    LunaHook: $(@($LunaArquivos | Where-Object { Test-Path (Join-Path $PSScriptRoot "vn_hook\bin\$_") }).Count) de $($LunaArquivos.Count) arquivos"
    exit 0
}
if (-not $python) {
    if ((Get-Command winget -ErrorAction SilentlyContinue) -and (Pergunta "Instalar o Python 3.11 agora pelo winget?")) {
        winget install -e --id Python.Python.3.11 --scope user --accept-package-agreements --accept-source-agreements
        $python = Achar-Python
    }
    if (-not $python) {
        Aviso "Instale o Python 3.11 pelo python.org (marque 'Add python.exe to PATH') e rode este instalador de novo."
        exit 1
    }
}

Etapa "Ambiente do app (.venv)"
if (-not (Test-Path $VenvPy)) {
    & $python -m venv (Join-Path $PSScriptRoot ".venv")
    if ($LASTEXITCODE -ne 0) { Aviso "Não consegui criar o .venv."; exit 1 }
}
Pip @("install", "--upgrade", "pip", "wheel", "setuptools") | Out-Null
Ok "Pronto."

Etapa "PyTorch"
$indice = if ($temNvidia) { "https://download.pytorch.org/whl/cu128" } else { "https://download.pytorch.org/whl/cpu" }
if ($temNvidia) { Ok "Placa NVIDIA encontrada: instalando a versão com CUDA (~3 GB)." } else { Aviso "Sem placa NVIDIA: a voz e a leitura de tela vão funcionar, mas bem mais devagar." }
& $VenvPy -c "import torch" 2>$null
if ($LASTEXITCODE -ne 0) {
    if (-not (Pip @("install", "torch", "torchvision", "torchaudio", "--index-url", $indice))) { Aviso "Falhou a instalação do PyTorch."; exit 1 }
} else { Ok "Já instalado." }

Etapa "Bibliotecas do app"
if (-not (Pip @("install", "-r", "requirements.txt"))) { Aviso "Falhou a instalação das bibliotecas."; exit 1 }
Ok "Pronto."

Etapa "Voz clonada (opcional)"
& $VenvPy -c "import TTS" 2>$null
if ($LASTEXITCODE -eq 0) {
    Ok "Já instalada."
} elseif (Pergunta "Instalar a voz clonada (XTTS)? Sem ela, a sua voz traduzida sai com a voz do Google.") {
    $ok = Pip @("install", "-r", "requirements-voz.txt")
    if (-not $ok) {
        Aviso "Não deu certo. No Windows a voz clonada precisa do Microsoft C++ Build Tools para compilar."
        if ((Get-Command winget -ErrorAction SilentlyContinue) -and (Pergunta "Instalar o Build Tools agora (uns 3 GB)?")) {
            winget install -e --id Microsoft.VisualStudio.2022.BuildTools --override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
            $ok = Pip @("install", "-r", "requirements-voz.txt")
        }
    }
    if ($ok) { Ok "Pronto. O modelo (~1,9 GB) baixa na primeira vez que você usar a voz." } else { Aviso "Ficou sem a voz clonada. Dá para rodar o instalar.bat de novo depois." }
}

Etapa "LunaHook (VN ao vivo, opcional)"
$bin = Join-Path $PSScriptRoot "vn_hook\bin"
$faltam = @($LunaArquivos | Where-Object { -not (Test-Path (Join-Path $bin $_)) })
if (-not $faltam) {
    Ok "Já instalado."
} else {
    Write-Host "    O LunaHook é do projeto LunaTranslator (GPL-3.0) e lê o texto direto das visual novels."
    if (Pergunta "Baixar do GitHub oficial do LunaTranslator?") {
        $zip = Join-Path $env:TEMP "LunaTranslator_x64.zip"
        $pasta = Join-Path $env:TEMP "LunaTranslator_x64_chape"
        try {
            Invoke-WebRequest $LunaUrl -OutFile $zip -UseBasicParsing -ErrorAction Stop
            Expand-Archive $zip $pasta -Force -ErrorAction Stop
            New-Item -ItemType Directory -Force $bin | Out-Null
            foreach ($a in $LunaArquivos) {
                $achado = Get-ChildItem $pasta -Recurse -Filter $a | Select-Object -First 1
                if ($achado) { Copy-Item $achado.FullName $bin -Force }
            }
        } catch {
            Aviso "O download falhou: $($_.Exception.Message)"
        }
        Remove-Item $zip, $pasta -Recurse -Force -ErrorAction SilentlyContinue
        $faltam = @($LunaArquivos | Where-Object { -not (Test-Path (Join-Path $bin $_)) })
        if ($faltam) { Aviso "Faltaram: $($faltam -join ', ')" } else { Ok "Pronto." }
    }
}

Etapa "Atalho"
$destino = Join-Path ([Environment]::GetFolderPath("Desktop")) "Selrach Translator.lnk"
if ((Test-Path $destino) -or (Pergunta "Criar um atalho na área de trabalho?")) {
    $ws = New-Object -ComObject WScript.Shell
    $atalho = $ws.CreateShortcut($destino)
    $atalho.TargetPath = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
    $atalho.Arguments = '"' + (Join-Path $PSScriptRoot "main.py") + '"'
    $atalho.WorkingDirectory = $PSScriptRoot
    $atalho.IconLocation = Join-Path $PSScriptRoot "assets\icone.ico"
    $atalho.Save()
    Ok "Atalho na área de trabalho."
}

Write-Host ""
Write-Host "  Tudo pronto!" -ForegroundColor Green
Write-Host "  Abra pelo atalho (ou pelo iniciar.bat) e cole a sua chave do Gemini em Configurações."
