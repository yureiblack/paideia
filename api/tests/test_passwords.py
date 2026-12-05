"""Tests for app/passwords.py: how passwords and tokens are kept (decision
record 32).

Purpose: prove a password is stored only as a salted scrypt hash that
records its own settings, that the hash checks the password and nothing
else, and that a stored value this module did not write matches nothing.
"""

import hashlib

import pytest

from app import passwords

PASSWORD = "correct horse battery"


def test_a_hash_checks_its_password_and_no_other():
    stored = passwords.hash_password(PASSWORD)

    assert passwords.verify_password(PASSWORD, stored)
    assert not passwords.verify_password("correct horse batterY", stored)
    assert not passwords.verify_password("", stored)


def test_a_hash_records_its_settings_and_never_the_password():
    stored = passwords.hash_password(PASSWORD)

    scheme, n, r, p, _salt, _key = stored.split("$")

    assert (scheme, int(n), int(r), int(p)) == ("scrypt", 2**15, 8, 3)
    assert PASSWORD not in stored


def test_each_hash_has_its_own_salt():
    assert passwords.hash_password(PASSWORD) != passwords.hash_password(PASSWORD)


def test_a_hash_made_with_other_settings_still_checks():
    # As if the settings were raised after this password was stored.
    salt = b"0123456789abcdef"
    key = hashlib.scrypt(PASSWORD.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    stored = "$".join(
        ("scrypt", "16384", "8", "1", passwords._encode(salt), passwords._encode(key))
    )

    assert passwords.verify_password(PASSWORD, stored)


@pytest.mark.parametrize(
    "stored",
    [
        "",
        PASSWORD,
        "bcrypt$16384$8$1$AAAA$AAAA",
        "scrypt$16384$8$1$not base64!$AAAA",
        "scrypt$sixteen$8$1$AAAA$AAAA",
        "scrypt$16384$8$1$AAAA",
        # A cost that would take gigabytes to check.
        f"scrypt${2**24}$8$1$AAAA$AAAA",
    ],
)
def test_a_stored_value_this_module_did_not_write_matches_nothing(stored):
    assert not passwords.verify_password(PASSWORD, stored)


def test_a_password_needs_six_to_1024_characters():
    assert (
        passwords.password_problem("x" * 5) == "A password needs at least 6 characters."
    )
    assert passwords.password_problem("x" * 6) is None
    assert passwords.password_problem("x" * 1024) is None
    assert passwords.password_problem("x" * 1025) == (
        "A password may have at most 1024 characters."
    )


def test_the_unknown_account_hash_matches_no_likely_password():
    stored = passwords.unknown_account_hash()

    assert stored == passwords.unknown_account_hash()
    assert not passwords.verify_password("", stored)
    assert not passwords.verify_password(PASSWORD, stored)


def test_tokens_are_random_and_kept_by_their_hash():
    token = passwords.new_token()

    assert token != passwords.new_token()
    assert len(token) >= 43
    assert passwords.token_hash(token) == hashlib.sha256(token.encode()).hexdigest()
    assert passwords.token_hash(token) != token
