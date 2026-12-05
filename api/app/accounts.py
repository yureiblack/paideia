"""Accounts, from the terminal (decision record 32).

Purpose
-------
Who may sign in is decided on the computer that runs Paideia, never from the
page: the page cannot make an account, so nobody who finds the address can
claim the installation first. From api/, with the virtual environment active:

    python -m app.accounts create you@example.com     # asks for a password
    python -m app.accounts password you@example.com   # a new one; signs out everywhere
    python -m app.accounts list
    python -m app.accounts remove you@example.com

A password is typed twice and never shown, so it stays out of the shell's
history. Every account sees the same environments.
"""

import argparse
import getpass
import sys
from collections.abc import Callable, Sequence

from app import passwords
from app.db import SessionLocal
from app.services import accounts as service

# Asks for a password without echoing it. The tests replace it.
ask: Callable[[str], str] = getpass.getpass


def _new_password() -> str:
    password = ask(f"Password (at least {passwords.MIN_LENGTH} characters): ")
    if ask("The same again: ") != password:
        raise service.AccountError("The two passwords differ. Nothing was changed.")
    return password


def _create(email: str) -> str:
    with SessionLocal() as session:
        account = service.create_account(session, email, _new_password())
        return f"Made the account {account.email}. Sign in with it on the page."


def _password(email: str) -> str:
    with SessionLocal() as session:
        account = service.find_account(session, email)
        if account is None:
            raise service.AccountError(
                f"No account for {service.normalize_email(email)}."
            )
        ended = service.set_password(session, account, _new_password())
        signed_out = f" and signed out {ended} browser{'s' if ended != 1 else ''}"
        return f"Changed the password of {account.email}{signed_out if ended else ''}."


def _list() -> str:
    with SessionLocal() as session:
        found = service.list_accounts(session)
        if not found:
            return "No accounts yet. Make one with: python -m app.accounts create EMAIL"
        return "\n".join(
            f"{account.email}  (made {account.created_at:%Y-%m-%d})"
            for account in found
        )


def _remove(email: str) -> str:
    with SessionLocal() as session:
        account = service.find_account(session, email)
        if account is None:
            raise service.AccountError(
                f"No account for {service.normalize_email(email)}."
            )
        service.remove_account(session, account)
        return f"Removed the account {account.email}. Its environments stay."


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.accounts", description="Who may sign in to Paideia."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("create", "make an account; asks for its password"),
        ("password", "give an account a new password, and sign it out everywhere"),
        ("remove", "delete an account; the environments stay"),
    ):
        commands.add_parser(name, help=text).add_argument("email")
    commands.add_parser("list", help="every account")
    args = parser.parse_args(argv)

    try:
        if args.command == "create":
            message = _create(args.email)
        elif args.command == "password":
            message = _password(args.email)
        elif args.command == "remove":
            message = _remove(args.email)
        else:
            message = _list()
    except service.AccountError as problem:
        print(problem, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nNothing was changed.", file=sys.stderr)
        return 1
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
