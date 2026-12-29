# OmniAI - Windows Installation

## Requirements
- Windows 10 or 11 (64-bit)
- Git
- Python 3.12
- Node.js LTS and npm
- Redis or Memurai running on 127.0.0.1:6379

Docker with WSL2 and Debian is optional, but required for sandbox features.

## 1. Download
Open PowerShell:

```powershell
git clone https://github.com/requiem1386/Omni.git
cd Omni
```

## 2. Install
Run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\Setup.ps1
```

The setup script creates the backend virtual environment, installs Python and Node dependencies, creates missing application secrets, checks Django and applies migrations.

## 3. Configure
Review `backend/.env` and configure the AI provider settings required by your installation.

Keep all secret keys private. Never upload `.env` files to GitHub.

Redis/Memurai must be running before starting OmniAI.

## 4. Start
Run:

```powershell
.\Start.ps1
```

Open:
- Frontend: http://127.0.0.1:3000
- Backend: http://127.0.0.1:8000

## 5. Stop
Run:

```powershell
.\Stop.ps1
```

## Updates
To download repository updates:

```powershell
git pull
.\Setup.ps1
```

Back up your database and local configuration before updating.

## Important
- This installation is intended for local Windows use.
- Do not expose the application directly to the public internet.
- AI providers, model downloads, Google OAuth, Redis and Docker may require separate configuration.
- Docker/WSL sandbox functionality requires its own working Docker environment.
- Local database and media files are not included in the Git repository.
