$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$Python = Join-Path $Backend ".venv\Scripts\python.exe"
$Runtime = Join-Path $Root ".omniai-runtime"
$PidFile = Join-Path $Runtime "processes.json"

if (-not (Test-Path $Python)) {
    throw "Backend virtual environment not found. Run Setup.ps1 first."
}

if (-not (Test-Path (Join-Path $Frontend "node_modules"))) {
    throw "Frontend dependencies not found. Run Setup.ps1 first."
}

if (Test-Path $PidFile) {
    $old = @(Get-Content $PidFile -Raw | ConvertFrom-Json)
    $alive = @(
        foreach ($item in $old) {
            $p = Get-Process -Id $item.Id -ErrorAction SilentlyContinue
            if ($p -and $p.StartTime.ToUniversalTime().Ticks -eq [long]$item.StartTicks) {
                $item
            }
        }
    )

    if ($alive.Count -gt 0) {
        throw "OmniAI appears to be running. Run Stop.ps1 first."
    }

    Remove-Item $PidFile -Force
}

foreach ($port in @(3000, 8000)) {
    $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($listener) {
        throw "Port $port is already in use. Stop the existing service first."
    }
}

$client = New-Object System.Net.Sockets.TcpClient
try {
    $client.Connect("127.0.0.1", 6379)
}
catch {
    throw "Redis/Memurai is unavailable at 127.0.0.1:6379. Start Redis first."
}
finally {
    $client.Dispose()
}

$pythonPattern = [regex]::Escape($Python)
$existingCelery = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object {
        $_.CommandLine -match $pythonPattern -and
        $_.CommandLine -match 'celery' -and
        $_.CommandLine -match 'worker|beat'
    }

if ($existingCelery) {
    throw "An existing OmniAI Celery process was detected. Stop it before starting."
}

# Build frontend if no production build exists
$buildId = Join-Path $Frontend ".next\BUILD_ID"
if (-not (Test-Path $buildId)) {
    Write-Host "Building production frontend..." -ForegroundColor Cyan
    Push-Location $Frontend
    try {
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) {
            throw "Frontend production build failed."
        }
    }
    finally {
        Pop-Location
    }
}

New-Item -ItemType Directory -Path $Runtime -Force | Out-Null

$script:started = @()
$script:records = @()

function Start-ServiceWindow {
    param(
        [string]$Name,
        [string]$WorkingDirectory,
        [string]$Command
    )

    $escapedDirectory = $WorkingDirectory.Replace("'", "''")
    $fullCommand = "Set-Location -LiteralPath '$escapedDirectory'; $Command"
    $encoded = [Convert]::ToBase64String(
        [Text.Encoding]::Unicode.GetBytes($fullCommand)
    )

    $proc = Start-Process -FilePath "powershell.exe" `
        -ArgumentList @(
            "-NoProfile",
            "-ExecutionPolicy", "Bypass",
            "-EncodedCommand", $encoded
        ) `
        -WindowStyle Minimized `
        -PassThru

    $proc.Refresh()

    if ($proc.HasExited) {
        throw "Failed to launch $Name."
    }

    $script:records += [PSCustomObject]@{
        Name = $Name
        Id = $proc.Id
        StartTicks = $proc.StartTime.ToUniversalTime().Ticks
    }

    $script:started += $proc.Id
    Write-Host "Launched $Name (PID $($proc.Id))" -ForegroundColor Green
}

try {
    Start-ServiceWindow "Daphne" $Backend `
        "& '$Python' -m daphne -b 127.0.0.1 -p 8000 config.asgi:application"

    Start-ServiceWindow "Celery Worker" $Backend `
        "& '$Python' -m celery -A config worker --loglevel=INFO --pool=solo"

    Start-ServiceWindow "Celery Beat" $Backend `
        "& '$Python' -m celery -A config beat --loglevel=INFO"

    Start-ServiceWindow "Frontend" $Frontend `
        "npm.cmd run start -- --hostname 127.0.0.1 --port 3000"

    $script:records | ConvertTo-Json -Depth 4 |
        Set-Content $PidFile -Encoding UTF8

    $ready = $false

    for ($i = 0; $i -lt 45; $i++) {
        Start-Sleep -Seconds 1

    $deadServices = @(
        foreach ($record in $script:records) {
            $process = Get-Process -Id $record.Id -ErrorAction SilentlyContinue

            if (
                -not $process -or
                $process.StartTime.ToUniversalTime().Ticks -ne [long]$record.StartTicks
            ) {
                $record.Name
            }
        }
    )

    if ($deadServices.Count -gt 0) {
        throw "Service process exited unexpectedly: $($deadServices -join ', ')"
    }
        $backendUp = [bool](
            Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
        )
        $frontendUp = [bool](
            Get-NetTCPConnection -LocalPort 3000 -State Listen -ErrorAction SilentlyContinue
        )

        if ($backendUp -and $frontendUp) {
            $ready = $true
            break
        }
    }

    if (-not $ready) {
        throw "Services did not become ready. Inspect the minimized service windows."
    }

    Write-Host "`nOmniAI is running." -ForegroundColor Green
    Write-Host "Frontend: http://127.0.0.1:3000"
    Write-Host "Backend:  http://127.0.0.1:8000"
    Write-Host "Stop with: .\Stop.ps1"
}
catch {
    foreach ($id in $script:started) {
        & taskkill.exe /PID $id /T /F 2>$null | Out-Null
    }

    if (Test-Path $PidFile) {
        Remove-Item $PidFile -Force
    }

    throw
}
