"""Tests for signing in and out over HTTP (app/routers/auth.py, decision
record 32).

Purpose: prove that no /api route answers without a session, that the
session's cookie is set and ended as the record says, that wrong passwords
lock an account for a while, and that a change asked for by an unknown page
is refused.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import passwords
from app.config import settings
from app.main import app
from app.models import Account, AccountSession
from app.routers.auth import COOKIE
from app.services import accounts

EMAIL = "learner@example.com"
PASSWORD = "correct horse battery"


@pytest.fixture
def account(session: Session) -> Account:
    return accounts.create_account(session, EMAIL, PASSWORD)


def sign_in(client: TestClient, email: str = EMAIL, password: str = PASSWORD, **kwargs):
    return client.post(
        "/api/auth/sign-in", json={"email": email, "password": password}, **kwargs
    )


def _guarded_routes() -> list[tuple[str, str]]:
    """Every method and path under /api, except signing in and out, as the
    API's own published schema lists them. No route is hidden from the
    schema (include_in_schema=False), so none escapes this list."""
    found = []
    for path, operations in app.openapi()["paths"].items():
        if not path.startswith("/api/") or path.startswith("/api/auth/"):
            continue
        for method in operations:
            found.append((method.upper(), path))
    return sorted(found)


GUARDED = _guarded_routes()


def test_the_guarded_routes_are_found():
    # A guard against the next test passing because it checked nothing.
    assert len(GUARDED) > 30
    assert ("GET", "/api/environments") in GUARDED


@pytest.mark.parametrize(("method", "path"), GUARDED)
def test_every_api_route_needs_a_session(anonymous_client: TestClient, method, path):
    url = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)

    response = anonymous_client.request(method, url)

    assert response.status_code == 401, f"{method} {path} answered without a session"
    assert response.json()["detail"] == "Sign in to continue."


def test_health_and_the_session_stay_open(anonymous_client: TestClient):
    assert anonymous_client.get("/health").status_code == 200
    assert anonymous_client.get("/api/auth/session").status_code == 200


def test_the_session_says_when_no_account_exists_yet(anonymous_client: TestClient):
    response = anonymous_client.get("/api/auth/session")

    assert response.json() == {"email": None, "has_accounts": False}


def test_the_session_says_signed_out_once_an_account_exists(
    anonymous_client: TestClient, account: Account
):
    response = anonymous_client.get("/api/auth/session")

    assert response.json() == {"email": None, "has_accounts": True}


def test_signing_in_sets_a_cookie_the_api_accepts(
    anonymous_client: TestClient, account: Account
):
    response = sign_in(anonymous_client)

    assert response.status_code == 200
    assert response.json() == {"email": EMAIL, "has_accounts": True}
    assert response.headers["cache-control"] == "no-store"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/" in cookie
    assert f"Max-Age={settings.session_days * 86400}" in cookie
    # The test client speaks plain HTTP, and nothing asked for Secure.
    assert "Secure" not in cookie

    assert anonymous_client.get("/api/environments").status_code == 200
    assert anonymous_client.get("/api/auth/session").json()["email"] == EMAIL


def test_the_email_is_matched_in_any_case(
    anonymous_client: TestClient, account: Account
):
    response = sign_in(anonymous_client, email="  Learner@EXAMPLE.com ")

    assert response.status_code == 200
    assert response.json()["email"] == EMAIL


def test_a_wrong_password_and_an_unknown_email_are_refused_alike(
    anonymous_client: TestClient, account: Account
):
    wrong_password = sign_in(anonymous_client, password="incorrect horse battery")
    unknown_email = sign_in(anonymous_client, email="nobody@example.com")

    for response in (wrong_password, unknown_email):
        assert response.status_code == 401
        assert response.json()["detail"] == "That email and password do not match."
        assert "set-cookie" not in response.headers
    assert anonymous_client.get("/api/environments").status_code == 401


def test_an_unknown_email_costs_a_password_check(
    anonymous_client: TestClient, account: Account, monkeypatch: pytest.MonkeyPatch
):
    checked = []
    real = passwords.verify_password
    monkeypatch.setattr(
        passwords,
        "verify_password",
        lambda password, stored: checked.append(stored) or real(password, stored),
    )

    sign_in(anonymous_client, email="nobody@example.com")

    assert checked == [passwords.unknown_account_hash()]


def test_the_database_keeps_only_the_tokens_hash(
    anonymous_client: TestClient, account: Account, session: Session
):
    sign_in(anonymous_client)
    token = anonymous_client.cookies[COOKIE]

    stored = session.scalars(select(AccountSession.token_hash)).all()

    assert stored == [passwords.token_hash(token)]
    assert token not in stored


def test_signing_out_ends_the_session_even_for_a_copied_cookie(
    anonymous_client: TestClient, account: Account
):
    sign_in(anonymous_client)
    copied = anonymous_client.cookies[COOKIE]

    response = anonymous_client.post("/api/auth/sign-out")

    assert response.status_code == 204
    assert 'paideia_session=""' in response.headers["set-cookie"]
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert anonymous_client.get("/api/environments").status_code == 401
    anonymous_client.cookies.set(COOKIE, copied)
    assert anonymous_client.get("/api/environments").status_code == 401


def test_signing_out_when_signed_out_is_no_error(anonymous_client: TestClient):
    assert anonymous_client.post("/api/auth/sign-out").status_code == 204


def test_an_expired_session_is_refused(
    anonymous_client: TestClient, account: Account, session: Session
):
    sign_in(anonymous_client)
    session.execute(
        update(AccountSession).values(
            expires_at=datetime.now(UTC) - timedelta(seconds=1)
        )
    )
    session.commit()

    assert anonymous_client.get("/api/environments").status_code == 401
    assert anonymous_client.get("/api/auth/session").json()["email"] is None


def test_an_unknown_token_is_refused(anonymous_client: TestClient, account: Account):
    anonymous_client.cookies.set(COOKIE, passwords.new_token())

    assert anonymous_client.get("/api/environments").status_code == 401


def test_five_wrong_passwords_lock_the_account_for_five_minutes(
    anonymous_client: TestClient, account: Account, session: Session
):
    for _ in range(accounts.MAX_FAILURES - 1):
        assert sign_in(anonymous_client, password="wrong password!").status_code == 401

    fifth = sign_in(anonymous_client, password="wrong password!")
    right_while_locked = sign_in(anonymous_client)

    assert fifth.status_code == 429
    assert fifth.json()["detail"] == "Too many wrong passwords. Try again in 5 minutes."
    assert fifth.headers["retry-after"] == "300"
    assert right_while_locked.status_code == 429
    assert "set-cookie" not in right_while_locked.headers

    # Five minutes later, the right password signs in and the count starts again.
    _lift_lock(session, account)
    assert sign_in(anonymous_client).status_code == 200
    session.refresh(account)
    assert account.failed_attempts == 0
    assert account.locked_until is None


def test_a_wrong_password_after_the_lock_locks_it_again(
    anonymous_client: TestClient, account: Account, session: Session
):
    for _ in range(accounts.MAX_FAILURES):
        sign_in(anonymous_client, password="wrong password!")
    _lift_lock(session, account)

    response = sign_in(anonymous_client, password="wrong password!")

    assert response.status_code == 429


def _lift_lock(session: Session, account: Account) -> None:
    session.execute(
        update(Account)
        .where(Account.id == account.id)
        .values(locked_until=datetime.now(UTC) - timedelta(seconds=1))
    )
    session.commit()


def test_a_change_asked_for_by_an_unknown_page_is_refused(
    anonymous_client: TestClient, account: Account
):
    sign_in(anonymous_client)
    body = {"name": "Operating Systems"}

    foreign = anonymous_client.post(
        "/api/environments", json=body, headers={"Origin": "http://evil.example"}
    )
    known = anonymous_client.post(
        "/api/environments", json=body, headers={"Origin": settings.cors_origin_list[0]}
    )
    own = anonymous_client.post(
        "/api/environments", json=body, headers={"Origin": "http://testserver"}
    )
    # Reading is not refused: CORS keeps the answer from an unknown page.
    read = anonymous_client.get(
        "/api/environments", headers={"Origin": "http://evil.example"}
    )

    assert foreign.status_code == 403
    assert (
        foreign.json()["detail"]
        == "This request came from a page Paideia does not know."
    )
    assert known.status_code == 201
    assert own.status_code == 201
    assert read.status_code == 200


def test_signing_in_from_an_unknown_page_is_refused(
    anonymous_client: TestClient, account: Account
):
    response = sign_in(anonymous_client, headers={"Origin": "http://evil.example"})

    assert response.status_code == 403
    assert "set-cookie" not in response.headers


def test_the_cookie_is_secure_over_https(
    anonymous_client: TestClient, account: Account
):
    anonymous_client.base_url = "https://testserver"

    response = sign_in(anonymous_client)

    assert "Secure" in response.headers["set-cookie"]


def test_the_cookie_is_secure_when_the_setting_says(
    anonymous_client: TestClient, account: Account, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(settings, "session_cookie_secure", True)

    response = sign_in(anonymous_client)

    assert "Secure" in response.headers["set-cookie"]


def test_a_new_password_signs_every_browser_out(
    anonymous_client: TestClient, account: Account, session: Session
):
    sign_in(anonymous_client)

    accounts.set_password(session, account, "a different long password")

    assert anonymous_client.get("/api/environments").status_code == 401
    assert sign_in(anonymous_client).status_code == 401
    assert (
        sign_in(anonymous_client, password="a different long password").status_code
        == 200
    )


def test_signing_in_needs_an_email_and_a_password(anonymous_client: TestClient):
    assert anonymous_client.post("/api/auth/sign-in", json={}).status_code == 422
    assert (
        anonymous_client.post(
            "/api/auth/sign-in", json={"email": EMAIL, "password": ""}
        ).status_code
        == 422
    )
