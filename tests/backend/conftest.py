"""Lets the backend tests import the backend packages (debugger, app, evals,
tools) from src/backend, wherever pytest is started from.

Also the fixtures for the database tests. Those need a scratch Postgres 15+
database in TEST_DATABASE_URL, e.g.

    TEST_DATABASE_URL=postgresql://postgres@localhost:5432/debugger_test

It is wiped and rebuilt from src/database/ for each test module, so never
point it at Supabase. Without it the database tests are skipped.
"""

import os
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "src" / "backend"
DATABASE = ROOT / "src" / "database"
sys.path.insert(0, str(BACKEND))

# Supabase's auth schema, as far as the team's SQL uses it.
_AUTH_STUB = """
CREATE SCHEMA IF NOT EXISTS auth;
CREATE TABLE IF NOT EXISTS auth.users (
    id uuid PRIMARY KEY, email text, raw_user_meta_data jsonb
);
CREATE OR REPLACE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql AS 'SELECT NULL::uuid';
"""


def _schema_files() -> list[Path]:
    files = [DATABASE / "schema" / "schema.sql", DATABASE / "schema" / "auth-roles.sql"]
    return files + sorted((DATABASE / "migrations").glob("*.sql"))


def _rebuild(url: str) -> None:
    import psycopg

    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE; DROP SCHEMA IF EXISTS auth CASCADE;")
        conn.execute("CREATE SCHEMA public;")
        conn.execute(_AUTH_STUB)
        for path in _schema_files():
            conn.execute(path.read_text())


@pytest.fixture(scope="module")
def database_url():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("set TEST_DATABASE_URL to a scratch Postgres database to run the database tests")
    _rebuild(url)
    return url


class Logins:
    """Signs tokens the way Supabase does (ES256) and creates accounts."""

    def __init__(self, url: str):
        from cryptography.hazmat.primitives.asymmetric import ec

        self.url = url
        self.private_key = ec.generate_private_key(ec.SECP256R1())

    def account(self, role: str = "student", email: str | None = None) -> dict:
        """A new account (the sign-up trigger gives it a profile) and its login header."""
        import psycopg
        from psycopg.types.json import Jsonb

        user_id = str(uuid.uuid4())
        email = email or f"{role}-{user_id[:8]}@example.edu"
        with psycopg.connect(self.url, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO auth.users (id, email, raw_user_meta_data) VALUES (%s, %s, %s)",
                (user_id, email, Jsonb({"role": role})),
            )
        return {"Authorization": f"Bearer {self.token(user_id, email)}"}

    def token(self, user_id: str, email: str, **extra) -> str:
        import time

        import jwt

        claims = {"sub": user_id, "email": email, "aud": "authenticated", "exp": int(time.time()) + 600, **extra}
        return jwt.encode(claims, self.private_key, algorithm="ES256", headers={"kid": "test"})


@pytest.fixture
def logins(database_url, monkeypatch):
    """DATABASE_URL pointed at the scratch database, and logins signed by a test key."""
    from app import auth

    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    found = Logins(database_url)

    class _Key:
        key = found.private_key.public_key()

    class _Client:
        def get_signing_key_from_jwt(self, token):
            return _Key()

    monkeypatch.setattr(auth, "_jwks_client", lambda url: _Client())
    return found


@pytest.fixture
def sql(database_url):
    """Runs a query on the scratch database and returns the rows as dicts."""
    import psycopg
    from psycopg.rows import dict_row

    def run(query: str, *params):
        with psycopg.connect(database_url, autocommit=True, row_factory=dict_row) as conn:
            cur = conn.execute(query, params or None)
            return cur.fetchall() if cur.description else []

    return run
