"""Contraseñas con argon2id (sin base de datos)."""

import pytest

from api.auth.passwords import MIN_PASSWORD_LENGTH, PasswordError, burn_time, hash_password, verify_password


def test_hash_is_argon2id_and_verifies():
    h = hash_password("una clave bastante larga")
    assert h.startswith("$argon2id$")
    assert "una clave" not in h
    assert verify_password(h, "una clave bastante larga") == (True, False)
    assert verify_password(h, "una clave bastante largA") == (False, False)


def test_same_password_gives_different_hashes():
    assert hash_password("otra clave muy larga") != hash_password("otra clave muy larga")


@pytest.mark.parametrize("password, message", [
    ("x" * (MIN_PASSWORD_LENGTH - 1), "al menos 12"),
    (" " * 20, "solo espacios"),
    ("x" * 1025, "no puede pasar"),
])  # fmt: skip
def test_rules(password, message):
    with pytest.raises(PasswordError, match=message):
        hash_password(password)


def test_exactly_twelve_characters_is_enough():
    assert hash_password("x" * MIN_PASSWORD_LENGTH).startswith("$argon2id$")


def test_a_huge_password_is_rejected_without_hashing():
    h = hash_password("una clave bastante larga")
    assert verify_password(h, "y" * 5000) == (False, False)


def test_a_broken_hash_does_not_raise():
    assert verify_password("no-es-un-hash", "una clave bastante larga") == (False, False)
    burn_time("lo que sea")  # no lanza
