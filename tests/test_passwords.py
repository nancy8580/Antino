"""Tests for password hashing."""

from app.passwords import hash_password, verify_password


def test_correct_password_verifies():
    assert verify_password("s3cret!", hash_password("s3cret!"))


def test_wrong_password_fails():
    assert not verify_password("wrong", hash_password("s3cret!"))


def test_same_password_gets_different_hashes():
    assert hash_password("same") != hash_password("same")


def test_hash_does_not_contain_the_password():
    assert "s3cret" not in hash_password("s3cret!")


def test_malformed_hash_is_rejected_not_crashed():
    assert not verify_password("anything", "not-a-hash")
