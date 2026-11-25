"""Hints, logic errors and the expected output, saved to a real Postgres built from
src/database/ (including migrations/). Skipped unless TEST_DATABASE_URL is set.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tools import fake_piston


@pytest.fixture(scope="module")
def piston_url():
    server, url = fake_piston.start()
    yield url
    server.shutdown()


@pytest.fixture
def client(logins, monkeypatch, piston_url):
    monkeypatch.setenv("PISTON_URL", piston_url)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # rule-based hints, no model
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("DEBUGGER_PROVIDER", "claude")
    return TestClient(app)


CRASH = "total = 0\nprint(totl)\n"
SUM_TO = "total = 0\nfor i in range(1, 5):\n    total += i\nprint(total)\n"  # prints 10, meant 15


def run(client, code, sid, **extra):
    return client.post("/api/execute", json={"code": code, "session_id": sid, **extra}).json()


def as_hint_run(body):
    return {k: body[k] for k in ("stdout", "stderr", "exit_code", "timed_out")}


def test_hints_for_a_crash_are_saved(client, sql):
    sid = str(uuid.uuid4())
    body = run(client, CRASH, sid)
    saved = {"session_id": sid, "error_id": body["error_id"]}
    hint = client.post("/api/hints/stage1", json={"code": CRASH, "execution": as_hint_run(body), **saved}).json()
    turns = [{"question": hint["question"], "reply": "idk"}]
    follow = client.post("/api/hints/followup", json={"code": CRASH, "execution": as_hint_run(body),
                                                       "turns": turns, **saved}).json()

    events = sql("SELECT stage, hint_text FROM hint_events WHERE error_log_id = %s ORDER BY id", body["error_id"])
    assert [(e["stage"], e["hint_text"]) for e in events] == [(1, hint["question"]), (2, follow["text"])]
    [err] = sql("SELECT hint_stage_reached FROM error_logs WHERE id = %s", body["error_id"])
    assert err["hint_stage_reached"] == 2  # counted as "attempted" on the dashboard


def test_hints_are_only_saved_for_an_error_of_the_same_session(client, sql):
    body = run(client, CRASH, str(uuid.uuid4()))
    other = str(uuid.uuid4())
    r = client.post("/api/hints/stage1", json={"code": CRASH, "execution": as_hint_run(body),
                                               "session_id": other, "error_id": body["error_id"]})
    assert r.status_code == 200  # the student still gets the hint
    assert sql("SELECT 1 FROM hint_events WHERE error_log_id = %s", body["error_id"]) == []


def test_hints_without_ids_save_nothing_and_still_work(client, sql):
    body = run(client, CRASH, str(uuid.uuid4()))
    before = sql("SELECT count(*) AS n FROM hint_events")[0]["n"]
    r = client.post("/api/hints/stage1", json={"code": CRASH, "execution": as_hint_run(body)})
    assert r.status_code == 200 and sql("SELECT count(*) AS n FROM hint_events")[0]["n"] == before


def test_wrong_output_is_saved_as_a_logic_error_and_resolved_by_a_match(client, sql):
    sid = str(uuid.uuid4())
    body = run(client, SUM_TO, sid, expected="15")
    assert body["error"] is None and body["submission_id"]
    [sub] = sql("SELECT expected_behaviour FROM submissions WHERE id = %s", body["submission_id"])
    assert sub["expected_behaviour"] == "15"

    check = {"code": SUM_TO, "stdout": body["stdout"], "expected": "15", "session_id": sid,
             "submission_id": body["submission_id"]}
    first = client.post("/api/check-output", json=check).json()
    assert not first["matches"] and first["error_id"]
    # Checking the same run again doesn't count it twice.
    assert client.post("/api/check-output", json=check).json()["error_id"] == first["error_id"]
    [err] = sql("SELECT * FROM error_logs WHERE submission_id = %s", body["submission_id"])
    assert err["error_type"] == "LogicError" and err["resolved_at"] is None

    hint = client.post("/api/hints/stage1", json={"code": SUM_TO, "execution": as_hint_run(body), "expected": "15",
                                                  "session_id": sid, "error_id": first["error_id"]}).json()
    [err] = sql("SELECT * FROM error_logs WHERE id = %s", first["error_id"])
    assert err["concept"] == hint["category"] == "off_by_one"
    assert err["message"] == "Looks like an off-by-one mistake"

    # A run that finishes doesn't resolve a logic error by itself...
    fixed = SUM_TO.replace("range(1, 5)", "range(1, 6)")
    body2 = run(client, fixed, sid, expected="15")
    assert sql("SELECT resolved_at FROM error_logs WHERE id = %s", first["error_id"])[0]["resolved_at"] is None
    # ...output that matches does.
    ok = client.post("/api/check-output", json={**check, "code": fixed, "stdout": body2["stdout"],
                                                 "submission_id": body2["submission_id"]}).json()
    assert ok["matches"] and ok["error_id"] is None
    assert sql("SELECT resolved_at FROM error_logs WHERE id = %s", first["error_id"])[0]["resolved_at"] is not None


def test_a_logic_error_is_not_saved_for_another_sessions_run(client, sql):
    body = run(client, SUM_TO, str(uuid.uuid4()))
    r = client.post("/api/check-output", json={"code": SUM_TO, "stdout": body["stdout"], "expected": "15",
                                               "session_id": str(uuid.uuid4()),
                                               "submission_id": body["submission_id"]}).json()
    assert not r["matches"] and r["error_id"] is None
    assert sql("SELECT 1 FROM error_logs WHERE submission_id = %s", body["submission_id"]) == []


def test_the_expected_output_is_saved_with_the_session(client, logins):
    student = logins.account("student")
    sid = str(uuid.uuid4())
    client.post("/api/student/sessions", json={"id": sid}, headers=student)
    body = run(client, SUM_TO, sid)
    state = {"code": SUM_TO, "last_execution": {**body, "stdin": ""}, "expected_output": "15"}
    assert client.put(f"/api/student/sessions/{sid}/state", json=state, headers=student).status_code == 204
    detail = client.get(f"/api/student/sessions/{sid}", headers=student).json()
    assert detail["expected_output"] == "15" and detail["last_execution"]["submission_id"] == body["submission_id"]
    # A blank expected output is stored as none.
    client.put(f"/api/student/sessions/{sid}/state", json={**state, "expected_output": "  "}, headers=student)
    assert client.get(f"/api/student/sessions/{sid}", headers=student).json()["expected_output"] is None


def test_the_hint_conversation_is_saved_as_chat_messages(client, logins):
    student = logins.account("student")
    sid = str(uuid.uuid4())
    client.post("/api/student/sessions", json={"id": sid}, headers=student)
    msgs = [
        {"position": 0, "role": "assistant", "body": {"kind": "hint", "text": "q", "hint": {"question": "q"}}},
        {"position": 1, "role": "student", "body": {"kind": "reply", "text": "idk"}},
        {"position": 2, "role": "assistant", "body": {"kind": "followup", "text": "f", "followup": {"text": "f"}}},
        {"position": 3, "role": "event", "body": {"kind": "run", "text": "New run"}},
    ]
    client.post(f"/api/student/sessions/{sid}/messages", json={"messages": msgs}, headers=student)
    detail = client.get(f"/api/student/sessions/{sid}", headers=student).json()
    assert [m["body"]["kind"] for m in detail["messages"]] == ["hint", "reply", "followup", "run"]
