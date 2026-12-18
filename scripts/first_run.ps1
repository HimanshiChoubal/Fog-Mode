param(
    [switch]$SkipImport,
    [switch]$SkipWeather,
    [switch]$SkipTrain
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$py = Join-Path $root "venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Create the virtual environment first: python -m venv venv" }
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example. Change the service token and the passwords." -ForegroundColor Yellow
}

$env:OPENSEARCH_URL = "http://127.0.0.1:9201"
$env:AWS_ENDPOINT_URL = "http://127.0.0.1:4566"
$env:AWS_ACCESS_KEY_ID = "test"
$env:AWS_SECRET_ACCESS_KEY = "test"
$env:AWS_DEFAULT_REGION = "ap-south-1"

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }

function Run($file, [string[]]$arguments) {
    & $file @arguments
    if ($LASTEXITCODE -ne 0) { throw "Failed: $file $($arguments -join ' ')" }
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

Step "Starting OpenSearch, LocalStack and the policy service"
Run "docker" @("compose", "--env-file", ".env", "-f", "infra/compose.yaml", "up", "-d", "--build",
               "opensearch", "localstack", "policy-service")
Wait-Healthy "opensearch" 300
Wait-Healthy "localstack" 240

Step "Creating the OpenSearch indices and loading the timetable"
Run "powershell" @("-ExecutionPolicy", "Bypass", "-File", "infra\opensearch\seed\create_indices.ps1",
                   "-OpenSearchUrl", $env:OPENSEARCH_URL)
Run $py @("infra\opensearch\seed\load_seed_data.py")

if (-not $SkipImport) {
    Step "Importing the delay history"
    $data = "data\external\pjay"
    if (Test-Path $data) {
        Run $py @("training\datasets\import_history.py", $data)
    } else {
        Write-Host "Skipped: $data was not found. Download the dataset there, then run this script again." -ForegroundColor Yellow
    }
}

if (-not $SkipWeather) {
    Step "Downloading weather (continues where it stopped)"
    try { Run $py @("training\features\backfill_weather.py", "--only-missing") }
    catch { Write-Host "Weather step failed: $($_.Exception.Message)" -ForegroundColor Yellow }
}

if (-not $SkipTrain) {
    Step "Building the dataset and training the model"
    try {
        Run $py @("training\datasets\build_dataset.py")
        Run $py @("training\models\train_quantile.py")
    } catch { Write-Host "Training step failed: $($_.Exception.Message)" -ForegroundColor Yellow }
}

Write-Host "`nDone. Start the application containers with:" -ForegroundColor Green
Write-Host "  docker compose --env-file .env -f infra/compose.yaml --profile app up -d --build"