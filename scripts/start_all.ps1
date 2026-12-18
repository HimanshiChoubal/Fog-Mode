param(
    [switch]$NoInfra,
    [switch]$NoAgent
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Get-EnvValue($name, $default) {
    $file = Join-Path $root ".env"
    if (Test-Path $file) {
        $line = Get-Content $file | Where-Object { $_ -match ("^\s*" + [regex]::Escape($name) + "\s*=") } | Select-Object -First 1
        if ($line) { return ($line -split "=", 2)[1].Trim() }
    }
    return $default
}

function Port-Listening($port) {
    return [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

function Wait-Http($url, $seconds) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        try { Invoke-RestMethod -Uri $url -TimeoutSec 3 | Out-Null; return $true } catch { Start-Sleep -Seconds 3 }
    }
    return $false
}

function Wait-Healthy($name, $seconds) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        $state = (& docker inspect -f "{{.State.Health.Status}}" $name 2>$null)
        if ($state -eq "healthy") { return }
        Start-Sleep -Seconds 4
    }
    throw "Timed out waiting for $name to become healthy"
}

function Start-Window($title, $workDir, $command) {
    $full = "`$host.UI.RawUI.WindowTitle = '$title'; $command"
    Start-Process powershell -WorkingDirectory $workDir -ArgumentList @("-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $full)
}

$py = Join-Path $root "venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Create the virtual environment first: python -m venv venv" }

$token = Get-EnvValue "INTERNAL_SERVICE_TOKEN" "change-me-to-a-long-random-string"
$adminPw = Get-EnvValue "SEED_ADMIN_PASSWORD" "ChangeMe123!"
$demoPw = Get-EnvValue "SEED_DEMO_PASSWORD" "Demo12345!"
$model = Get-EnvValue "OLLAMA_MODEL" "qwen2.5:3b"

if (-not $NoInfra) {
    Write-Host "== Starting OpenSearch, LocalStack and the policy service" -ForegroundColor Cyan
    $envArgs = @()
    if (Test-Path ".env") { $envArgs = @("--env-file", ".env") }
    & docker compose @envArgs -f infra/compose.yaml up -d --build opensearch localstack policy-service
    if ($LASTEXITCODE -ne 0) { throw "docker compose failed. Is Docker Desktop running?" }
    Wait-Healthy "opensearch" 300
    Wait-Healthy "localstack" 240
    try {
        Invoke-RestMethod -Uri "http://127.0.0.1:9201/fog-stations/_count" -TimeoutSec 5 | Out-Null
    } catch {
        Write-Host "The OpenSearch indices are missing. Run scripts\first_run.ps1 once." -ForegroundColor Yellow
    }
}

if (Port-Listening 8000) {
    Write-Host "Port 8000 is already in use: the delay model service is probably running." -ForegroundColor Yellow
} else {
    Write-Host "== Starting the delay model service (port 8000)" -ForegroundColor Cyan
    $cmd = "`$env:OPENSEARCH_URL='http://127.0.0.1:9201'; `$env:AWS_ENDPOINT_URL='http://127.0.0.1:4566'; `$env:INTERNAL_SERVICE_TOKEN='$token'; & '$py' -m uvicorn app.main:app --port 8000"
    Start-Window "fog-ml-service" (Join-Path $root "ml-service") $cmd
}

if (Port-Listening 8080) {
    Write-Host "Port 8080 is already in use: the backend is probably running." -ForegroundColor Yellow
} else {
    Write-Host "== Starting the backend (port 8080)" -ForegroundColor Cyan
    $cmd = "`$env:OPENSEARCH_URL='http://127.0.0.1:9201'; `$env:AWS_ENDPOINT_URL='http://127.0.0.1:4566'; " +
           "`$env:POLICY_SERVICE_URL='http://127.0.0.1:8002'; `$env:ML_SERVICE_URL='http://127.0.0.1:8000'; " +
           "`$env:AGENT_SERVICE_URL='http://127.0.0.1:8001'; `$env:INTERNAL_SERVICE_TOKEN='$token'; " +
           "`$env:SEED_ADMIN_PASSWORD='$adminPw'; `$env:SEED_DEMO_PASSWORD='$demoPw'; " +
           ".\mvnw.cmd spring-boot:run '-Dspring-boot.run.profiles=local'"
    Start-Window "fog-backend" (Join-Path $root "backend") $cmd
}

if (-not $NoAgent) {
    if (Port-Listening 8001) {
        Write-Host "Port 8001 is already in use: the agent service is probably running." -ForegroundColor Yellow
    } else {
        Write-Host "== Starting the agent service (port 8001)" -ForegroundColor Cyan
        $cmd = "`$env:BACKEND_INTERNAL_URL='http://127.0.0.1:8080'; `$env:INTERNAL_SERVICE_TOKEN='$token'; " +
               "`$env:OLLAMA_HOST='http://127.0.0.1:11434'; `$env:OLLAMA_MODEL='$model'; " +
               "& '$py' -m uvicorn app.main:app --port 8001"
        Start-Window "fog-agent-service" (Join-Path $root "agent-service") $cmd
    }
}

Write-Host "`nWaiting for the services (the backend takes the longest)..."
$mlUp = Wait-Http "http://127.0.0.1:8000/health" 60
$backendUp = Wait-Http "http://127.0.0.1:8080/actuator/health" 240
$agentUp = $NoAgent -or (Wait-Http "http://127.0.0.1:8001/health" 60)
Write-Host ("delay model service: " + $(if ($mlUp) { "up" } else { "NOT up, look at its window" }))
Write-Host ("backend:             " + $(if ($backendUp) { "up" } else { "NOT up, look at its window" }))
if (-not $NoAgent) { Write-Host ("agent service:       " + $(if ($agentUp) { "up" } else { "NOT up, look at its window" })) }
Write-Host "`nOpen http://localhost:8080 . For a full check run: scripts\status.ps1" -ForegroundColor Green