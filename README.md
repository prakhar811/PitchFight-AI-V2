# PitchFight AI V2

Your first tough pitch should not be in front of a real judge.

PitchFight AI is an AI founder pressure arena: student builders practice startup pitches, survive judge-style questions, enter a deal round, and leave with a scorecard that shows what to fix.

## Status

Phases 0 to 13 are complete: database, authentication, simulation engine, prompts, model serving and the AI orchestrator. Phase 14 (scoring and deals) is built and tested, and was checked on a real model. Its open issues are in [known limitations](docs/KNOWN_LIMITATIONS.md). Phase 15 (the simulation API) is built and tested with the fake model. Phase 16 (evaluation and reliability) is built and was checked on a real model: deal scores now separate good from bad negotiating, but pitch scores vary more between repeats and the judge mishandles fair offers. Phase 16.2 adds a new scoring and negotiation pipeline for these problems. In a live comparison it did better with Qwen4 but missed two targets, so it is off by default (`GROUNDED_AI`). Phase 16.3 improved it, but it missed two of 12 targets in the [final comparison](docs/research/FINAL_EVALUATION_RESULTS.md): too many false statements, and one deal score that varied too much.

The repository also holds a working **implementation baseline** of the React frontend. It is tested, but that phase is not officially finished. Known gaps and the phase that owns each one are in [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md).

## Layout

| Folder | Contents |
|---|---|
| `backend/` | FastAPI application |
| `frontend/` | React application. `frontend/legacy-v1/` is the old V1 UI, for reference |
| `inference/` | Self-hosted model serving (Modal and vLLM) |
| `infra/` | Notes on the local databases |
| `docs/` | Architecture, design and evaluation notes |
| `legacy/` | V1 implementation, for reference. **V2 code must not import from it** |

Requests flow through `Route → Service → Repository / AI Orchestrator → Database / Model`.

## Run it locally

You need Python 3.11, Node.js 24.15 or newer, and Docker Desktop. Commands are for PowerShell, from the repository root.

```powershell
# Once
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements-dev.txt
Copy-Item .env.example .env        # then set JWT_SECRET_KEY
docker compose up -d
cd backend
alembic upgrade head
python -m app.database.seed_judge_personas
cd ../frontend
npm ci
```

```powershell
# Each time, in two terminals
cd backend;  uvicorn app.main:app --reload
cd frontend; npm run dev
```

After pulling a new version, run `alembic upgrade head` in `backend/` again.

Open http://localhost:5173. `.env` needs `CORS_ALLOWED_ORIGINS=http://localhost:5173`, which `.env.example` already has.

`MODEL_DEFAULT_ALIAS` chooses the model: `fake` (canned answers, the default), `nvidia` (hosted API) or `nemotron` (our own **paid** GPU). See the [model abstraction guide](docs/architecture/MODEL_ABSTRACTION_GUIDE.md).

## Test it

```powershell
cd backend;   python -m pytest; python -m mypy app     # needs the databases
cd inference; python -m pytest
cd frontend;  npm run lint; npm run typecheck; npm run test; npm run build
```

The browser tests are described in the [frontend README](frontend/README.md). No test calls a real model.

## Documentation

- [API reference](docs/architecture/API_REFERENCE.md)
- [AI orchestrator](docs/architecture/AI_ORCHESTRATOR_GUIDE.md), [scoring and deals](docs/architecture/SCORING_GUIDE.md), [prompts](docs/architecture/PROMPT_SYSTEM_GUIDE.md), [model abstraction](docs/architecture/MODEL_ABSTRACTION_GUIDE.md), [reliability](docs/architecture/PHASE_16_RELIABILITY.md)
- New pipeline: [evaluation](docs/architecture/AI_EVALUATION_ARCHITECTURE.md), [negotiation](docs/architecture/NEGOTIATION_ENGINE_GUIDE.md), [research and experiment](docs/research/AI_EVALUATION_RESEARCH.md)
- [Model evaluation](docs/MODEL_EVALUATION.md) and [benchmarks](docs/MODEL_BENCHMARKS.md)
- [Model serving](inference/README.md) and [local databases](infra/README.md)
- [Frontend](docs/Design/PHASE_17_COMPLETE.md)
