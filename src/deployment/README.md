# Deployment

How to set up Supabase and run the stack is in the
[top-level README](../../README.md#deploying-it). This page covers the pieces
in this folder, every environment variable, production and troubleshooting.

| File | Purpose |
| --- | --- |
| [`docker-compose.yml`](docker-compose.yml) | Local stack: frontend (5173), backend (8000), Piston sandbox (2000) and its setup job |
| [`.env.example`](.env.example) | Template for `src/deployment/.env` (git-ignored). Both Docker Compose and the Vite dev server read it |
| [`piston/setup_runtime.py`](piston/setup_runtime.py), [`piston/requirements.txt`](piston/requirements.txt) | Installs the Python 3.12.0 runtime and modules (numpy, matplotlib) into Piston and smoke-checks them. Unchanged from the team's setup |

## Environment variables

| Variable | Used by | Value |
| --- | --- | --- |
| `DEBUGGER_PROVIDER` | Backend | `claude` (default) or `gemini`: which model writes the hints. Without a key for the chosen one, the rule-based fallback is used |
| `ANTHROPIC_API_KEY` | Backend | Claude API key, for `DEBUGGER_PROVIDER=claude` |
| `DEBUGGER_MODEL` | Backend | Claude model, default `claude-opus-5-5` (`claude-haiku-5-5` is much cheaper) |
| `DEBUGGER_EFFORT` | Backend | Claude effort: `low`, `medium` (default) or `high`. Lower is faster, but can make the hints worse |
| `DEBUGGER_THINKING` | Backend | `on` (default) or `off`. Off is the fastest, and the biggest risk to hint quality. Not possible on `claude-opus-5-5` (stays on). Compare with `python -m evals.compare_speed` first |
| `DEBUGGER_LOG_LEVEL` | Backend | `INFO` (default) logs every hint and why a fallback question was used; `WARNING` logs only fallbacks |
| `GEMINI_API_KEY` | Backend | Gemini API key, for `DEBUGGER_PROVIDER=gemini`. Free from [Google AI Studio](https://aistudio.google.com/apikey) |
| `GEMINI_MODEL` | Backend | Gemini model, default `gemini-3.5-flash` |
| `PISTON_URL` | Backend | Set by compose to `http://piston:2000`. Outside Docker, `http://localhost:2000` or the sandbox VM. Unset runs code in a local subprocess (development only) |
| `PISTON_PYTHON_VERSION` | Backend | Optional, default `3.12.0` |
| `ALLOWED_ORIGINS` | Backend | Frontend addresses allowed by CORS, comma-separated. Default `http://localhost:5173` |
| `DATABASE_URL` | Backend | Optional. Supabase Postgres connection string (Settings > Database). Saves runs, hints and sessions, and serves the instructor dashboard. Unset: nothing is saved |
| `SUPABASE_URL` | Backend | The Supabase project address, to check logins. Compose copies it from `VITE_SUPABASE_URL` |
| `SUPABASE_JWT_SECRET` | Backend | Only for a Supabase project still on the legacy HS256 JWT secret |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` | Frontend | The Supabase project used for student and instructor logins |
| `VITE_API_URL` | Frontend, production only | The deployed API's address |

## Production

The same shape as the team's deployment still fits: the frontend on Vercel
(`src/frontend/vercel.json`), the API as a Vercel Python function
(`src/backend/vercel.json`, routes everything to `app/main.py`), and Piston on a
VM, because it needs a privileged container. Set `PISTON_URL`,
`DEBUGGER_PROVIDER`, the matching API key, `ALLOWED_ORIGINS`, `DATABASE_URL`
(the pooler connection string, port 6543) and `SUPABASE_URL` on the API project,
and `VITE_API_URL` on the frontend project. `DEBUGGER_MODEL`,
`DEBUGGER_EFFORT` and `DEBUGGER_THINKING` are optional. The API no longer
needs the Groq variables. This production path has not been deployed or
tested yet.

The API's requirements now include scikit-learn, pandas and numpy for the
misconception classifier behind **Show me the answer**, and the trained model
(`debugger/explainability/artifacts/classifier.joblib`) ships with the code.
Check the deployed function stays within Vercel's size limit. Nothing else
needs setting up for it: it trains nothing at start-up, and LIME, SHAP and
DiCE (`requirements-explain.txt`) are never installed in the app.

## Database

The tables are the team's (`src/database/schema/`, already in the shared
Supabase project). Run each file in `src/database/migrations/` once, in order,
in the Supabase SQL Editor before deploying the backend that needs it.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| The backend never starts | `piston-setup` failed and the backend waits for it: `docker compose -f src/deployment/docker-compose.yml logs piston-setup` |
| `piston-setup` fails with `Time limit exceeded` | Run `docker compose -f src/deployment/docker-compose.yml restart piston`, then `up` again |
| Run says "The code runner is unavailable right now" | The API cannot reach Piston. Check `PISTON_URL` and `docker compose ps` |
| Every hint is phrased the same way for an error type | The key for `DEBUGGER_PROVIDER` is missing or invalid, or the Gemini free-tier daily limit is used up, so the fallback is used. A failed model call is logged as a warning by the API |
| The frontend fails with `Failed to resolve import` after pulling | Run `docker compose -f src/deployment/docker-compose.yml up -d --build --force-recreate -V frontend` |
| The browser console shows a CORS error | Add the frontend's address to `ALLOWED_ORIGINS` |
| Session history says "Saving is not set up on this server" | `DATABASE_URL` is not set on the backend |
| Session history or the dashboard says "Please log in again" | The token could not be checked: `SUPABASE_URL` is wrong or missing, or the project uses the legacy JWT secret and `SUPABASE_JWT_SECRET` is not set |
| Show me the answer has no misconception under "How did it work this out?" | The classifier did not load; the API logs "Explanation service unavailable". Usually a scikit-learn version other than 1.9 (reinstall `requirements.txt`, or retrain with `python -m debugger.explainability.trainer`). Logic errors never get one |
| Show me the answer gives only the plain-English error and Python's suggestion | No model key, or the model call failed (the API logs "answer used the fallback" with the reason), so the fallback was used |
| Hints feel slow | Look at the `stage1 timing` lines in the backend log (see the backend README, "Where the time goes"). Try `DEBUGGER_MODEL=claude-haiku-5-5` or a lower `DEBUGGER_EFFORT` after comparing with `python -m evals.compare_speed` |
| Saving fails with `column "expected_output" does not exist` | Run `src/database/migrations/001_expected_output.sql` in the Supabase SQL Editor |
