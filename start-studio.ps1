$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path $python)) { throw 'Install the local dependencies described in README.md first.' }
Push-Location studio
try {
    if (-not (Test-Path node_modules)) { npm.cmd ci; if ($LASTEXITCODE -ne 0) {throw 'Frontend dependency install failed.'} }
    npm.cmd run build
    if ($LASTEXITCODE -ne 0) {throw 'Studio build failed.'}
} finally { Pop-Location }
$model = Get-Item .runtime/director/*.gguf -ErrorAction SilentlyContinue | Select-Object -First 1
$runner = Get-ChildItem .runtime/director/bin -Recurse -Filter llama-server.exe -ErrorAction SilentlyContinue | Select-Object -First 1
if ($model -and $runner -and -not (Get-NetTCPConnection -LocalPort 8092 -State Listen -ErrorAction SilentlyContinue)) {
    $arguments = @('-m', ('"' + $model.FullName + '"'), '--host','127.0.0.1','--port','8092','--ctx-size','2048','--parallel','1','--threads','4','--n-gpu-layers','0')
    Start-Process -FilePath $runner.FullName -ArgumentList $arguments -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardOutput .runtime/director-out.log -RedirectStandardError .runtime/director-err.log
}
if (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) {
    Write-Host 'A service already listens on port 8765. The local studio address is http://127.0.0.1:8765'
} else {
    Write-Host 'Open http://127.0.0.1:8765. Keep this terminal open during rendering.'
    & $python -m uvicorn api.main:app --host 127.0.0.1 --port 8765
}

