param([switch]$Deep)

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

$token = Get-EnvValue "INTERNAL_SERVICE_TOKEN" "change-me-to-a-long-random-string"
$model = Get-EnvValue "OLLAMA_MODEL" "qwen2.5:3b"
$headers = @{ "X-Internal-Token" = $token }
$script:failures = @()

function Check($name, [scriptblock]$test, $hint) {
    try {
        $detail = & $test
        Write-Host ("[ OK ] {0,-36} {1}" -f $name, $detail) -ForegroundColor Green
    } catch {
        Write-Host ("[FAIL] {0,-36} {1}" -f $name, $_.Exception.Message) -ForegroundColor Red
        $script:failures += [pscustomobject]@{ Name = $name; Hint = $hint }
    }
}

function Get-Json($url, $hdr) {
    if ($hdr) { return Invoke-RestMethod -Uri $url -Headers $hdr -TimeoutSec 6 }
    return Invoke-RestMethod -Uri $url -TimeoutSec 6
}

Write-Host "== Ports" -ForegroundColor Cyan
foreach ($pair in @(@(9201, "OpenSearch"), @(4566, "LocalStack"), @(8002, "Policy service"), @(8000, "Delay model service"),
                    @(8001, "Agent service"), @(8080, "Backend"), @(11434, "Ollama"))) {
    $conn = Get-NetTCPConnection -LocalPort $pair[0] -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    $owner = "nothing is listening"
    if ($conn) {
        $proc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
        $owner = if ($proc) { $proc.ProcessName } else { "pid " + $conn.OwningProcess }
    }
    Write-Host ("  {0,-6} {1,-22} {2}" -f $pair[0], $pair[1], $owner)
}

Write-Host "`n== Checks" -ForegroundColor Cyan

Check "Docker" {
    & docker info 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Docker is not running" }
    "running"
} "Open Docker Desktop and wait until it says it is running."

foreach ($name in "opensearch", "localstack", "policy-service") {
    Check "Container $name" {
        $s = & docker inspect -f "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}" $name 2>$null
        if ($LASTEXITCODE -ne 0) { throw "container not found" }
        if ($s -notmatch "^running") { throw $s.Trim() }
        $s.Trim()
    } "docker compose -f infra/compose.yaml up -d $name"
}

Check "OpenSearch answers" {
    $r = Get-Json "http://127.0.0.1:9201"
    "version " + $r.version.number
} "Start it: docker compose -f infra/compose.yaml up -d opensearch"

foreach ($index in "fog-stations", "fog-timetable", "fog-delay-history") {
    Check "Index $index" {
        $c = (Get-Json "http://127.0.0.1:9201/$index/_count").count
        if ($c -lt 1) { throw "empty" }
        "$c documents"
    } "Run scripts\first_run.ps1 (it creates the indices and loads the data)."
}

Check "LocalStack answers" {
    Get-Json "http://127.0.0.1:4566/_localstack/health" | Out-Null
    "up"
} "Start it: docker compose -f infra/compose.yaml up -d localstack"

Check "DynamoDB tables" {
    $raw = (& docker exec localstack awslocal dynamodb list-tables 2>&1 | Out-String)
    $n = ([regex]::Matches($raw, "fog_(users|journeys|predictions|feedback)")).Count
    if ($n -lt 4) { throw "found $n of 4 tables" }
    "4 tables"
} "Wait 30 seconds after LocalStack starts. If still missing, see docs\runtime-notes.md (bootstrap script)."

Check "Policy service" {
    $r = Get-Json "http://127.0.0.1:8002/health"
    "$($r.policyCount) policies"
} "docker compose -f infra/compose.yaml up -d --build policy-service"

Check "Delay model service" {
    $r = Get-Json "http://127.0.0.1:8000/health"
    if ($r.historyStore -ne "up") { throw "cannot reach the delay history" }
    "history store up"
} "Start it with scripts\start_all.ps1, or from ml-service: uvicorn app.main:app --port 8000"

Check "Registered model" {
    $p = Join-Path $root "ml-service\model_store\latest.txt"
    if (Test-Path $p) { return (Get-Content $p).Trim() }
    "none registered, so the persistence baseline answers"
} ""

Check "Weather files" {
    $n = @(Get-ChildItem (Join-Path $root "data\external\weather") -Filter *.json -ErrorAction SilentlyContinue).Count
    if ($n -lt 9) { throw "$n files, expected 9" }
    "$n files"
} "python training\features\backfill_weather.py --only-missing"

Check "Agent service" {
    $r = Get-Json "http://127.0.0.1:8001/health"
    "model $($r.model), llmEnabled $($r.llmEnabled)"
} "Start it with scripts\start_all.ps1, or from agent-service: uvicorn app.main:app --port 8001"

Check "Backend" {
    $r = Get-Json "http://127.0.0.1:8080/actuator/health"
    if ($r.status -ne "UP") { throw "status $($r.status)" }
    "UP"
} "Start it with scripts\start_all.ps1, or from backend: .\mvnw.cmd spring-boot:run"

Check "Backend internal API with the token" {
    $r = Get-Json "http://127.0.0.1:8080/internal/v1/stations/search?q=nagpur" $headers
    if (-not ($r | Where-Object { $_.code -eq "NGP" })) { throw "no NGP in the answer" }
    "found NGP"
} "Check that INTERNAL_SERVICE_TOKEN is the same everywhere."

Check "Policy blocks unknown endpoints" {
    try {
        Invoke-WebRequest -Uri "http://127.0.0.1:8080/internal/v1/anything/else" -Headers $headers -TimeoutSec 6 -UseBasicParsing | Out-Null
    } catch {
        $code = $_.Exception.Response.StatusCode.value__
        if ($code -eq 403) { return "denied (403), as intended" }
        throw "status $code instead of 403"
    }
    throw "the request was not denied"
} "Check the policy service and POLICY_ENABLED."

Check "Ollama and the model" {
    $tags = Get-Json "http://127.0.0.1:11434/api/tags"
    $names = @($tags.models | ForEach-Object { $_.name })
    if ($names -notcontains $model) { throw "model $model is not installed (installed: $($names -join ', '))" }
    "$model installed"
} "ollama pull $model"

if ($Deep) {
    Check "Agent answers a vague message (slow)" {
        $b = '{"message":"I am going from Nagpur to Delhi tomorrow"}'
        $r = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8001/v1/chat" -Headers $headers -ContentType "application/json" -Body $b -TimeoutSec 400
        if ($r.status -ne "needs_info") { throw "status $($r.status), expected needs_info" }
        "asks: " + $r.question
    } "Look at the agent window for the error."
}

Write-Host ""
if ($script:failures.Count -eq 0) {
    Write-Host "Everything checked is working." -ForegroundColor Green
} else {
    Write-Host "$($script:failures.Count) check(s) failed. Fix them in this order:" -ForegroundColor Red
    foreach ($f in $script:failures) {
        if ($f.Hint) { Write-Host ("  {0}: {1}" -f $f.Name, $f.Hint) }
    }
}