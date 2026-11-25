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


def test_execute_error_shows_pythons_message_as_is(client):
    r = client.post("/api/execute", json={"code": ISVOWEL, "stdin": "a\n", "language": "Python"})
    err = r.json()["error"]
    assert err["error_type"] == "AttributeError"
    assert err["line_number"] == 2
    assert err["code_snippet"] == "if word.isvowel():"
    assert err["message"].startswith("'str' object has no attribute 'isvowel'. Did you mean: 'is")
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


# === Logic errors ===

SUM = "total = 0\nfor i in range(1, 5):\n    total = total + i\nprint(total)\n"


def test_check_output_compares_without_running(client):
    r = client.post("/api/check-output", json={"code": SUM, "stdout": "10\n", "expected": "15"})
    body = r.json()
    assert r.status_code == 200 and not body["matches"]
    assert body["first_diff"] == 1 and body["expected_line"] == "15" and body["actual_line"] == "10"
    assert body["message"] == 'Line 1 of the output is "10", but you expected "15".'
    r = client.post("/api/check-output", json={"code": SUM, "stdout": "10\n", "expected": "10\n"})
    assert r.json()["matches"] and r.json()["title"] == "Your output matches what you expected"


def test_stage1_and_followup_for_a_logic_error(client):
    execution = {"stdout": "10\n", "stderr": "", "exit_code": 0, "timed_out": False}
    r = client.post("/api/hints/stage1", json={"code": SUM, "execution": execution, "expected": "15"})
    body = r.json()
    assert r.status_code == 200 and body["source"] == "fallback"
    assert body["error_type"] == "LogicError" and body["cause_line"] == 2
    assert body["category"] == "off_by_one" and body["category_label"] == "an off-by-one mistake"
    r = client.post("/api/hints/followup", json={
        "code": SUM, "execution": execution, "expected": "15",
        "turns": [{"question": body["question"], "reply": "idk"}],
    })
    assert r.status_code == 200 and r.json()["kind"] == "question"


def test_stage1_without_expected_output_still_needs_an_error(client):
    execution = {"stdout": "10\n", "stderr": "", "exit_code": 0, "timed_out": False}
    assert client.post("/api/hints/stage1", json={"code": SUM, "execution": execution}).status_code == 422
    r = client.post("/api/hints/stage1", json={"code": SUM, "execution": execution, "expected": "10"})
    assert r.status_code == 422  # the output matched, so there is nothing to hint about


def test_hint_routes_log_where_the_time_went(client, caplog):
    caplog.set_level("INFO", logger="debugger.api")
    run = _crash(client)
    execution = {k: run[k] for k in ("stdout", "stderr", "exit_code", "timed_out")}
    client.post("/api/hints/stage1", json={"code": ISVOWEL, "stdin": "a\n", "execution": execution})
    client.post("/api/hints/followup", json={
        "code": ISVOWEL, "stdin": "a\n", "execution": execution,
        "turns": [{"question": "Is isvowel a string method?", "reply": "not sure"}],
    })
    lines = [r.getMessage() for r in caplog.records if " timing: " in r.getMessage()]
    assert [line.split()[0] for line in lines] == ["stage1", "stage2"]
    # No model here, so no model calls; the rule-based question is all "checks".
    assert all("model 0.00 s over 0 call(s)" in line and "source fallback" in line for line in lines)


def test_every_api_request_logs_its_time(client, caplog):
    caplog.set_level("INFO", logger="debugger.api")
    client.post("/api/execute", json={"code": "print(1)\n"})
    client.get("/health")
    lines = [r.getMessage() for r in caplog.records if " in " in r.getMessage() and r.getMessage().endswith(" s")]
    assert len(lines) == 1 and lines[0].startswith("POST /api/execute 200 in ")
