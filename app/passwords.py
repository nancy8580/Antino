"""Password hashing with scrypt from Python's standard library."""

import hashlib
import hmac
import secrets

# scrypt settings: n is the cost (memory and time), r the block size, p the
# parallelism. n=2**14, r=8 uses 16 MB and takes tens of milliseconds: cheap
# for one login, very expensive for someone trying millions of guesses.
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SALT_BYTES = 16


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    """Run scrypt with the given settings; shared by hashing and checking."""
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)


def hash_password(password: str) -> str:
    """Turn a password into a string that is safe to store.

    A new random salt per password means two people with the same password get
    different hashes. The settings are stored with the hash so they can be
    raised later without breaking existing passwords.
    """
    salt = secrets.token_bytes(SALT_BYTES)
    digest = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Check a password against a stored hash.

    compare_digest takes the same time however many characters match, so the
    response time gives an attacker no hints.
    """
    try:
        algorithm, n, r, p, salt_hex, digest_hex = stored_hash.split("$")
        if algorithm != "scrypt":
            return False
        digest = _scrypt(password, bytes.fromhex(salt_hex), int(n), int(r), int(p))
    except ValueError:
        return False
    return hmac.compare_digest(digest, bytes.fromhex(digest_hex))
