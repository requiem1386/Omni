$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$Venv = Join-Path $Backend ".venv"
$Python = Join-Path $Venv "Scripts\python.exe"
$EnvFile = Join-Path $Backend ".env"

function Step($Message) {
    Write-Host "`n===== $Message =====" -ForegroundColor Cyan
}

function Check-ExitCode($Message) {
    if ($LASTEXITCODE -ne 0) {
        throw "$Message failed. Exit code: $LASTEXITCODE"
    }
}

try {
    Step "Checking prerequisites"

    if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
        throw "Python Launcher is missing. Install Python 3.12 first."
    }

    py -3.12 --version
    Check-ExitCode "Python check"

    if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
        throw "Node.js is missing."
    }

    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        throw "npm is missing."
    }

    node --version
    npm --version

    if (-not (Test-Path (Join-Path $Backend "manage.py"))) {
        throw "backend/manage.py was not found."
    }

    if (-not (Test-Path (Join-Path $Backend "requirements.txt"))) {
        throw "backend/requirements.txt was not found."
    }

    if (-not (Test-Path (Join-Path $Frontend "package-lock.json"))) {
        throw "frontend/package-lock.json was not found."
    }

    Step "Preparing environment variables"

    if (-not (Test-Path $EnvFile)) {
        $DjangoKey = "django-" + [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")
        $AgentKey = [Convert]::ToBase64String(
            [Security.Cryptography.RandomNumberGenerator]::GetBytes(48)
        )
        $GmailKey = py -3.12 -c "import os,base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
        Check-ExitCode "Gmail key generation"

        @"
DJANGO_SECRET_KEY=$DjangoKey
AGENT_SERVICE_API_KEY=$AgentKey
GMAIL_TOKEN_ENCRYPTION_KEY=$GmailKey
"@ | Set-Content -Path $EnvFile -Encoding UTF8

        Write-Host "Created backend/.env with new secrets." -ForegroundColor Green
    }
    else {
        Write-Host "Existing backend/.env found. Preserving it." -ForegroundColor Green

        $EnvLines = @(Get-Content $EnvFile)
        $Missing = @()

        if (-not ($EnvLines | Where-Object { $_ -match '^\s*DJANGO_SECRET_KEY\s*=\s*.+$' })) {
            $Missing += "DJANGO_SECRET_KEY=django-$([guid]::NewGuid().ToString('N'))$([guid]::NewGuid().ToString('N'))"
        }

        if (-not ($EnvLines | Where-Object { $_ -match '^\s*AGENT_SERVICE_API_KEY\s*=\s*.+$' })) {
            $Missing += "AGENT_SERVICE_API_KEY=$([Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(48)))"
        }

        if (-not ($EnvLines | Where-Object { $_ -match '^\s*GMAIL_TOKEN_ENCRYPTION_KEY\s*=\s*.+$' })) {
            $GmailKey = py -3.12 -c "import os,base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
            Check-ExitCode "Gmail key generation"
            $Missing += "GMAIL_TOKEN_ENCRYPTION_KEY=$GmailKey"
        }

        if ($Missing.Count -gt 0) {
            Add-Content -Path $EnvFile -Value $Missing -Encoding UTF8
            Write-Host "Added missing application keys without replacing existing values." -ForegroundColor Green
        }
    }

    Step "Creating backend virtual environment"

    if (-not (Test-Path $Python)) {
        py -3.12 -m venv $Venv
        Check-ExitCode "Virtual environment creation"
    }

    Step "Installing backend dependencies"

    & $Python -m pip install --upgrade pip
    Check-ExitCode "pip upgrade"

    & $Python -m pip install -r (Join-Path $Backend "requirements.txt")
    Check-ExitCode "Backend dependency installation"

    Step "Installing frontend dependencies"

    Push-Location $Frontend
    try {
        npm ci
        Check-ExitCode "Frontend dependency installation"
    }
    finally {
        Pop-Location
    }

    Step "Applying database migrations"

    Push-Location $Backend
    try {
        & $Python manage.py check
        Check-ExitCode "Django system check"

        & $Python manage.py migrate --noinput
        Check-ExitCode "Database migration"
    }
    finally {
        Pop-Location
    }

    Step "Checking external services"

    $Redis = Test-NetConnection 127.0.0.1 -Port 6379 -WarningAction SilentlyContinue

    if ($Redis.TcpTestSucceeded) {
        Write-Host "Redis is reachable on port 6379." -ForegroundColor Green
    }
    else {
        Write-Warning "Redis is not reachable. Celery and Channels require Redis."
    }

    if (Get-Command wsl -ErrorAction SilentlyContinue) {
        $DockerCheck = wsl -d Debian13 -- docker info --format '{{.ServerVersion}}' 2>&1

        if ($LASTEXITCODE -eq 0) {
            Write-Host "Docker in Debian13: $DockerCheck" -ForegroundColor Green
        }
        else {
            Write-Warning "Docker in Debian13 is unavailable. Sandbox features may not work."
        }
    }
    else {
        Write-Warning "WSL is unavailable. Sandbox features may not work."
    }

    Step "Installation completed"

    Write-Host "Backend environment: backend\.venv" -ForegroundColor Green
    Write-Host "Configuration: backend\.env" -ForegroundColor Green
    Write-Host "Next step: configure and launch OmniAI services." -ForegroundColor Green
}
catch {
    Write-Host "`nINSTALLATION FAILED: $_" -ForegroundColor Red
    exit 1
}
