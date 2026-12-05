"""Accounts, signing in and sessions (decision record 32).

Purpose
-------
Who may sign in, and which browsers are signed in. Nothing here knows about
HTTP or cookies: app/routers/auth.py turns these into a cookie and status
codes, and app/accounts.py into commands for the terminal.

- An account is made, or given a new password, only from the terminal, on
  the computer that runs Paideia. The page cannot make one, so nobody who
  finds the address can claim an installation before its owner.
- A wrong email and a wrong password are refused with the same error, after
  the same work, so a sign-in does not say which accounts exist.
- After MAX_FAILURES wrong passwords in a row, the account refuses every
  sign-in, the right password included, for LOCK. Each wrong password after
  that locks it again, so guessing goes at one password per LOCK. The right
  password, once the lock has passed, starts the count again.
- A new password ends every session of the account.

Each function receives the Session to work in, and commits its own changes.
"""

import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, exists, select, update
from sqlalchemy.orm import Session

from app import passwords
from app.config import settings
from app.models import Account, AccountSession

MAX_FAILURES = 5
LOCK = timedelta(minutes=5)
EMAIL_MAX_LENGTH = 254


class AccountError(ValueError):
    """An account that cannot be made or changed as asked; the message says
    why, in words for the person at the terminal."""


class WrongCredentials(Exception):
    """No account has this email and password."""


@dataclass
class Locked(Exception):
    """Too many wrong passwords: no sign-in for this many seconds."""

    seconds: int


def normalize_email(email: str) -> str:
    """An email as accounts are kept and matched: trimmed, in lower case."""
    return email.strip().lower()


def email_problem(email: str) -> str | None:
    """Why an email cannot name an account, or None when it can. Only its
    shape is checked: Paideia sends no mail, so the address is a name."""
    local, at, domain = email.partition("@")
    if not at or not local or not domain or "@" in domain:
        return "An email needs one @, with something either side."
    if any(character.isspace() for character in email):
        return "An email has no spaces."
    if len(email) > EMAIL_MAX_LENGTH:
        return f"An email may have at most {EMAIL_MAX_LENGTH} characters."
    return None


def find_account(session: Session, email: str) -> Account | None:
    """The account with this email, in any case, or None."""
    return session.scalar(
        select(Account).where(Account.email == normalize_email(email))
    )


def list_accounts(session: Session) -> list[Account]:
    """Every account, oldest first, then by email."""
    return list(
        session.scalars(select(Account).order_by(Account.created_at, Account.email))
    )


def has_accounts(session: Session) -> bool:
    """Whether anyone can sign in yet."""
    return bool(session.scalar(select(exists().select_from(Account))))


def create_account(session: Session, email: str, password: str) -> Account:
    """Make an account, or refuse with an AccountError saying why."""
    email = normalize_email(email)
    problem = email_problem(email) or passwords.password_problem(password)
    if problem:
        raise AccountError(problem)
    if find_account(session, email) is not None:
        raise AccountError(f"An account for {email} already exists.")
    account = Account(email=email, password_hash=passwords.hash_password(password))
    session.add(account)
    session.commit()
    return account


def set_password(session: Session, account: Account, password: str) -> int:
    """Give the account a new password, lift any lock, and end every session
    it has, so a browser signed in with the old password is signed out.
    Returns how many sessions were ended."""
    problem = passwords.password_problem(password)
    if problem:
        raise AccountError(problem)
    account.password_hash = passwords.hash_password(password)
    account.failed_attempts = 0
    account.locked_until = None
    ended = _end_sessions(session, account.id)
    session.commit()
    return ended


def remove_account(session: Session, account: Account) -> None:
    """Delete the account; its sessions go with it. The environments stay:
    they belong to the installation, not to an account."""
    session.delete(account)
    session.commit()


def authenticate(
    session: Session, email: str, password: str, now: datetime | None = None
) -> Account:
    """The account this email and password sign in to.

    Raises WrongCredentials for a wrong email or password, and Locked while
    the account refuses sign-ins. The lock is checked before the password,
    so a locked account costs no hashing.
    """
    now = now or datetime.now(UTC)
    account = find_account(session, email)
    if account is None:
        # The same work as a real check, so the time taken does not tell.
        passwords.verify_password(password, passwords.unknown_account_hash())
        raise WrongCredentials
    if account.locked_until is not None and account.locked_until > now:
        raise Locked(_seconds_until(account.locked_until, now))
    if not passwords.verify_password(password, account.password_hash):
        # Counted in the database, so two wrong passwords at once both count.
        failures = session.execute(
            update(Account)
            .where(Account.id == account.id)
            .values(failed_attempts=Account.failed_attempts + 1)
            .returning(Account.failed_attempts),
            execution_options={"synchronize_session": False},
        ).scalar_one()
        if failures >= MAX_FAILURES:
            account.locked_until = now + LOCK
            session.commit()
            raise Locked(_seconds_until(account.locked_until, now))
        session.commit()
        raise WrongCredentials
    account.failed_attempts = 0
    account.locked_until = None
    session.commit()
    return account


def start_session(
    session: Session, account: Account, now: datetime | None = None
) -> str:
    """Sign a browser in: store a new session and return its token, which
    only the browser keeps. The account's expired sessions are cleared."""
    now = now or datetime.now(UTC)
    session.execute(
        delete(AccountSession).where(
            AccountSession.account_id == account.id, AccountSession.expires_at <= now
        )
    )
    token = passwords.new_token()
    session.add(
        AccountSession(
            account_id=account.id,
            token_hash=passwords.token_hash(token),
            expires_at=now + timedelta(days=settings.session_days),
        )
    )
    session.commit()
    return token


def account_for_token(
    session: Session, token: str, now: datetime | None = None
) -> Account | None:
    """The account a session's token signs in to, or None when the token is
    unknown, ended or expired."""
    now = now or datetime.now(UTC)
    return session.scalar(
        select(Account)
        .join(AccountSession, AccountSession.account_id == Account.id)
        .where(
            AccountSession.token_hash == passwords.token_hash(token),
            AccountSession.expires_at > now,
        )
    )


def end_session(session: Session, token: str) -> None:
    """Sign a browser out. A token that is not signed in is no error."""
    session.execute(
        delete(AccountSession).where(
            AccountSession.token_hash == passwords.token_hash(token)
        )
    )
    session.commit()


def _end_sessions(session: Session, account_id: uuid.UUID) -> int:
    result = session.execute(
        delete(AccountSession).where(AccountSession.account_id == account_id)
    )
    return int(getattr(result, "rowcount", 0) or 0)


def _seconds_until(moment: datetime, now: datetime) -> int:
    return max(1, math.ceil((moment - now).total_seconds()))
