# Error Guide: an intelligent debugger for first-year Python

Error Guide is a web app for students learning Python. A student writes code
in the browser and presses **Run**. When the program crashes, never finishes,
or prints something other than what they expected, Error Guide explains what
happened in plain English and then asks **one leading question** that points
at the cause without giving away the fix. The student answers in their own
words, and the questions narrow in until they find the bug themselves. If they
are truly stuck, **Show me the answer** gives the full diagnosis and fix.

Teaching staff get an **Instructor Dashboard** showing which errors their
cohort hits most, how often students got past them, and an AI suggestion for
what to teach next.

![The Student View: Python code on the left, the Hints panel on the right with a leading question about line 3](screenshot-hint-panel.png)

*The Student View after a crash. This screenshot predates the plain-English
error box and the "Show me the answer" button; the layout is the same.*

This version builds on team 42's (Jeff and the Lads) Error Guide for DECO3801.
It keeps their frontend, deployment, Supabase tables, instructor dashboard and
misconception classifier, and replaces their chat-based hint backend with a
new one written from scratch.

## Contents

- [What it does](#what-it-does)
- [Example: a student fixes their first bug](#example-a-student-fixes-their-first-bug)
- [How it works](#how-it-works)
- [Repository layout](#repository-layout)
- [Deploying it](#deploying-it)
- [Tests](#tests)
- [Known limitations](#known-limitations)

## What it does

**For students** (Student View and Session History)

- **Run Python in the browser.** A Monaco editor, a **Run** button and an
  **Input for your program** box for `input()` calls. Code runs in an isolated
  Piston sandbox; endless loops are stopped and reported as a timeout.
- **Plain-English errors.** The **What happened** box rewrites Python's
  message. For example, `TypeError: type NoneType doesn't define __round__
  method` becomes "round() was not given a number. On line 8, you call round()
  on None (which means "no value"). round() only works on numbers." Python's
  exact message stays in the Output panel.
- **Leading-question hints.** **Give me a hint** shows one question about the
  error, with a **Look at line N** button that highlights the line the question
  is about (often not the line Python stopped at). The student can reply, and
  each reply gets either a narrower question or, once they've found it, a short
  confirmation of what went wrong. After three follow-up questions it explains
  whatever the reply, so nobody goes round in circles. Hints never contain the
  corrected code.
- **Wrong output, not just crashes.** When a program runs but prints the wrong
  thing, the student types what they expected on the **Expected behaviour**
  tab and presses **Check my output**. Error Guide shows where the outputs
  first differ and offers the same hints, labelled with the kind of mistake
  ("Looks like an off-by-one mistake").
- **Show me the answer.** Next to **Give me a hint** (and under the hints as
  **Still stuck? Show me the answer**) the student can get the whole diagnosis
  and fix. **How did it work this out?** shows the model's reasoning, the
  misconception the team's classifier detected, and which parts of the code
  pointed there.
- **Saved sessions.** With an account, each session keeps its code, input,
  last run, expected output and hint conversation, and can be continued,
  renamed or deleted from Session History.
- A guided tour on first visit, light and dark themes, and layouts for
  desktop, tablet and phone.

**For instructors** (Instructor Dashboard)

- Filter by course and date range to see sessions, errors detected and the
  most common error types. Wrong output appears as `LogicError` (with the kind
  of mistake), endless loops as `Timeout`.
- Open an error type for its trend, how sessions ended (resolved, attempted,
  untried) and an AI-written teaching recommendation, built from counts and
  cleaned error messages only, never student code.

## Example: a student fixes their first bug

A student is asked to print whether a letter is a vowel, and writes:

```python
word = input("Enter a letter: ")

if word.isvowel():
    print("vowel")
else:
    print("not a vowel")
```

1. They type `a` in **Input for your program** and press **Run**. The Output
   panel shows `AttributeError: 'str' object has no attribute 'isvowel'`, and
   **What happened** says in plain English that the string has nothing called
   `isvowel`. Python's "Did you mean" suggestion is left out of that box,
   because it would be the answer.
2. They press **Give me a hint** and get one question, as in the screenshot
   above:
   > On line 3 you use isvowel on a string. Is isvowel actually something that
   > a string has?
3. They reply "something on line 3 is wrong". That only partly gets there, so
   the next question narrows in on the method name itself. A reply of "idk"
   would instead get a smaller, more concrete step to try.
4. They reply "isvowel isn't a real string method". That's it, so Error Guide
   confirms it, explains why it causes the error and names the line, still
   without writing the fix. The student rewrites line 3 (for example
   `if word in "aeiou":`) and runs again. The error is now marked resolved on
   the instructor dashboard.
5. Had they pressed **Show me the answer** instead, they would have seen the
   diagnosis, the fix as code, and under **How did it work this out?** the
   misconception it detected and what in the code pointed to it.

The wording of each question comes from the model, so it varies from run to
run; every one is checked by the guardrails described below.

The same flow works for wrong output. This program runs, but prints `10`:

```python
total = 0
for i in range(1, 5):
    total = total + i
print(total)
```

The student types `15` under **Expected behaviour** and presses **Check my
output**. What happened says `Line 1 of the output is "10", but you expected
"15"`, and **Give me a hint** asks a question about which numbers the loop goes
through, labelled "Looks like an off-by-one mistake".

## How it works

```text
 Browser (React)       API route (FastAPI)       Backend module                         Service
 Run                   /api/execute              runner.py, explain.py                  Piston sandbox
 Check my output       /api/check-output         logic.py (no AI)
 Give me a hint        /api/hints/stage1         analysis.py > hints.py > guardrails.py Claude or Gemini
 Reply to a hint       /api/hints/followup       followup.py > guardrails.py            Claude or Gemini
 Show me the answer    /api/answer               answer.py + explainability/ (SHAP)     Claude or Gemini
 Sessions, dashboard   /api/student, /api/analytics  student_sessions.py, dashboard.py  Supabase Postgres + Auth
```

1. **Run.** The code runs in Piston (Python 3.12) with a time limit. The API
   parses the traceback, and `explain.py` writes the plain-English error box
   with no AI involved.
2. **Analyse.** Before asking a model anything, `analysis.py` works out
   verified facts from the code and the error ("isvowel is not a method of
   str", "total is assigned on line 6, after it is used on line 3") and a list
   of giveaway words that would hand over the answer. For wrong output,
   `logic.py` does the same from the two outputs (the first differing line,
   numbers off by one, what each `range()` goes through) and makes a first
   guess at the kind of mistake.
3. **Ask the model once.** `hints.py` sends the code, the error and those
   facts to Claude (default) or Gemini in one structured call. The model
   privately states the root cause, the line to look at and the
   misconception, then writes the question. Only the question reaches the
   student.
4. **Check it.** `guardrails.py` rejects a question that isn't exactly one
   question, is too long, gives away the fix ("you should", "change X to", the
   giveaway words, code that isn't in the student's program), or isn't tied to
   their code. A rejected question is sent back once with the reasons. If it
   fails again, or no model is available, `fallback.py` gives a safe
   rule-based question for that error type, so the app works without any API
   key.
5. **Follow up.** For each reply, `followup.py` has the model assess it
   (`found_it`, `partly`, `wrong_idea`, `unsure`, `off_topic`) and respond
   with a narrower question or a short answer, in a warm tutor's voice. The
   same checks apply, plus "not a repeat of an earlier question".
6. **Show me the answer.** `answer.py` asks the model for the diagnosis and
   the fix. None of the hint guardrails run on it, since giving the answer is
   the point. The team's misconception classifier (logistic regression on
   code features, trained on 266 synthetic programs) labels the mistake, and
   linear SHAP explains which features pointed there.
7. **Save.** With a database configured, runs, errors, hints and the
   conversation go to the team's Supabase tables after the response is sent,
   so the student never waits on the database.

The [backend README](src/backend/README.md) has the details: the prompts,
every guardrail, the logic-error checks, the classifier, the database tables
and where the time in a request goes.

## Repository layout

```text
src/
  backend/      FastAPI API, the hint engine (Claude or Gemini), Show me the answer and
                the misconception classifier. Details in src/backend/README.md
  frontend/     React + Vite + Monaco + DaisyUI web app: welcome and login, Student View,
                Session History, Instructor Dashboard
  deployment/   docker-compose for the local stack and the Piston setup job.
                Details in src/deployment/README.md
  database/     the team's Supabase tables (schema/) and the changes since (migrations/)
tests/
  backend/      pytest: analysis, guardrails, hints, follow-ups, logic errors, answers,
                classifier, API routes, database
  frontend/     vitest: hint panel, expected output, saved hints, Show me the answer
```

## Deploying it

You need Docker for the local stack, a Supabase project for logins and saving,
and an API key for Claude or Gemini (optional, see below).

### 1. Set up Supabase

1. Use the team's Supabase project, or create one and run
   `src/database/schema/schema.sql` and then
   `src/database/schema/auth-roles.sql` in its SQL Editor.
2. Run each file in `src/database/migrations/` once, in order, in the SQL
   Editor (currently `001_expected_output.sql`).
3. Note the project URL and anon key (Settings > API) and the Postgres
   connection string (Settings > Database).

### 2. Run it locally with Docker

```bash
cp src/deployment/.env.example src/deployment/.env
# fill in ANTHROPIC_API_KEY (or GEMINI_API_KEY), VITE_SUPABASE_URL,
# VITE_SUPABASE_ANON_KEY and DATABASE_URL
docker compose -f src/deployment/docker-compose.yml up --build
```

| Service | Address |
| --- | --- |
| frontend | http://localhost:5173 |
| backend | http://localhost:8000 (`/health`, `/docs`) |
| piston | http://localhost:2000, prepared by the one-shot `piston-setup` job |

Open http://localhost:5173, register on the Student tab, pick a course and
run some code. Register on the Instructor tab to see the dashboard.

Without `DATABASE_URL` nothing is saved (Session History says saving is not
set up), but running code and hints still work. Without a model key, hints
come from the rule-based fallback.

### Choosing the model

| | Claude (default) | Gemini (free tier) |
| --- | --- | --- |
| Set in `src/deployment/.env` | `DEBUGGER_PROVIDER=claude`, `ANTHROPIC_API_KEY` | `DEBUGGER_PROVIDER=gemini`, `GEMINI_API_KEY` ([get one free](https://aistudio.google.com/apikey)) |
| Model | `DEBUGGER_MODEL`, default `claude-opus-5-5` (`claude-haiku-5-5` is much cheaper and faster) | `GEMINI_MODEL`, default `gemini-3.5-flash` |
| Cost | Paid per token | Free, within daily limits shown in AI Studio |

Both get the same prompts, the same checks and the same fallback. On Gemini's
free tier, Google may use the prompts (the students' code) to improve its
products, so check that suits your course before using it with real students.

For faster hints, `DEBUGGER_EFFORT` (`low`, `medium`, `high`) and
`DEBUGGER_THINKING` (`on`, `off`) trade some of the model's thinking for
speed. Both can make the hints worse, so compare them first with
`python -m evals.compare_speed` (see the
[backend README](src/backend/README.md#where-the-time-goes)).

### 3. Run it without Docker (development)

```bash
# Sandbox: Piston in Docker, or the fake Piston (runs code locally, development only)
cd src/backend && python -m tools.fake_piston 2000

# API
cd src/backend && pip install -r requirements.txt
PISTON_URL=http://localhost:2000 ANTHROPIC_API_KEY=... uvicorn app.main:app --reload --port 8000
# with Gemini: DEBUGGER_PROVIDER=gemini GEMINI_API_KEY=... instead of ANTHROPIC_API_KEY
# to save sessions: DATABASE_URL=postgresql://... SUPABASE_URL=https://<ref>.supabase.co

# Web app (forwards /api to localhost:8000)
cd src/frontend && npm ci && npm run dev
```

### 4. Production

The same shape as the team's deployment: the frontend on Vercel, the API as a
Vercel Python function, Piston on a VM (it needs a privileged container), and
Supabase for the database and logins. Which variables go where is in the
[deployment README](src/deployment/README.md#production). This production
path has not been deployed or tested with this backend yet.

## Tests

```bash
python -m pytest -q tests/backend        # 312 tests, from the project root (needs src/backend/requirements.txt)
TEST_DATABASE_URL=postgresql://... python -m pytest -q tests/backend   # adds 28 database tests (scratch Postgres 15+, wiped)
pip install -r src/backend/requirements-explain.txt   # adds the SHAP, LIME and DiCE cross-checks, skipped otherwise
cd src/frontend && npx vitest run        # 24 tests in tests/frontend (needs npm ci first)
cd src/backend && python -m evals.run_eval         # live: 18 common bugs through the chosen model, needs its key
cd src/backend && python -m evals.run_logic_eval   # live: 27 wrong-output programs, checks the kind of mistake and line
cd src/backend && python -m evals.compare_speed    # live: hint checks and timing for each speed setting
```

## Known limitations

- Only Python runs. The Java and JavaScript courses answer "Only Python code
  can be run for now."
- Wrong output is only caught when the student types what they expected;
  there are no instructor-supplied test cases yet.
- **Show me the answer** is available straight away, with no minimum number
  of hints first.
- The misconception classifier was trained on synthetic programs the team
  wrote, not real student code, and only on crashes and timeouts, so for
  wrong output the answer's explanation shows only the model's reasoning.
- The local subprocess runner (used when `PISTON_URL` is unset) is not a
  security sandbox; deployments use Piston.
