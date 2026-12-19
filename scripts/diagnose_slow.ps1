$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$findings = @()

function Timed($name, [scriptblock]$call) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $result = "ok"
    try { & $call | Out-Null } catch { $result = "FAILED: " + (($_.Exception.Message -replace "\s+", " ")) }
    $sw.Stop()
    $secs = [math]::Round($sw.Elapsed.TotalSeconds, 2)
    $color = if ($result -ne "ok") { "Red" } elseif ($secs -gt 3) { "Yellow" } else { "Green" }
    Write-Host ("  {0,-34} {1,7} s   {2}" -f $name, $secs, $result) -ForegroundColor $color
    return [pscustomobject]@{ Name = $name; Seconds = $secs; Ok = ($result -eq "ok") }
}

Write-Host "== 1. The machine" -ForegroundColor Cyan
$os = Get-CimInstance Win32_OperatingSystem
$totalGb = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
$freeGb = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
$cpu = [math]::Round((Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average)
$cores = [Environment]::ProcessorCount
Write-Host "  memory: $freeGb GB free of $totalGb GB     CPU load now: $cpu %     logical processors: $cores"
Write-Host "  biggest memory users:"
Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 8 | ForEach-Object {
    Write-Host ("    {0,-26} {1,6} GB" -f $_.ProcessName, [math]::Round($_.WorkingSet64 / 1GB, 2))
}
if ($freeGb -lt 1.5) { $findings += "Windows has under 1.5 GB of free memory, so everything swaps and crawls." }
if ($cpu -gt 85) { $findings += "The CPU is saturated ($cpu %). Something is computing hard. See the biggest processes above." }

Write-Host "`n== 2. Ollama (the language model)" -ForegroundColor Cyan
try {
    $ps = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/ps" -TimeoutSec 3
    if ($ps.models -and $ps.models.Count -gt 0) {
        foreach ($m in $ps.models) {
            Write-Host ("  loaded: {0}, {1} GB in memory" -f $m.name, [math]::Round($m.size / 1GB, 2))
        }
        $findings += "Ollama has a model loaded in memory. On a CPU it also uses every core while it answers."
    } else {
        Write-Host "  no model loaded"
    }
} catch { Write-Host "  Ollama is not running" }

Write-Host "`n== 3. Docker containers" -ForegroundColor Cyan
$stats = & docker stats --no-stream --format "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}" 2>$null
if ($LASTEXITCODE -ne 0 -or -not $stats) {
    Write-Host "  Docker did not answer (is Docker Desktop running?)" -ForegroundColor Red
    $findings += "Docker did not answer docker stats."
} else {
    foreach ($line in $stats) {
        $p = $line -split "\|"
        $cpuPct = 0.0
        [void][double]::TryParse(($p[1] -replace "%", ""), [ref]$cpuPct)
        Write-Host ("  {0,-48} cpu {1,7}   mem {2}" -f $p[0], $p[1], $p[2])
        if ($cpuPct -gt 150) { $findings += "Container $($p[0]) uses $($p[1]) of a CPU." }
    }
    $lambdas = @(& docker ps --format "{{.Names}}" | Where-Object { $_ -like "*lambda*" }).Count
    Write-Host "  Lambda containers running: $lambdas"
    if ($lambdas -gt 4) { $findings += "$lambdas Lambda containers are running. Delete the mock functions (step B below)." }
}

Write-Host "`n== 4. How long do the calls take?" -ForegroundColor Cyan
$dynamoHeaders = @{
    "X-Amz-Target" = "DynamoDB_20120810.ListTables"
    "Authorization" = "AWS4-HMAC-SHA256 Credential=test/20260101/ap-south-1/dynamodb/aws4_request, SignedHeaders=host, Signature=x"
}
$timings = @()
$timings += Timed "login page (no database)" { Invoke-RestMethod -Uri "http://127.0.0.1:8080/login" -TimeoutSec 30 }
$timings += Timed "OpenSearch cluster health" { Invoke-RestMethod -Uri "http://127.0.0.1:9201/_cluster/health" -TimeoutSec 30 }
$timings += Timed "OpenSearch search" {
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:9201/fog-delay-history/_search" -ContentType "application/json" `
        -Body '{"size":1,"query":{"term":{"trainNumber":"12723"}}}' -TimeoutSec 30 }
$timings += Timed "LocalStack health" { Invoke-RestMethod -Uri "http://127.0.0.1:4566/_localstack/health" -TimeoutSec 30 }
$timings += Timed "DynamoDB (what login uses)" {
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:4566/" -Headers $dynamoHeaders -ContentType "application/x-amz-json-1.0" -Body "{}" -TimeoutSec 30 }
$timings += Timed "policy service" { Invoke-RestMethod -Uri "http://127.0.0.1:8002/health" -TimeoutSec 30 }
foreach ($t in $timings) {
    if (-not $t.Ok) { $findings += "$($t.Name) failed or did not answer." }
    elseif ($t.Seconds -gt 3) { $findings += "$($t.Name) took $($t.Seconds) s. It should take well under 1 s." }
}

Write-Host "`n== Verdict" -ForegroundColor Cyan
if ($findings.Count -eq 0) {
    Write-Host "  Nothing is starved right now and every call is fast. The timeouts happened while something heavy was running."
    Write-Host "  Do not run model_check.py, the agent evaluation or the backtest while you use the website."
} else {
    $findings | ForEach-Object { Write-Host "  - $_" -ForegroundColor Yellow }
    $recMem = if ($totalGb -le 8) { 3 } elseif ($totalGb -le 16) { 6 } else { 8 }
    $recCpu = [math]::Max(2, $cores - 2)
    Write-Host "`n  Docker is probably getting too much or too little of this machine. Recommended limits: ${recMem}GB and $recCpu processors."
    Write-Host "  The fixes are step A to D of the message that came with this script."
}