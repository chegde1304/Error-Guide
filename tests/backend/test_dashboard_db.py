"""The instructor dashboard routes, against a real Postgres built from src/database/.
Skipped unless TEST_DATABASE_URL is set (see conftest.py).
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app import dashboard
from app.main import app
from tools import fake_piston


@pytest.fixture(scope="module")
def piston_url():
    server, url = fake_piston.start()
    yield url
    server.shutdown()


@pytest.fixture
def client(logins, monkeypatch, piston_url, sql):
    monkeypatch.setenv("PISTON_URL", piston_url)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("DEBUGGER_PROVIDER", "claude")
    sql("TRUNCATE submissions, error_logs, hint_events, submission_daily_counts, error_daily_counts CASCADE")
    return TestClient(app)


CRASH = "total = 0\nprint(totl)\n"
FIXED = "total = 0\nprint(total)\n"
SUM_TO = "total = 0\nfor i in range(1, 5):\n    total += i\nprint(total)\n"


def run(client, code, sid, course="CSSE1001"):
    return client.post("/api/execute", json={"code": code, "session_id": sid, "course": course}).json()


def test_the_dashboard_needs_an_instructor_login(client, logins):
    assert client.get("/api/analytics/cohort").status_code == 401
    assert client.get("/api/analytics/cohort", headers=logins.account("student")).status_code == 403
    assert client.get("/api/analytics/insights/NameError", headers=logins.account("student")).status_code == 403


def test_cohort_counts_crashes_logic_errors_and_outcomes(client, logins):
    teacher = logins.account("instructor")
    # Session 1: a NameError, then fixed (resolved).
    s1 = str(uuid.uuid4())
    run(client, CRASH, s1)
    run(client, FIXED, s1)
    # Session 2: a NameError with a hint and a reply (attempted).
    s2 = str(uuid.uuid4())
    crash = run(client, CRASH, s2)
    execution = {k: crash[k] for k in ("stdout", "stderr", "exit_code", "timed_out")}
    saved = {"session_id": s2, "error_id": crash["error_id"]}
    q = client.post("/api/hints/stage1", json={"code": CRASH, "execution": execution, **saved}).json()["question"]
    client.post("/api/hints/followup", json={"code": CRASH, "execution": execution, **saved,
                                             "turns": [{"question": q, "reply": "idk"}]})
    # Session 3: wrong output in another course (untried).
    s3 = str(uuid.uuid4())
    ok = run(client, SUM_TO, s3, course="ENGG1001")
    client.post("/api/check-output", json={"code": SUM_TO, "stdout": ok["stdout"], "expected": "15",
                                           "session_id": s3, "submission_id": ok["submission_id"]})

    body = client.get("/api/analytics/cohort", headers=teacher).json()
    assert body["analysed_sessions"] == 4 and body["detected_errors"] == 3
    assert [(c["name"], c["count"]) for c in body["concepts"]] == [("NameError", 2), ("LogicError", 1)]
    outcomes = {o["tone"]: o["count"] for o in body["details"]["NameError"]["outcomes"]}
    assert outcomes == {"resolved": 1, "attempted": 1, "untried": 0}
    assert body["details"]["NameError"]["grouped_errors"] == [{"label": "name '...' is not defined", "count": 2}]
    assert body["details"]["LogicError"]["grouped_errors"][0]["label"] == "The output differs from what was expected"

    only = client.get("/api/analytics/cohort", params={"course": "ENGG1001"}, headers=teacher).json()
    assert [c["name"] for c in only["concepts"]] == ["LogicError"] and only["analysed_sessions"] == 1


def test_counts_survive_a_student_deleting_their_session(client, logins):
    teacher, student = logins.account("instructor"), logins.account("student")
    sid = str(uuid.uuid4())
    client.post("/api/student/sessions", json={"id": sid, "course": "CSSE1001"}, headers=student)
    run(client, CRASH, sid)
    before = client.get("/api/analytics/cohort", headers=teacher).json()
    client.delete(f"/api/student/sessions/{sid}", headers=student)
    after = client.get("/api/analytics/cohort", headers=teacher).json()
    assert after["detected_errors"] == before["detected_errors"] == 1
    assert after["analysed_sessions"] == before["analysed_sessions"] == 1


def test_insight_needs_enough_errors(client, logins):
    teacher = logins.account("instructor")
    run(client, CRASH, str(uuid.uuid4()))
    body = client.get("/api/analytics/insights/NameError", headers=teacher).json()
    assert body["low_data"] and not body["generated"]


def test_insight_without_a_model_key_says_so(client, logins):
    teacher = logins.account("instructor")
    for _ in range(3):
        run(client, CRASH, str(uuid.uuid4()))
    body = client.get("/api/analytics/insights/NameError", headers=teacher).json()
    assert not body["generated"] and not body["low_data"] and "model key" in body["summary"]


class FakeModel:
    name = "fake"

    def __init__(self, reply="Students misspell names. Revise assignment. Practise reading tracebacks."):
        self.reply = reply
        self.seen = None

    def structured(self, system, user, schema):
        self.seen = user
        if isinstance(self.reply, Exception):
            raise self.reply
        return schema(summary=self.reply)


def test_insight_is_written_by_the_model_from_counts_only(client, logins):
    for _ in range(3):
        run(client, CRASH, str(uuid.uuid4()))
    model = FakeModel()
    body = dashboard.insight_for("NameError", "last_7_days", None, model_factory=lambda: model)
    assert body.generated and body.summary.startswith("Students misspell")
    assert '"total_errors": 3' in model.seen
    # Cleaned messages only: no student variable names, no code.
    assert "totl" not in model.seen and "print(" not in model.seen


def test_a_failing_model_gives_a_friendly_message(client):
    for _ in range(3):
        run(client, CRASH, str(uuid.uuid4()))
    body = dashboard.insight_for("NameError", "last_7_days", None,
                                 model_factory=lambda: FakeModel(RuntimeError("overloaded")))
    assert not body.generated and "unavailable" in body.summary
