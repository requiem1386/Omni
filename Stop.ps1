$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PidFile = Join-Path $Root ".omniai-runtime\processes.json"

if (-not (Test-Path $PidFile)) {
    Write-Host "No OmniAI process record found." -ForegroundColor Yellow
    return
}

$records = @(Get-Content $PidFile -Raw | ConvertFrom-Json)

foreach ($record in $records) {
    $proc = Get-Process -Id $record.Id -ErrorAction SilentlyContinue

    if (
        $proc -and
        $proc.ProcessName -eq "powershell" -and
        $proc.StartTime.ToUniversalTime().Ticks -eq [long]$record.StartTicks
    ) {
        Write-Host "Stopping $($record.Name) (PID $($record.Id))..."
        & taskkill.exe /PID $record.Id /T /F 2>$null | Out-Null
    }
    else {
        Write-Host "Already stopped or PID changed: $($record.Name)" -ForegroundColor Yellow
    }
}

Remove-Item $PidFile -Force
Write-Host "OmniAI service shutdown completed." -ForegroundColor Green
