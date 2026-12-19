param([switch]$SkipAgent)

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$py = Join-Path $root "venv\Scripts\python.exe"

Write-Host "== 1. Status of every service" -ForegroundColor Cyan
& powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "status.ps1")

Write-Host "`n== 2. Regression cases" -ForegroundColor Cyan
& $py eval\regression\run_regression.py
$regression = $LASTEXITCODE

if (-not $SkipAgent) {
    Write-Host "`n== 3. Warming up the language model (the first call is slow)" -ForegroundColor Cyan
    $token = "change-me-to-a-long-random-string"
    if (Test-Path ".env") {
        $line = Get-Content ".env" | Where-Object { $_ -match "^\s*INTERNAL_SERVICE_TOKEN\s*=" } | Select-Object -First 1
        if ($line) { $token = ($line -split "=", 2)[1].Trim() }
    }
    $body = '{"message":"I take 12723 from NGP to NDLS on 26 Dec 2026, then 12497 from NDLS to ASR","today":"2026-12-17"}'
    $started = Get-Date
    try {
        $r = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8001/v1/chat" -Headers @{ "X-Internal-Token" = $token } `
            -ContentType "application/json" -Body $body -TimeoutSec 600
        $secs = [math]::Round(((Get-Date) - $started).TotalSeconds)
        Write-Host "agent answered in $secs s: status $($r.status), written by $($r.source)"
        Write-Host "Run this again right before the demo. The second call should be much faster."
    } catch {
        Write-Host "The agent did not answer: $($_.Exception.Message)" -ForegroundColor Red
    }
}

Write-Host ""
if ($regression -eq 0) {
    Write-Host "Regression cases pass. Check the status lines above before you start." -ForegroundColor Green
} else {
    Write-Host "Some regression cases failed. Fix or understand them before the demo." -ForegroundColor Red
}