# Gate de verificacion del refactor (Fase R0).
# Uso:  powershell -ExecutionPolicy Bypass -File scripts\verificar.ps1
$ErrorActionPreference = "Stop"

$raiz = Split-Path -Parent $PSScriptRoot
Push-Location $raiz
try {
    Write-Host "== pytest =="
    py -3 -m pytest -o addopts="" -q
    if ($LASTEXITCODE -ne 0) {
        throw "pytest ha fallado (codigo $LASTEXITCODE)"
    }

    Write-Host "== compileall =="
    $objetivos = @("main.py", "conftest.py", "scripts", "tests")
    if (Test-Path "app") {
        $objetivos += "app"
    }
    py -3 -m compileall -q $objetivos
    if ($LASTEXITCODE -ne 0) {
        throw "compileall ha fallado (codigo $LASTEXITCODE)"
    }

    Write-Host "GATE OK"
}
finally {
    Pop-Location
}
