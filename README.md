# Improved Transcript Summary

FastAPI + PostgreSQL + Redis/Celery transcription platform that fuses **Azure STT**, **Typhoon Whisper v3**, and **Thonburian Whisper** via **Azure OpenAI GPT-5-nano** structured-output fusion, with **Pyannote** and **Azure Speaker Diarization** reconciled by overlap ratio. Runs on Docker with NVIDIA GPU checks and ships dual portals (`/app` user, `/admin` admin) as HTMX + Jinja2.

See project docs under the repository `docs/` folder:
- [Backend](../docs/Backend.md)
- [Workflow](../docs/Workflow.md)
- [Models (+ exact GPT-5-nano fusion prompt)](../docs/Models.md)
- [REST API](../docs/RestAPI.md)
- [UX/UI](../docs/UXUI.md)
- [Schema](../docs/Schema.md)
- [Best Practices](../docs/BestPractices.md)
- [Fine-Tuning](../docs/FineTuning.md)

## Environment

Secrets are **not duplicated**. The app reads `../Azure_AI_Transcript_Summary/.env` plus a local `.env.improved` overlay.

**Dev (Windows, PowerShell as Administrator):**
```powershell
New-Item -ItemType SymbolicLink -Path .\.env -Target ..\Azure_AI_Transcript_Summary\.env
```
**Dev (macOS/Linux):**
```bash
ln -s ../Azure_AI_Transcript_Summary/.env .env
```
**Docker:** the `env_file:` directive in `docker-compose.yml` points at both files.

New keys required on top of the existing `.env` (append to `.env.improved`):
```
POSTGRES_URL=postgresql+asyncpg://its:its@postgres:5432/its
REDIS_URL=redis://redis:6379/0
JWT_SECRET=change-me-user
JWT_ADMIN_SECRET=change-me-admin
JWT_ALGO=HS256
ACCESS_TTL_MIN=60
WHISPER_TYPHOON_PATH=/models/typhoon-whisper-v3
WHISPER_THONBURIAN_PATH=/models/thonburian-whisper-medium
PYANNOTE_HF_TOKEN=hf_xxx
REQUIRE_GPU=true
ADMIN_BOOTSTRAP_EMAIL=admin@example.com
ADMIN_BOOTSTRAP_PASSWORD=change-me
FERNET_KEY=base64-32-bytes
```

## Quick start

```powershell
docker compose up postgres redis -d
docker compose run --rm api alembic upgrade head
docker compose up
```

Portals:
- User:  http://localhost:8080/app
- Admin: http://localhost:8080/admin
- Flower: http://localhost:8080/admin/flower (admin JWT required)

## Layout

```
app/
  main.py                     FastAPI application factory
  core/                       config, security, keyvault, logging, gpu_check
  db/                         SQLAlchemy async models + session
  schemas/                    Pydantic v2 request/response
  api/v1/                     user endpoints
  api/admin/                  admin endpoints
  services/
    audio_enhance.py          FFmpeg + noisereduce tiers
    vad.py                    Silero VAD wrapper
    diarization/              Azure + Pyannote + reconcile
    asr/                      Azure STT + Typhoon + Thonburian
    fusion/                   GPT-5-nano prompt + client
    training/                 HF Transformers trainer
    summary.py                Azure OpenAI summarization (ported)
    file_processors.py        (ported)
    image_extraction.py       (ported)
  workers/                    Celery app + task modules (cpu/gpu/api)
  portals/                    HTMX + Jinja2 static and templates
migrations/                   Alembic
Dockerfile.api
Dockerfile.worker-cpu
Dockerfile.worker-gpu         nvidia/cuda base
docker-compose.yml
```

The legacy Gradio app in `../Azure_AI_Transcript_Summary/` is **not deprecated** by this scaffold — it continues to run unchanged.
