"""Saved sessions and saved runs, against a real Postgres built from src/database/.

Skipped unless TEST_DATABASE_URL is set (see conftest.py).
"""

import time
import uuid

import jwt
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
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    return TestClient(app)


CRASH = "total = 0\nprint(totl)\n"
FIXED = "total = 0\nprint(total)\n"


def new_session(client, student, course="CSSE1001"):
    sid = str(uuid.uuid4())
    r = client.post("/api/student/sessions", json={"id": sid, "course": course, "language": "Python"},
                    headers=student)
    assert r.status_code == 201
    return sid


# === Saving runs ===


def test_run_is_saved_with_its_error(client, logins, sql):
    sid = str(uuid.uuid4())
    body = client.post("/api/execute", json={"code": CRASH, "course": "CSSE1001", "session_id": sid}).json()
    assert body["error"]["error_type"] == "NameError" and body["error_id"]
    [row] = sql("SELECT s.course, s.code, s.code_hash, e.* FROM error_logs e JOIN submissions s "
                "ON s.id = e.submission_id WHERE s.session_id = %s", sid)
    assert row["id"] == body["error_id"] and row["course"] == "CSSE1001" and row["code"] == CRASH
    assert row["code_hash"].startswith("sha256:")
    assert row["message"] == "name 'totl' is not defined"  # no "Did you mean" (the answer)
    assert row["line_number"] == 2 and row["code_snippet"] == "print(totl)"
    assert row["hint_stage_reached"] == 1 and row["resolved_at"] is None


def test_a_clean_run_resolves_earlier_errors(client, sql):
    sid = str(uuid.uuid4())
    client.post("/api/execute", json={"code": CRASH, "session_id": sid})
    body = client.post("/api/execute", json={"code": FIXED, "session_id": sid}).json()
    assert body["error"] is None and body["error_id"] is None
    rows = sql("SELECT e.resolved_at FROM error_logs e JOIN submissions s ON s.id = e.submission_id "
               "WHERE s.session_id = %s", sid)
    assert len(rows) == 1 and rows[0]["resolved_at"] is not None
    assert sql("SELECT count(*) AS n FROM submissions WHERE session_id = %s", sid)[0]["n"] == 2


def test_timeouts_are_saved(client, sql):
    sid = str(uuid.uuid4())
    body = client.post("/api/execute", json={"code": "while True:\n    pass\n", "session_id": sid}).json()
    assert body["timed_out"] and body["error_id"]
    [row] = sql("SELECT error_type FROM error_logs WHERE id = %s", body["error_id"])
    assert row["error_type"] == "Timeout"


def test_a_run_without_a_session_id_still_saves(client, sql):
    body = client.post("/api/execute", json={"code": CRASH, "session_id": "not-a-uuid"}).json()
    assert body["error_id"] and sql("SELECT 1 FROM error_logs WHERE id = %s", body["error_id"])


def test_a_database_failure_never_stops_the_run(client, monkeypatch):
    from app import db

    def broken(**kwargs):
        raise RuntimeError("database down")

    monkeypatch.setattr(db, "save_execution", broken)
    body = client.post("/api/execute", json={"code": CRASH}).json()
    assert body["error"]["error_type"] == "NameError" and body["error_id"] is None


def test_without_a_database_nothing_is_saved(monkeypatch, piston_url):
    monkeypatch.setenv("PISTON_URL", piston_url)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    c = TestClient(app)
    assert c.post("/api/execute", json={"code": CRASH}).json()["error_id"] is None
    r = c.get("/api/student/sessions", headers={"Authorization": "Bearer x"})
    assert r.status_code == 503 and "DATABASE_URL" in r.json()["detail"]


# === Logins ===


def test_session_routes_need_a_student_login(client, logins):
    assert client.get("/api/student/sessions").status_code == 401
    assert client.get("/api/student/sessions", headers={"Authorization": "Bearer junk"}).status_code == 401
    instructor = logins.account("instructor")
    assert client.get("/api/student/sessions", headers=instructor).status_code == 403
    student = logins.account("student")
    assert client.get("/api/student/me", headers=student).status_code == 200


def test_a_token_signed_by_someone_else_is_rejected(client, logins):
    from cryptography.hazmat.primitives.asymmetric import ec

    student = logins.account("student")
    claims = jwt.decode(student["Authorization"][7:], options={"verify_signature": False})
    forged = jwt.encode(claims, ec.generate_private_key(ec.SECP256R1()), algorithm="ES256")
    assert client.get("/api/student/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_an_expired_token_is_rejected(client, logins, sql):
    logins.account("student", email="late@example.edu")
    [user] = sql("SELECT id FROM auth.users WHERE email = 'late@example.edu'")
    token = logins.token(str(user["id"]), "late@example.edu", exp=int(time.time()) - 10)
    assert client.get("/api/student/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_legacy_hs256_tokens_work_with_the_jwt_secret(client, logins, sql, monkeypatch):
    logins.account("student", email="legacy@example.edu")
    [user] = sql("SELECT id FROM auth.users WHERE email = 'legacy@example.edu'")
    claims = {"sub": str(user["id"]), "email": "legacy@example.edu", "aud": "authenticated",
              "exp": int(time.time()) + 60}
    token = jwt.encode(claims, "s" * 32, algorithm="HS256")
    h = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/student/me", headers=h).status_code == 401  # no secret configured
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "s" * 32)
    assert client.get("/api/student/me", headers=h).json() == {"email": "legacy@example.edu"}


# === Sessions ===


def test_session_lifecycle(client, logins):
    student = logins.account("student")
    sid = new_session(client, student)
    # Registering again (a retried request) is fine.
    assert client.post("/api/student/sessions", json={"id": sid}, headers=student).status_code == 201

    client.post("/api/execute", json={"code": CRASH, "course": "CSSE1001", "session_id": sid})
    [summary] = client.get("/api/student/sessions", headers=student).json()
    assert summary["id"] == sid and summary["course"] == "CSSE1001"
    assert summary["latest_error_type"] == "NameError" and summary["has_unresolved_error"]
    assert summary["last_run_passed"] is None  # no state saved yet

    run = {"stdout": "", "stderr": "", "exit_code": 1, "status": "RE", "timed_out": False,
           "error": {"error_type": "NameError", "message": "m", "line_number": 2, "code_snippet": None,
                     "friendly_title": "t", "friendly_message": "f"}, "error_id": 1}
    assert client.put(f"/api/student/sessions/{sid}/state", json={"code": CRASH, "last_execution": run},
                      headers=student).status_code == 204
    msgs = [{"position": 0, "role": "assistant", "body": {"text": "q1"}},
            {"position": 1, "role": "student", "body": {"text": "r1"}}]
    assert client.post(f"/api/student/sessions/{sid}/messages", json={"messages": msgs},
                       headers=student).status_code == 204
    # A retried save doesn't add anything twice.
    client.post(f"/api/student/sessions/{sid}/messages", json={"messages": msgs}, headers=student)

    detail = client.get(f"/api/student/sessions/{sid}", headers=student).json()
    assert detail["code"] == CRASH and detail["last_execution"]["error"]["error_type"] == "NameError"
    assert [m["body"]["text"] for m in detail["messages"]] == ["q1", "r1"]

    assert client.patch(f"/api/student/sessions/{sid}", json={"title": "  My loop  "},
                        headers=student).status_code == 204
    [summary] = client.get("/api/student/sessions", headers=student).json()
    assert summary["title"] == "My loop" and summary["last_run_passed"] is False


def test_another_students_session_looks_missing(client, logins):
    owner, other = logins.account("student"), logins.account("student")
    sid = new_session(client, owner)
    assert client.get(f"/api/student/sessions/{sid}", headers=other).status_code == 404
    assert client.patch(f"/api/student/sessions/{sid}", json={"title": "x"}, headers=other).status_code == 404
    assert client.put(f"/api/student/sessions/{sid}/state", json={"code": ""}, headers=other).status_code == 404
    assert client.delete(f"/api/student/sessions/{sid}", headers=other).status_code == 404
    assert client.post("/api/student/sessions", json={"id": sid}, headers=other).status_code == 409
    assert client.get("/api/student/sessions", headers=other).json() == []


def test_deleting_a_session_keeps_only_the_daily_counts(client, logins, sql):
    student = logins.account("student")
    sid = new_session(client, student, course="ENGG1001")
    client.post("/api/execute", json={"code": CRASH, "course": "ENGG1001", "session_id": sid})
    client.post(f"/api/student/sessions/{sid}/messages",
                json={"messages": [{"position": 0, "role": "assistant", "body": {"text": "q"}}]}, headers=student)

    assert client.delete(f"/api/student/sessions/{sid}", headers=student).status_code == 204
    assert sql("SELECT 1 FROM submissions WHERE session_id = %s", sid) == []
    assert sql("SELECT 1 FROM chat_messages WHERE session_id = %s", sid) == []
    assert sql("SELECT 1 FROM student_sessions WHERE id = %s", sid) == []
    [counted] = sql("SELECT * FROM error_daily_counts WHERE course = 'ENGG1001'")
    assert counted["error_type"] == "NameError" and counted["message"] == "name '...' is not defined"
    assert client.get(f"/api/student/sessions/{sid}", headers=student).status_code == 404


# === Trips to the database ===


@pytest.fixture
def statements():
    """Counts the SQL statements sent to the database."""
    from sqlalchemy import event

    from app import db

    count = {"n": 0}

    def note(*args, **kwargs):
        count["n"] += 1

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", note)
    yield count
    event.remove(engine, "before_cursor_execute", note)


def test_a_run_is_saved_in_one_statement(client, statements, sql):
    sid = str(uuid.uuid4())
    client.post("/api/execute", json={"code": CRASH, "session_id": sid})
    statements["n"] = 0
    body = client.post("/api/execute", json={"code": FIXED, "session_id": sid}).json()
    assert statements["n"] == 1 and body["submission_id"]
    assert sql("SELECT count(*) AS n FROM error_logs e JOIN submissions s ON s.id = e.submission_id "
               "WHERE s.session_id = %s AND e.resolved_at IS NULL", sid)[0]["n"] == 0


def test_the_login_role_is_looked_up_once(client, logins, statements):
    student = logins.account("student")
    client.get("/api/student/me", headers=student)
    statements["n"] = 0
    assert client.get("/api/student/me", headers=student).status_code == 200
    assert statements["n"] == 0  # the role came from the cache
    client.get("/api/student/sessions", headers=student)
    assert statements["n"] == 1  # just the list itself
