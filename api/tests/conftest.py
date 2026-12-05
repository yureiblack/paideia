"""Shared test fixtures: a separate test database, and a clean slate per test.

Purpose
-------
Tests that write data must never touch the development database. This file
gives them their own:

1. A database named after the real one with "_test" appended, so "paideia"
   becomes "paideia_test". It is dropped and recreated empty at the start of
   every test run, then built purely by running the Alembic migrations. A
   model change that ships without its migration therefore breaks the tests.
2. A guard that refuses to run against any database not named *_test.
3. One connection per test, inside a transaction that is rolled back when the
   test ends. Every test starts from an empty database, and nothing is ever
   really written, which also makes the suite fast. Each request, and each
   background task, gets its own Session on that connection, as in production.
4. An empty temporary data folder per test, so no test touches the real data/.

Code under test may call session.commit() freely. Inside the outer transaction
each commit only releases a savepoint, a bookmark inside the transaction, so
the final rollback still undoes everything.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import URL, Connection, Engine, create_engine, make_url, text
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_session, get_session_factory
from app.main import app
from app.models import Account
from app.routers.auth import require_account
from app.routers.deps import get_dispatcher, get_llm
from app.routers.search import get_embedder, get_reranker
from app.services.jobs import InlineDispatcher
from tests.fakes import FakeEmbedder, FakeReranker, MockProvider

API_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point every test at its own empty data folder, never the real data/.

    autouse applies it to every test without being asked for. Code that stores
    files reads settings.data_dir at call time, so this redirects all of it.
    """
    folder = tmp_path / "data"
    monkeypatch.setattr(settings, "data_dir", folder)
    return folder


def _test_database_url() -> URL:
    """The development URL with "_test" appended to the database name."""
    url = make_url(settings.database_url)
    test_url = url.set(database=f"{url.database}_test")
    if not (test_url.database or "").endswith("_test"):
        raise RuntimeError(
            f"Refusing to run tests against {test_url.database!r}: "
            "the test database name must end in _test."
        )
    return test_url


def _recreate_database(url: URL) -> None:
    """Drop the test database if it exists and create it empty.

    CREATE and DROP DATABASE cannot run inside a transaction, so this connects
    to Postgres's built-in "postgres" database in autocommit mode. WITH (FORCE)
    closes any leftover connections, from an editor or a crashed run, that
    would otherwise block the drop.
    """
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(
            text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)')
        )
        connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


def alembic_config(url: URL) -> Config:
    """Alembic's configuration, aimed at the given database instead of dev."""
    config = Config(str(API_DIR / "alembic.ini"))
    config.attributes["database_url"] = url.render_as_string(hide_password=False)
    return config


@pytest.fixture(scope="session")
def test_database_url() -> URL:
    return _test_database_url()


@pytest.fixture(scope="session")
def test_engine(test_database_url: URL) -> Iterator[Engine]:
    """Build the test database once per run, from the migrations alone."""
    _recreate_database(test_database_url)
    command.upgrade(alembic_config(test_database_url), "head")
    engine = create_engine(test_database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def connection(test_engine: Engine) -> Iterator[Connection]:
    """One connection per test, inside a transaction rolled back at the end."""
    with test_engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()
    _vacuum_chunks(test_engine)


def _vacuum_chunks(engine: Engine) -> None:
    """Clear the vector index of the passages the test just rolled back.

    A rollback removes rows from view, but their entries stay in the vector
    index until VACUUM removes them. Over a whole run the index would fill
    with hundreds of dead copies of the same fixture passages, and a search
    the planner sends through the index could end among them, before
    reaching the live rows: semantic search then found one passage of three.
    In production autovacuum does this; here every test starts from a clean
    index, as it starts from an empty database. VACUUM cannot run inside a
    transaction, hence the separate autocommit connection.
    """
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("VACUUM (INDEX_CLEANUP ON) document_chunks"))


def _session_on(connection: Connection) -> Session:
    """A Session whose commits only release savepoints in the test transaction."""
    return Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )


@pytest.fixture
def session(connection: Connection) -> Iterator[Session]:
    """A Session for calling services directly, rolled back with the test."""
    session = _session_on(connection)
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def session_factory(connection: Connection):
    """What background tasks receive in tests: Sessions on the test connection."""
    return lambda: _session_on(connection)


@pytest.fixture
def embedder() -> FakeEmbedder:
    """The embedder the client's requests and background tasks use: the fast,
    offline fake. Tests that need the real model ask for it explicitly."""
    return FakeEmbedder()


@pytest.fixture
def reranker() -> FakeReranker:
    """The reranker the client's searches use: the fast, offline fake."""
    return FakeReranker()


@pytest.fixture
def llm() -> MockProvider:
    """The language model the client's requests use: a scripted stand-in.
    No test talks to a real model unless it asks for one."""
    return MockProvider()


def _client(
    connection: Connection, session_factory, embedder, reranker, llm, signed_in: bool
) -> Iterator[TestClient]:
    def request_session() -> Iterator[Session]:
        with _session_on(connection) as session:
            yield session

    app.dependency_overrides[get_session] = request_session
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    app.dependency_overrides[get_embedder] = lambda: embedder
    app.dependency_overrides[get_reranker] = lambda: reranker
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_dispatcher] = InlineDispatcher
    if signed_in:
        app.dependency_overrides[require_account] = lambda: SIGNED_IN
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


# The account the client's requests are signed in as. It is never stored:
# no endpoint but signing in reads the account, only that there is one.
SIGNED_IN = Account(email="learner@example.com", password_hash="unused")


@pytest.fixture
def client(
    connection: Connection, session_factory, embedder, reranker, llm
) -> Iterator[TestClient]:
    """An HTTP client whose requests all run inside the test transaction,
    signed in (decision record 32) without the cost of a real sign-in.

    Every request gets its own Session, as in production, so one request
    cannot read another's stale objects. Background tasks get Sessions on the
    same connection through the overridden session factory.
    """
    yield from _client(connection, session_factory, embedder, reranker, llm, True)


@pytest.fixture
def anonymous_client(
    connection: Connection, session_factory, embedder, reranker, llm
) -> Iterator[TestClient]:
    """The same client, signed in as nobody: requests pass the real check,
    and a test signs in through POST /api/auth/sign-in like the page does."""
    yield from _client(connection, session_factory, embedder, reranker, llm, False)
