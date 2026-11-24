# Deployment

How to run the stack is in the [top-level README](../../README.md). This page
covers the pieces in this folder.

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
| `DEBUGGER_EFFORT` | Backend | Claude effort: `low`, `medium` (default) or `high` |
| `DEBUGGER_LOG_LEVEL` | Backend | `INFO` (default) logs every hint and why a fallback question was used; `WARNING` logs only fallbacks |
| `GEMINI_API_KEY` | Backend | Gemini API key, for `DEBUGGER_PROVIDER=gemini`. Free from [Google AI Studio](https://aistudio.google.com/apikey) |
| `GEMINI_MODEL` | Backend | Gemini model, default `gemini-3.5-flash` |
| `PISTON_URL` | Backend | Set by compose to `http://piston:2000`. Outside Docker, `http://localhost:2000` or the sandbox VM. Unset runs code in a local subprocess (development only) |
| `PISTON_PYTHON_VERSION` | Backend | Optional, default `3.12.0` |
| `ALLOWED_ORIGINS` | Backend | Frontend addresses allowed by CORS, comma-separated. Default `http://localhost:5173` |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` | Frontend | The Supabase project used for student and instructor logins |
| `VITE_API_URL` | Frontend, production only | The deployed API's address |

## Production

The same shape as the team's deployment still fits: the frontend on Vercel
(`src/frontend/vercel.json`), the API as a Vercel Python function
(`src/backend/vercel.json`, routes everything to `app/main.py`), and Piston on a
VM, because it needs a privileged container. Set `PISTON_URL`,
`DEBUGGER_PROVIDER`, the matching API key and `ALLOWED_ORIGINS` on the API project, and
`VITE_API_URL` on the frontend project. The API no longer needs the database
or Groq variables. This production path has not been deployed or tested yet.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| The backend never starts | `piston-setup` failed and the backend waits for it: `docker compose -f src/deployment/docker-compose.yml logs piston-setup` |
| `piston-setup` fails with `Time limit exceeded` | Run `docker compose -f src/deployment/docker-compose.yml restart piston`, then `up` again |
| Run says "The code runner is unavailable right now" | The API cannot reach Piston. Check `PISTON_URL` and `docker compose ps` |
| Every hint is phrased the same way for an error type | The key for `DEBUGGER_PROVIDER` is missing or invalid, or the Gemini free-tier daily limit is used up, so the fallback is used. A failed model call is logged as a warning by the API |
| The frontend fails with `Failed to resolve import` after pulling | Run `docker compose -f src/deployment/docker-compose.yml up -d --build --force-recreate -V frontend` |
| The browser console shows a CORS error | Add the frontend's address to `ALLOWED_ORIGINS` |
