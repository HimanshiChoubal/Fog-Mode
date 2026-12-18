param([switch]$Infra)

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

foreach ($port in 8080, 8000, 8001) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
        if (-not $p) { continue }
        if ($p.ProcessName -match "^(java|python|pythonw|uvicorn)") {
            Stop-Process -Id $p.Id -Force
            Write-Host "Stopped $($p.ProcessName) (pid $($p.Id)) on port $port"
        } else {
            Write-Host "Port $port is held by $($p.ProcessName). That is not one of this project's own processes (a container, perhaps), so it was left alone." -ForegroundColor Yellow
        }
    }
}

if ($Infra) {
    $envArgs = @()
    if (Test-Path ".env") { $envArgs = @("--env-file", ".env") }
    & docker compose @envArgs -f infra/compose.yaml stop
}

Write-Host "Done. The windows that start_all.ps1 opened can be closed by hand."