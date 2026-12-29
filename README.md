# OmniAI

### A Modular, Local-First AI Agent Platform

OmniAI is an integrated AI workspace that brings conversational AI, creative tools, software development assistance, workflow automation, document processing, personal Gmail integration, memory, and voice interaction into one application.

The platform is built around a modular Django backend and a Next.js frontend. Its design emphasizes reusable services, user-specific data boundaries, controlled tool execution, isolated code execution, and local AI inference wherever practical.

> **Project status:** Core application capabilities are implemented and actively developed. Video generation, executable packaging, voice cloning, and production deployment remain future milestones.

---

## Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Technology Stack](#technology-stack)
- [AI Orchestration](#ai-orchestration)
- [Creative Studio](#creative-studio)
- [Coding Agent](#coding-agent)
- [Workflow Automation](#workflow-automation)
- [Gmail Integration](#gmail-integration)
- [Voice Assistant](#voice-assistant)
- [Memory](#memory)
- [Sandbox and Execution Security](#sandbox-and-execution-security)
- [Background Processing](#background-processing)
- [Authentication and Security](#authentication-and-security)
- [Project Structure](#project-structure)
- [Local Development](#local-development)
- [Development Status](#development-status)
- [Roadmap](#roadmap)

## Overview

OmniAI is designed as an integrated AI workspace rather than a collection of disconnected chatbots. A request can be interpreted, routed to an appropriate capability, executed through application services or tools, and returned as a result.

The platform's main areas include:

- General AI conversations.
- Research and content creation.
- Image generation and prompt-based image editing.
- Document creation and processing.
- AI-assisted software development.
- Multi-step workflow automation.
- Personal Gmail account integration.
- Persistent memory infrastructure.
- Global voice-based interaction.
- Isolated code execution and artifact handling.

## Architecture

OmniAI separates the user interface, API layer, orchestration, application services, and background execution.

```text
                         USER
                          |
                          v
                  NEXT.JS FRONTEND
                          |
                 Authentication / API
                          |
                          v
                   DJANGO BACKEND
                          |
                   AI ORCHESTRATION
                          |
           +--------------+--------------+
           |              |              |
           v              v              v
       AI ENGINE        TOOLKIT        MEMORY
           |              |              |
           +--------------+--------------+
                          |
                  APPLICATION SERVICES
                          |
        +-----------------+-----------------+
        |                 |                 |
        v                 v                 v
  CREATIVE STUDIO    CODING AGENT     GMAIL INTEGRATION
        |                 |                 |
        +-----------------+-----------------+
                          |
                  BACKGROUND PROCESSING
                          |
                     CELERY / REDIS
                          |
                 SANDBOX / EXTERNAL TOOLS
```

This modular structure allows individual capabilities to evolve without tightly coupling the entire application.

## Technology Stack

### Backend

| Technology | Role |
|---|---|
| Python 3.12 | Main backend language |
| Django 6.1 | Backend framework |
| Django REST Framework 3.18 | REST API |
| SQLite | Current local development database |
| Celery 5.7 | Background task processing |
| Redis / Memurai | Task broker and supporting services |
| Django Channels infrastructure | Real-time communication foundation |
| Docker | Isolated code execution |

### Frontend

| Technology | Role |
|---|---|
| Next.js 16 | Frontend framework |
| React 19 | UI |
| TypeScript | Type safety |
| Tailwind CSS 4 | Styling |
| TanStack Query | Server state management |
| next-themes | Theme management |
| Sonner | Notifications |

### AI and Speech Infrastructure

- Ollama for local model inference.
- Qwen-family models for language tasks.
- Cloudflare Workers AI provider integration.
- Nomic Embed Text for embeddings.
- whisper.cpp for speech recognition.
- Taraneh-WBase model for Persian speech recognition.

Provider availability and model configuration depend on the local environment and environment variables.

## AI Orchestration

The orchestration layer interprets user requests and selects the appropriate application capability.

A typical request lifecycle is:

1. Receive the user's request.
2. Identify its intent and required context.
3. Determine whether it requires conversation, navigation, or an operation.
4. Select the relevant agent, service, or tool.
5. Prepare execution parameters and user context.
6. Execute the operation through the appropriate service.
7. Collect and process the result.
8. Return a response to the frontend.

OmniAI distinguishes between explaining an operation and actually performing it. For example, a request to create a workflow should create a workflow through the application services rather than only describe how to create one.

Sensitive actions use explicit confirmation controls.

## Creative Studio

Creative Studio is an independent workspace for creative, research, image, and document-related tasks.

Implemented capabilities include:

- AI-assisted content generation.
- Research functionality.
- Image generation.
- Prompt-based editing of an uploaded image.
- File uploads.
- Document creation workflows.
- Word and PDF-related workflows.
- Creative tools within a unified workspace.

Image editing is intended to use the uploaded image as the source for the requested transformation, rather than treating the prompt as an unrelated generation request.

A user-specific media library is part of the product direction so generated media can be retained and accessed by its owner.

Video generation is currently marked **SOON** and is not represented as an active capability.

## Coding Agent

Coding Agent is a dedicated software-development workspace.

Its architecture separates project planning, code generation, and execution.

Core capabilities include:

- Project creation.
- Multi-file code generation.
- Code modification and debugging assistance.
- Project-level planning.
- Test and command execution in configured runtimes.
- Execution result collection.
- Artifact generation and retrieval.
- Isolated execution through the sandbox infrastructure.

Python and Node.js runtimes are configured in the execution environment. Code can be generated in other languages, but execution requires the corresponding compiler or runtime to be available.

Standalone EXE and installer packaging remains a future milestone.

## Workflow Automation

Workflow Automation supports multi-step workflows with dependency-aware execution.

Implemented functionality includes:

- Manual workflow execution.
- Multi-step workflows.
- Step dependencies.
- Dependency-aware scheduling within a workflow.
- Passing outputs between steps.
- Displaying execution results.
- Markdown output rendering.
- Scheduled execution through Celery Beat.
- Background execution through Celery workers.

A workflow is composed of steps. A step can consume outputs from earlier steps, and the execution system evaluates dependencies before running eligible steps.

The automation implementation and its principal execution scenarios have been tested successfully.

## Gmail Integration

OmniAI supports connecting each user's own Gmail account through Google OAuth.

Implemented functionality includes:

- Personal Gmail OAuth connection.
- User-specific account integration.
- Read-only email access.
- Email sending capability.
- Gmail-related background jobs.
- Integration with the application tool architecture.
- Confirmation controls for sensitive sending operations.

Gmail account connection is distinct from using Google as the login provider for OmniAI.

## Voice Assistant

The Voice Assistant provides global voice interaction across the OmniAI interface.

The user activates a global microphone control, speaks a command, and receives a spoken response. The assistant routes requests to application capabilities rather than acting only as a speech-to-text chat box.

### Processing pipeline

1. The user activates the microphone.
2. The browser captures audio.
3. Audio is submitted to the backend.
4. The speech recognition service transcribes the audio.
5. The voice orchestrator classifies the request.
6. The request is routed to the relevant application service or tool.
7. The operation is executed.
8. The result is returned and spoken to the user.

### Speech recognition

The current Persian speech-recognition pipeline uses:

- whisper.cpp.
- Taraneh-WBase.
- PyAV for audio conversion.
- 16 kHz mono PCM WAV input.

The current implementation is configured for CPU-aware execution.

### Voice operations

The orchestrator supports application navigation and operations across integrated capabilities, including Creative Studio, Coding Agent, Gmail, workflows, and document-related services, subject to the tools and permissions available to the user.

Sensitive operations require explicit confirmation. Confirmation records are validated by the backend and use expiration and one-time-consumption controls.

### Speech response

The frontend currently uses browser speech synthesis with Persian language configuration (`fa-IR`). Voice cloning is a future enhancement and is not claimed as an implemented feature.

## Memory

OmniAI includes a memory subsystem exposed through backend APIs and intended to provide persistent context for AI interactions.

Memory functionality is designed to support user-specific context and reduce the need to repeat relevant information across interactions.

## Sandbox and Execution Security

Coding Agent execution uses an isolated execution architecture to reduce the risks of running generated code.

Configured sandbox controls include:

- Docker-based execution.
- Dedicated job directories.
- Non-root execution.
- Read-only source mounts.
- Network isolation.
- Runtime restrictions.
- Execution timeouts.
- Memory and CPU limits.
- Process limits.
- Output-size limits.
- Artifact collection.

### Job lifecycle

```text
QUEUED
   |
   v
PREPARING
   |
   v
RUNNING
   |
   +------> WAITING
   |
   +------> COMPLETED
   |
   +------> FAILED
   |
   +------> TIMED_OUT
```

The sandbox also includes artifact handling and terminal-session infrastructure. Terminal access uses short-lived tickets and session expiration controls.

Actual security depends on the deployed Docker host, configuration, and operational controls. The local development configuration should not be exposed directly to the public internet.

## Background Processing

Celery and a Redis-compatible service provide background processing.

They are used for operations that should not block normal API requests, including scheduled workflows, Gmail-related jobs, and sandbox execution tasks.

Celery Beat handles periodic scheduling, while Celery workers process queued jobs.

## Authentication and Security

Security-related application mechanisms include:

- Authenticated API access.
- User-specific data ownership.
- Device-session authentication.
- OAuth-based Gmail authorization.
- Confirmation before sensitive operations.
- Confirmation expiration and one-time consumption.
- Isolated code execution.
- User-specific workspace and media boundaries.

Never commit API keys, OAuth secrets, access tokens, private user files, or local environment files.

## Project Structure

The following is a high-level view of the main application directories. Exact contents may evolve during development.

```text
OmniAI/
â”œâ”€â”€ backend/
â”‚   â”œâ”€â”€ accounts/
â”‚   â”œâ”€â”€ ai_engine/
â”‚   â”œâ”€â”€ config/
â”‚   â”œâ”€â”€ gmail_integration/
â”‚   â”œâ”€â”€ memory/
â”‚   â”œâ”€â”€ projects/
â”‚   â”œâ”€â”€ sandbox/
â”‚   â”œâ”€â”€ tasks/
â”‚   â”œâ”€â”€ toolkit/
â”‚   â”œâ”€â”€ user_workspaces/
â”‚   â”œâ”€â”€ workflows/
â”‚   â””â”€â”€ manage.py
â”‚
â”œâ”€â”€ frontend/
â”‚   â”œâ”€â”€ public/
â”‚   â”œâ”€â”€ src/
â”‚   â”‚   â”œâ”€â”€ app/
â”‚   â”‚   â”œâ”€â”€ components/
â”‚   â”‚   â””â”€â”€ lib/
â”‚   â””â”€â”€ package.json
â”‚
â”œâ”€â”€ README.md
â””â”€â”€ .gitignore
```

Local virtual environments, dependency folders, databases, uploaded media, generated artifacts, model weights, logs, and backups should remain outside version control.

## Local Development

### Prerequisites

- Python 3.12.
- Node.js and npm.
- A Redis-compatible service for background tasks.
- Docker for sandbox execution.
- Ollama if using configured local language models.

### Backend

From the project root:

```powershell
cd backend

..\venv\Scripts\Activate.ps1

pip install -r requirements.txt

python manage.py migrate

python manage.py runserver
```

If the virtual environment has not been created:

```powershell
python -m venv venv

.\venv\Scripts\Activate.ps1
```

### Frontend

Open another terminal:

```powershell
cd frontend

npm install

npm run dev
```

### Celery worker

Open another terminal:

```powershell
cd backend

..\venv\Scripts\Activate.ps1

celery -A config worker --loglevel=INFO --pool=solo
```

### Celery Beat

For scheduled tasks:

```powershell
cd backend

..\venv\Scripts\Activate.ps1

celery -A config beat --loglevel=INFO
```

### Environment configuration

Create the required environment files using the settings expected by the backend and frontend. Configure database, authentication, AI providers, Gmail OAuth, Redis, and other integrations for the target environment.

Do not commit `.env` files or real credentials.

> These are local-development commands. A production deployment requires separate production settings, persistent services, secure secrets, database planning, HTTPS, and deployment-specific worker and sandbox configuration.

## Development Status

| Component | Status |
|---|---|
| General AI | Implemented |
| Core Backend APIs | Implemented |
| Frontend Workspace | Implemented |
| AI Orchestration | Implemented |
| Memory Infrastructure | Implemented |
| Creative Studio Core | Implemented |
| Image Generation | Implemented |
| Prompt-based Image Editing | Implemented |
| Document Workflows | Implemented |
| Gmail Personal Account Integration | Implemented |
| Workflow Automation | Implemented and tested |
| Coding Agent Core | Implemented |
| Docker Sandbox | Implemented |
| Sandbox Terminal Infrastructure | Implemented |
| Global Voice Assistant | Completed |
| Persian Speech Recognition | Implemented |
| Persian Voice Response | Implemented |
| Video Generation | SOON |
| EXE / Installer Packaging | Remaining milestone |
| Voice Cloning | Future enhancement |
| Production Deployment | Not yet completed |

## Roadmap

- Select and integrate a suitable video-generation provider.
- Complete standalone executable and installer packaging for Coding Agent projects.
- Explore local voice cloning using a user-provided voice sample and explicit consent.
- Improve local model performance and resource efficiency.
- Prepare production deployment and infrastructure.
- Expand integrations while preserving modularity and user data isolation.

## Development Principles

1. Modular architecture.
2. Local-first AI where practical.
3. Reduced dependence on paid APIs.
4. User-specific data isolation.
5. Secure execution of generated code.
6. Actual tool execution rather than simulated actions.
7. Explicit confirmation for sensitive operations.
8. Independent application workspaces.
9. Reusable backend services.
10. Clear separation between implemented and planned features.

## Project Vision

OmniAI aims to become a unified AI workspace where users can create, research, automate, develop software, manage documents, and interact with digital tools through one intelligent interface.

Instead of switching between disconnected applications, users should be able to describe an outcome and let OmniAI coordinate the required services and tools.

---

**OmniAI**  
Developed by **Parsa Mirmohammadzade**  
Founder & AI Engineer

Instagram: [@parsamirmohmadzade](https://www.instagram.com/parsamirmohmadzade/)



## Windows Installation

See [INSTALLATION.md](INSTALLATION.md) for setup, configuration, start and stop instructions.
