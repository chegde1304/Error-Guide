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
def client(monkeypatch, piston_url):
    monkeypatch.setenv("PISTON_URL", piston_url)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    return TestClient(app)


ISVOWEL = 'word = input()\nif word.isvowel():\n    print("v")\n'


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_execute_success(client):
    r = client.post("/api/execute", json={"code": 'print("hi")\n', "language": "Python"})
    body = r.json()
    assert r.status_code == 200
    assert body["stdout"] == "hi\n" and body["error"] is None and not body["timed_out"]


def test_execute_error_runs_through_piston_and_hides_suggestion(client):
    r = client.post("/api/execute", json={"code": ISVOWEL, "stdin": "a\n", "language": "Python"})
    err = r.json()["error"]
    assert err["error_type"] == "AttributeError"
    assert err["line_number"] == 2
    assert err["code_snippet"] == "if word.isvowel():"
    assert err["message"] == "'str' object has no attribute 'isvowel'"
    assert err["friendly_title"] == "This string has nothing called isvowel"
    assert "line 2" in err["friendly_message"] and "islower" not in err["friendly_message"]


def test_execute_timeout(client):
    r = client.post("/api/execute", json={"code": "while True:\n    pass\n"})
    body = r.json()
    assert body["timed_out"] and body["status"] == "TO" and body["error"] is None


def test_execute_rejects_other_languages(client):
    r = client.post("/api/execute", json={"code": "class A {}", "language": "Java"})
    assert r.status_code == 422 and "Only Python" in r.json()["detail"]


def test_sandbox_down_is_503(monkeypatch):
    monkeypatch.setenv("PISTON_URL", "http://127.0.0.1:9")
    r = TestClient(app).post("/api/execute", json={"code": "print(1)\n"})
    assert r.status_code == 503


def test_stage1_hint_from_existing_run(client):
    run = client.post("/api/execute", json={"code": ISVOWEL, "stdin": "a\n"}).json()
    r = client.post("/api/hints/stage1", json={"code": ISVOWEL, "execution": run})
    body = r.json()
    assert r.status_code == 200
    assert body["question"].endswith("?") and "isvowel" in body["question"]
    assert "islower" not in body["question"] and "isupper" not in body["question"]
    assert body["cause_line"] == 2 and body["source"] == "fallback"
    assert "root_cause" not in body


def test_stage1_for_timeout(client):
    code = "i = 0\nwhile i < 5:\n    print(i)\n"
    run = client.post("/api/execute", json={"code": code}).json()
    body = client.post("/api/hints/stage1", json={"code": code, "execution": run}).json()
    assert "line 2" in body["question"]


def test_stage1_without_error_is_rejected(client):
    run = client.post("/api/execute", json={"code": "print(1)\n"}).json()
    r = client.post("/api/hints/stage1", json={"code": "print(1)\n", "execution": run})
    assert r.status_code == 422


def _crash(client):
    return client.post("/api/execute", json={"code": ISVOWEL, "stdin": "a\n", "language": "Python"}).json()


def test_followup_without_a_model_uses_the_rule_based_question(client):
    run = _crash(client)
    r = client.post("/api/hints/followup", json={
        "code": ISVOWEL, "stdin": "a\n",
        "execution": {k: run[k] for k in ("stdout", "stderr", "exit_code", "timed_out")},
        "turns": [{"question": "Is isvowel a string method?", "reply": "not sure"}],
    })
    body = r.json()
    assert r.status_code == 200
    assert body["kind"] == "question" and body["source"] == "fallback" and body["turn"] == 1
    assert body["final"] is False and "root_cause" not in body


def test_followup_needs_a_reply(client):
    run = _crash(client)
    r = client.post("/api/hints/followup", json={
        "code": ISVOWEL, "execution": {k: run[k] for k in ("stdout", "stderr", "exit_code", "timed_out")},
        "turns": [],
    })
    assert r.status_code == 422
