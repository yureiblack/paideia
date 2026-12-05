"""Tests for accounts (app/services/accounts.py) and the commands that make
them (app/accounts.py), decision record 32.

Purpose: prove an account's email is kept in one form and never twice, that
a password must be long enough, that changing it or removing the account
ends its sessions, and that the terminal commands do what they say.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import accounts as commands
from app import passwords
from app.models import Account, AccountSession, Environment
from app.services import accounts

PASSWORD = "correct horse battery"


def test_an_account_is_kept_trimmed_in_lower_case(session: Session):
    account = accounts.create_account(session, "  Learner@Example.COM ", PASSWORD)

    assert account.email == "learner@example.com"
    assert passwords.verify_password(PASSWORD, account.password_hash)
    assert accounts.find_account(session, "LEARNER@example.com") == account


def test_an_email_has_one_account(session: Session):
    accounts.create_account(session, "learner@example.com", PASSWORD)

    with pytest.raises(accounts.AccountError, match="already exists"):
        accounts.create_account(session, "Learner@example.com", PASSWORD)


@pytest.mark.parametrize(
    ("email", "problem"),
    [
        ("learner", "one @"),
        ("@example.com", "one @"),
        ("learner@", "one @"),
        ("a@b@example.com", "one @"),
        ("learner name@example.com", "no spaces"),
        ("x" * 250 + "@example.com", "at most 254"),
    ],
)
def test_an_email_must_look_like_one(session: Session, email, problem):
    with pytest.raises(accounts.AccountError, match=problem):
        accounts.create_account(session, email, PASSWORD)


def test_a_short_password_is_refused(session: Session):
    with pytest.raises(accounts.AccountError, match="at least 6"):
        accounts.create_account(session, "learner@example.com", "short")
    assert not accounts.has_accounts(session)


def test_has_accounts(session: Session):
    assert not accounts.has_accounts(session)
    accounts.create_account(session, "learner@example.com", PASSWORD)
    assert accounts.has_accounts(session)


def test_a_new_password_ends_every_session_and_lifts_the_lock(session: Session):
    account = accounts.create_account(session, "learner@example.com", PASSWORD)
    accounts.start_session(session, account)
    accounts.start_session(session, account)
    account.failed_attempts = 7
    session.commit()

    ended = accounts.set_password(session, account, "a different long password")

    assert ended == 2
    assert account.failed_attempts == 0
    assert account.locked_until is None
    assert session.scalar(select(func.count()).select_from(AccountSession)) == 0


def test_removing_an_account_ends_its_sessions_and_keeps_the_environments(
    session: Session,
):
    account = accounts.create_account(session, "learner@example.com", PASSWORD)
    token = accounts.start_session(session, account)
    session.add(Environment(name="Operating Systems"))
    session.commit()

    accounts.remove_account(session, account)

    assert accounts.account_for_token(session, token) is None
    assert session.scalar(select(func.count()).select_from(AccountSession)) == 0
    assert session.scalar(select(func.count()).select_from(Environment)) == 1


def test_signing_in_clears_the_accounts_expired_sessions(session: Session):
    account = accounts.create_account(session, "learner@example.com", PASSWORD)
    long_ago = datetime.now(UTC) - timedelta(days=365)
    accounts.start_session(session, account, now=long_ago)

    accounts.start_session(session, account)

    assert session.scalar(select(func.count()).select_from(AccountSession)) == 1


# The terminal commands, on the test database, with the password typed by
# the test.


@pytest.fixture
def terminal(session_factory, monkeypatch: pytest.MonkeyPatch):
    typed: list[str] = []
    monkeypatch.setattr(commands, "SessionLocal", session_factory)
    monkeypatch.setattr(commands, "ask", lambda prompt: typed.pop(0))
    return typed


def test_create_asks_for_the_password_twice(terminal, session: Session, capsys):
    terminal.extend([PASSWORD, PASSWORD])

    code = commands.main(["create", "Learner@Example.com"])

    assert code == 0
    assert "Made the account learner@example.com" in capsys.readouterr().out
    account = accounts.find_account(session, "learner@example.com")
    assert account is not None
    assert passwords.verify_password(PASSWORD, account.password_hash)


def test_create_with_two_different_passwords_makes_nothing(
    terminal, session: Session, capsys
):
    terminal.extend([PASSWORD, "something else entirely"])

    code = commands.main(["create", "learner@example.com"])

    assert code == 1
    assert "The two passwords differ" in capsys.readouterr().err
    assert not accounts.has_accounts(session)


def test_create_says_why_it_refused(terminal, capsys):
    terminal.extend(["short", "short"])

    assert commands.main(["create", "learner@example.com"]) == 1
    assert "at least 6 characters" in capsys.readouterr().err


def test_password_signs_the_account_out_everywhere(terminal, session: Session, capsys):
    account = accounts.create_account(session, "learner@example.com", PASSWORD)
    accounts.start_session(session, account)
    terminal.extend(["a different long password"] * 2)

    code = commands.main(["password", "learner@example.com"])

    assert code == 0
    assert capsys.readouterr().out.strip() == (
        "Changed the password of learner@example.com and signed out 1 browser."
    )
    session.refresh(account)
    assert passwords.verify_password("a different long password", account.password_hash)


def test_password_for_an_unknown_account(terminal, capsys):
    assert commands.main(["password", "nobody@example.com"]) == 1
    assert "No account for nobody@example.com." in capsys.readouterr().err


def test_list_and_remove(terminal, session: Session, capsys):
    assert commands.main(["list"]) == 0
    assert "No accounts yet" in capsys.readouterr().out

    accounts.create_account(session, "learner@example.com", PASSWORD)
    accounts.create_account(session, "teacher@example.com", PASSWORD)
    assert commands.main(["list"]) == 0
    listed = capsys.readouterr().out
    assert listed.index("learner@example.com") < listed.index("teacher@example.com")

    assert commands.main(["remove", "teacher@example.com"]) == 0
    assert "Removed the account teacher@example.com" in capsys.readouterr().out
    assert [a.email for a in accounts.list_accounts(session)] == ["learner@example.com"]
    assert session.scalar(select(func.count()).select_from(Account)) == 1
