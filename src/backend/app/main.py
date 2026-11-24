"""HTTP API for the Error Guide frontend.

Routes:
  GET  /health             liveness check
  POST /api/execute        run the student's code in the sandbox
  POST /api/hints/stage1   one leading question for the error in that run

Run locally:  uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import logging
import os

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from debugger.analysis import analyse
from debugger.explain import explain
from debugger.followup import followup_for_run
from debugger.hints import hint_for_run, strip_suggestion
from debugger.runner import RunResult, SandboxUnavailable, run_student_code

# Uvicorn only sets up its own loggers; without this the debugger's messages
# (including why a fallback question was used) never reach the container log.
logging.basicConfig(
    level=os.environ.get("DEBUGGER_LOG_LEVEL", "INFO").upper(),
    format="%(levelname)s:     %(name)s: %(message)s",
)
log = logging.getLogger("debugger.api")
MAX_CODE_CHARS = 20_000
MAX_STDIN_CHARS = 5_000

app = FastAPI(title="Error Guide API - progressive hints")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        o.strip()
        for o in os.environ.get("ALLOWED_ORIGINS", "http://localhost:5173").split(",")
        if o.strip()
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)


# ---- Schemas (mirrored in frontend/src/types.ts) ---------------------------------


class ExecutionError(BaseModel):
    error_type: str
    message: str  # Python's own message, without its "Did you mean" suggestion
    line_number: int | None
    code_snippet: str | None
    # The same error in plain English for beginners (debugger/explain.py).
    friendly_title: str
    friendly_message: str


class ExecutionResponse(BaseModel):
    stdout: str
    stderr: str
    exit_code: int | None
    status: str | None
    timed_out: bool
    error: ExecutionError | None
    error_id: int | None = None  # kept for the frontend's type; there is no database


class ExecuteRequest(BaseModel):
    code: str = Field(max_length=MAX_CODE_CHARS)
    stdin: str = Field(default="", max_length=MAX_STDIN_CHARS)
    course: str | None = None
    language: str | None = None
    session_id: str | None = None


class RunForHint(BaseModel):
    stdout: str = ""
    stderr: str = Field(default="", max_length=50_000)
    exit_code: int | None = None
    timed_out: bool = False


class Stage1Request(BaseModel):
    code: str = Field(max_length=MAX_CODE_CHARS)
    stdin: str = Field(default="", max_length=MAX_STDIN_CHARS)
    execution: RunForHint


class HintTurn(BaseModel):
    question: str = Field(max_length=1_000)
    reply: str = Field(min_length=1, max_length=1_000)


class FollowUpRequest(BaseModel):
    code: str = Field(max_length=MAX_CODE_CHARS)
    stdin: str = Field(default="", max_length=MAX_STDIN_CHARS)
    execution: RunForHint
    # Every question asked so far (the stage 1 question first) with the student's reply.
    turns: list[HintTurn] = Field(min_length=1, max_length=10)


class FollowUpResponse(BaseModel):
    kind: str  # "question": the student can reply again; "answer": the hints are done
    text: str
    assessment: str  # found_it | partly | wrong_idea | unsure | off_topic | unknown
    cause_line: int | None
    turn: int
    final: bool
    source: str  # "model" or "fallback"


class Stage1Response(BaseModel):
    question: str
    error_type: str | None
    error_line: int | None
    cause_line: int | None
    source: str  # "model" or "fallback"


# ---- Routes ----------------------------------------------------------------------


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/execute", response_model=ExecutionResponse)
async def execute(req: ExecuteRequest) -> ExecutionResponse:
    if req.language and req.language.lower() != "python":
        raise HTTPException(422, f"{req.language} is not supported yet. Only Python code can be run for now.")
    try:
        run = await run_in_threadpool(run_student_code, req.code, req.stdin)
    except SandboxUnavailable as exc:
        log.error("sandbox unavailable: %s", exc)
        raise HTTPException(503, "The code runner is unavailable right now. Try again in a moment.") from exc

    report = analyse(run)
    error = None
    if report.kind in ("runtime", "syntax"):
        friendly = explain(report)
        error = ExecutionError(
            error_type=report.error_type or "Error",
            # Python's "Did you mean: 'x'?" is the answer, so it is held back at stage 1.
            message=strip_suggestion(report.message) or "",
            line_number=report.line,
            code_snippet=report.line_text,
            friendly_title=friendly.title,
            friendly_message=friendly.message,
        )
    status = "TO" if run.timed_out else ("RE" if error else None)
    return ExecutionResponse(
        stdout=run.stdout,
        stderr=run.stderr,
        exit_code=run.returncode,
        status=status,
        timed_out=run.timed_out,
        error=error,
    )


@app.post("/api/hints/stage1", response_model=Stage1Response)
async def stage1_hint(req: Stage1Request) -> Stage1Response:
    # The frontend sends back the run it already has, so the code is not run twice
    # (a second run could also behave differently, e.g. with random numbers).
    run = RunResult(
        code=req.code,
        stdin=req.stdin,
        stdout=req.execution.stdout,
        stderr=req.execution.stderr,
        returncode=req.execution.exit_code,
        timed_out=req.execution.timed_out,
    )
    hint = await run_in_threadpool(hint_for_run, run)
    if hint.status != "hint" or not hint.question:
        raise HTTPException(422, "This run has no error to give a hint about.")
    # Internal analysis (root cause, misconception, giveaways) is for teachers and
    # later stages; it is logged, never sent to the student.
    log.info("stage1 %s", hint.to_dict())
    return Stage1Response(
        question=hint.question,
        error_type=hint.error_type,
        error_line=hint.error_line,
        cause_line=hint.cause_line,
        source=hint.source or "fallback",
    )


@app.post("/api/hints/followup", response_model=FollowUpResponse)
async def followup_hint(req: FollowUpRequest) -> FollowUpResponse:
    """Stage 2: respond to the student's reply with a new question or an answer."""
    run = RunResult(
        code=req.code,
        stdin=req.stdin,
        stdout=req.execution.stdout,
        stderr=req.execution.stderr,
        returncode=req.execution.exit_code,
        timed_out=req.execution.timed_out,
    )
    turns = [(t.question, t.reply.strip()) for t in req.turns]
    result = await run_in_threadpool(followup_for_run, run, turns)
    if result is None:
        raise HTTPException(422, "This run has no error to give a hint about.")
    log.info("stage2 %s", result.to_dict())
    return FollowUpResponse(
        kind=result.kind,
        text=result.text,
        assessment=result.assessment,
        cause_line=result.cause_line,
        turn=result.turn,
        final=result.final,
        source=result.source,
    )
