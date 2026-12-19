$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Wait-Healthy($name, $seconds) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        $state = (& docker inspect -f "{{.State.Health.Status}}" $name 2>$null)
        if ($state -eq "healthy") { return $true }
        Start-Sleep -Seconds 4
    }
    return $false
}

function Search-Works {
    try {
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:9201/fog-delay-history/_count" -TimeoutSec 10
        return ($r.count -gt 0)
    } catch { return $false }
}

$envArgs = @()
if (Test-Path ".env") { $envArgs = @("--env-file", ".env") }

Write-Host "== Stopping anything left from before (the project's own processes only)" -ForegroundColor Cyan
& powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "stop_all.ps1")

Write-Host "`n== Stopping LocalStack (not needed in demo mode)" -ForegroundColor Cyan
& docker stop localstack 2>&1 | Out-Null

Write-Host "`n== Starting OpenSearch and the policy service" -ForegroundColor Cyan
& docker compose @envArgs -f infra/compose.yaml up -d opensearch policy-service
if (-not (Wait-Healthy "opensearch" 300)) { throw "OpenSearch did not become healthy. Run: docker logs opensearch --tail 30" }

if (-not (Search-Works)) {
    Write-Host "A search did not answer in time. Restarting OpenSearch once..." -ForegroundColor Yellow
    & docker restart opensearch | Out-Null
    if (-not (Wait-Healthy "opensearch" 300)) { throw "OpenSearch did not become healthy after the restart." }
    if (-not (Search-Works)) { throw "OpenSearch still cannot answer a search, or the delay history is empty. Run: docker logs opensearch --tail 30  and  curl.exe http://127.0.0.1:9201/_cat/indices?v" }
}
Write-Host "OpenSearch answers searches." -ForegroundColor Green

$env:FOG_STORAGE_MODE = "memory"
$env:INCLUDE_MOCK = "false"

Write-Host "`n== Starting the delay model service, the backend and the agent" -ForegroundColor Cyan
& powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "start_all.ps1") -NoInfra

Write-Host "`nDemo mode: accounts and saved journeys live in memory and are lost when the backend stops." -ForegroundColor Yellow
Write-Host "Log in as demo@fogmode.local (password Demo12345! unless you changed it in .env)."