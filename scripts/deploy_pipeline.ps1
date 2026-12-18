param([switch]$DisableSchedules)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location (Join-Path $root "pipeline")

$env:AWS_ACCESS_KEY_ID = "test"
$env:AWS_SECRET_ACCESS_KEY = "test"
$env:AWS_DEFAULT_REGION = "ap-south-1"
$env:AWS_ENDPOINT_URL = "http://127.0.0.1:4566"

$sam = Join-Path $root "venv\Scripts\samlocal.exe"
if (-not (Test-Path $sam)) { $sam = "samlocal" }

# The weather function needs its own copy of the station file
Copy-Item (Join-Path $root "data\stations\stations.json") (Join-Path $root "pipeline\functions\weather_fetcher\stations.json") -Force

& docker inspect -f "{{.State.Health.Status}}" localstack 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { throw "LocalStack is not running. Start it first: docker compose -f infra/compose.yaml up -d localstack" }

& $sam build
if ($LASTEXITCODE -ne 0) { throw "sam build failed" }
& $sam deploy
if ($LASTEXITCODE -ne 0) { throw "sam deploy failed" }

Write-Host "`nFunctions now in LocalStack:"
& docker exec localstack awslocal lambda list-functions --query "Functions[].FunctionName" --output text 2>&1 | Write-Host
Write-Host "`nSchedule rules:"
$rules = (& docker exec localstack awslocal events list-rules --query "Rules[].Name" --output text 2>&1 | Out-String)
Write-Host $rules

if ($DisableSchedules) {
    foreach ($name in ($rules -split "\s+" | Where-Object { $_ -match "^fog-" })) {
        & docker exec localstack awslocal events disable-rule --name $name 2>&1 | Out-Null
        Write-Host "Disabled $name"
    }
    Write-Host "The collector writes only mock data, which is never used for training, so the schedules are not needed yet."
}