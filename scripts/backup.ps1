$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$stamp = Get-Date -Format "yyyyMMdd-HHmm"
$dest = Join-Path $root "backup\$stamp"
New-Item -ItemType Directory -Force $dest | Out-Null

foreach ($item in @(
        @("data\external\weather", "weather"),
        @("ml-service\model_store", "model_store"),
        @("training\datasets\out", "dataset"),
        @("eval\calibration-reports", "calibration-reports"),
        @("eval\agent-consistency\results.json", "agent-results.json"))) {
    $src = Join-Path $root $item[0]
    if (Test-Path $src) {
        Copy-Item $src (Join-Path $dest $item[1]) -Recurse -Force
        Write-Host "saved $($item[0])"
    } else {
        Write-Host "skipped $($item[0]) (not found)" -ForegroundColor Yellow
    }
}
Write-Host "`nBackup written to $dest (secrets in .env are deliberately not copied)." -ForegroundColor Green