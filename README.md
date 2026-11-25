# Error Guide: progressive leading-question hints

A debugger for first-year Python students. A student runs their code; if it
crashes or never finishes, **Give me a hint** shows one leading question that
points at the cause without giving the fix. There is no chat.

> `word.isvowel()` → AttributeError
> **"On line 3 you use isvowel on a string. Is isvowel actually something that a string has?"**

```text
src/
  backend/      FastAPI API + the stage 1 hint engine (Claude or Gemini). New, written from scratch
  frontend/     React + Vite + Monaco + DaisyUI web app. The team's Error Guide frontend,
                with the chat replaced by the hint panel
  deployment/   docker-compose: frontend, backend, Piston sandbox. The team's deployment,
                with the backend service switched to the new API
  database/     the team's Supabase tables (schema/) and the changes since (migrations/)
tests/
  backend/      pytest: analysis, guardrails, hint flow, API routes
  frontend/     vitest: the hint panel in the Student View
```

More detail: [backend](src/backend/README.md), [deployment](src/deployment/README.md).

## Run it with Docker

```bash
cp src/deployment/.env.example src/deployment/.env   # fill in ANTHROPIC_API_KEY and the Supabase values
docker compose -f src/deployment/docker-compose.yml up --build
```

| Service | Address |
| --- | --- |
| frontend | http://localhost:5173 |
| backend | http://localhost:8000 (`/health`, `/docs`) |
| piston | http://localhost:2000, prepared by the one-shot `piston-setup` job |

Logins still go through the team's Supabase project (`VITE_SUPABASE_URL`,
`VITE_SUPABASE_ANON_KEY`). Set `DATABASE_URL` to the same project's Postgres
connection string to save sessions and fill the instructor dashboard; run the
files in `src/database/migrations/` in its SQL Editor first. Without a model
key the app works, but hints come from the rule-based fallback.

### Choosing the model

| | Claude (default) | Gemini (free tier) |
| --- | --- | --- |
| Set in `src/deployment/.env` | `DEBUGGER_PROVIDER=claude`, `ANTHROPIC_API_KEY` | `DEBUGGER_PROVIDER=gemini`, `GEMINI_API_KEY` ([get one free](https://aistudio.google.com/apikey)) |
| Model | `DEBUGGER_MODEL`, default `claude-opus-5-5` | `GEMINI_MODEL`, default `gemini-3.5-flash` |
| Cost | Paid per token | Free, within daily limits shown in AI Studio |

Both get the same prompt, the same checks and the same rule-based fallback.
On Gemini's free tier, Google may use the prompts (the students' code) to
improve its products, so check that suits your course before using it with
real students. `gemini-3.5-flash` is the newest Flash model Google's pricing
page lists as free; `gemini-3.8-flash` is newer, but its free-tier status
wasn't listed when this was written.

## Run it without Docker

```bash
# Sandbox: Piston in Docker, or the fake Piston (runs code locally, for development only)
cd src/backend && python -m tools.fake_piston 2000

# API
cd src/backend && pip install -r requirements.txt
PISTON_URL=http://localhost:2000 ANTHROPIC_API_KEY=... uvicorn app.main:app --reload --port 8000
# or with Gemini: DEBUGGER_PROVIDER=gemini GEMINI_API_KEY=... instead of ANTHROPIC_API_KEY

# Web app (forwards /api to localhost:8000)
cd src/frontend && npm ci && npm run dev
```

## What changed in the frontend

- The right-hand panel is now **Hints**: the error summary, a **Give me a
  hint** button (for crashes and timeouts), and a card with the stage 1
  question and a **Look at line N** button. Under it the student can answer
  the question in their own words and get a follow-up question or a short
  answer (stage 2, `src/hints/FollowUpHints.tsx`). The old chat box, "Show me
  the answer" and the explanation panel are gone.
- The error box (**What happened**) explains the error in plain English
  instead of showing Python's message, e.g. "round() was not given a number:
  On line 8, you call round() on None (which means "no value"). round() only
  works on numbers." Python's own message is still in the Output panel.
- The editor highlights the line the hint points at, which can differ from
  the line Python stopped at (e.g. `input()` two lines above `age + 1`).
- A collapsible **Input for your program** box feeds `input()` calls.
- The hint is about the code that was run, even if the student edits it
  afterwards; a new run clears the hint.
- The intro tour describes the hint instead of the chat, and its demo shows a
  sample hint.
- **Logic errors.** When a run finishes without an error, the Output panel
  gets an **Expected behaviour** tab (`src/hints/ExpectedOutput.tsx`). The
  student types what they expected the program to print and presses **Check
  my output**. A match says so; a difference shows in **What happened** (e.g.
  "Line 1 of the output is "10", but you expected "15"") with **Give me a
  hint**, which gives a leading question about where the output goes wrong,
  labelled with the kind of mistake ("Looks like an off-by-one mistake"), and
  the same follow-ups as for crashes. The expected output is kept, so each new
  run that finishes is checked against it again.

## Tests

```bash
python -m pytest -q tests/backend        # 221 tests, from the project root (needs src/backend/requirements.txt)
TEST_DATABASE_URL=postgresql://... python -m pytest -q tests/backend   # 247, with the 26 database tests (scratch Postgres 15+, wiped)
cd src/frontend && npx vitest run        # 20 tests in tests/frontend (needs npm ci first)
cd src/backend && python -m evals.run_eval   # live: 18 common bugs through the chosen model, needs its key
cd src/backend && python -m evals.run_logic_eval   # live: 27 logic-error programs, checks the kind of mistake and line
```

## Saved sessions and the instructor dashboard

With `DATABASE_URL` set, the backend saves to the team's Supabase tables again
(details in the [backend README](src/backend/README.md#database-saved-sessions-and-the-instructor-dashboard)):

- **Session history** lists, continues, renames and deletes each student's
  sessions. Continuing brings back the code, the program input, the last run,
  the expected output, and the hint conversation about that run.
- **Instructor dashboard**: cohort error counts, outcomes and the AI insight per
  error type, now behind an instructor login. Wrong output shows up as
  `LogicError` (with the kind of mistake), endless loops as `Timeout`.

## Not covered by the new backend yet

- **Java and JavaScript courses**: the API answers "Only Python code can be
  run for now."
