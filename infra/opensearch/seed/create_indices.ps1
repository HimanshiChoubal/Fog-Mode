param(
    [string]$OpenSearchUrl = "http://localhost:9201",
    [switch]$Recreate
)

$mappingDir = Join-Path $PSScriptRoot "..\index-mappings"

$indices = [ordered]@{
    "fog-timetable"     = "timetable.json"
    "fog-delay-history" = "delay-history.json"
    "fog-stations"      = "stations.json"
}

foreach ($name in $indices.Keys) {
    $file = Join-Path $mappingDir $indices[$name]
    $uri  = "$OpenSearchUrl/$name"

    $exists = $true
    try {
        Invoke-WebRequest -Method Head -Uri $uri -UseBasicParsing | Out-Null
    } catch {
        $exists = $false
    }

    if ($exists -and $Recreate) {
        Invoke-RestMethod -Method Delete -Uri $uri | Out-Null
        Write-Host "[fog-mode] deleted index $name"
        $exists = $false
    }

    if ($exists) {
        Write-Host "[fog-mode] index $name already exists, skipping"
        continue
    }

    $body = Get-Content -Raw -Path $file
    Invoke-RestMethod -Method Put -Uri $uri -ContentType "application/json" -Body $body | Out-Null
    Write-Host "[fog-mode] created index $name"
}

Write-Host "[fog-mode] done."