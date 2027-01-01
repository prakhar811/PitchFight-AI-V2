# PitchFight frontend

React 19, TypeScript, Vite and Tailwind CSS. `legacy-v1/` is the old V1 UI, kept for reference and not part of the build.

## Run

```powershell
npm ci
npm run dev        # http://localhost:5173
```

The backend must be running (see the [main README](../README.md)) with `CORS_ALLOWED_ORIGINS=http://localhost:5173` in the repository's `.env`. To use another backend address, copy `.env.example` to `.env.local` and change `VITE_API_BASE_URL`.

## Check

```powershell
npm run lint
npm run typecheck
npm run test
npm run build
```

## Browser tests

These play a whole battle in a real browser, with scripted AI answers. They need the Docker databases, and use their own `pitchfight_e2e` data, so your development data is not touched.

```powershell
# Terminal 1. Stop your normal backend first: both use port 8000.
cd backend
python -m scripts.run_e2e_backend

# Terminal 2
cd frontend
npm run dev

# Terminal 3
cd frontend
npx playwright install chromium    # once
npm run test:e2e
```

Scores arrive from the API as text, such as `"82.50"`. Convert them with `Number()` before comparing or rounding.

The structure, routes and deferred features are in [PHASE_17_COMPLETE.md](../docs/Design/PHASE_17_COMPLETE.md).
