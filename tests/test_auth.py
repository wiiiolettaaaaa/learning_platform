import tempfile
import unittest
from pathlib import Path

from app.auth import AuthError, create_token, decode_token, get_secret, hash_password, verify_password

SECRET = "test-secret"


class PasswordTests(unittest.TestCase):
    def test_hash_and_verify(self):
        h = hash_password("secret123")
        self.assertTrue(verify_password("secret123", h))
        self.assertFalse(verify_password("wrong", h))

    def test_salt_makes_hashes_differ(self):
        self.assertNotEqual(hash_password("same"), hash_password("same"))

    def test_garbage_hash_is_rejected(self):
        self.assertFalse(verify_password("x", "not-a-hash"))


class TokenTests(unittest.TestCase):
    def test_roundtrip(self):
        t = create_token("ann", "student", SECRET, 3600, now=1000)
        p = decode_token(t, SECRET, now=1500)
        self.assertEqual((p["sub"], p["role"]), ("ann", "student"))

    def test_expired(self):
        t = create_token("ann", "student", SECRET, 60, now=1000)
        with self.assertRaises(AuthError):
            decode_token(t, SECRET, now=1061)

    def test_wrong_secret(self):
        t = create_token("ann", "student", SECRET, 3600, now=1000)
        with self.assertRaises(AuthError):
            decode_token(t, "other", now=1001)

    def test_tampered_payload(self):
        h, p, s = create_token("ann", "student", SECRET, 3600, now=1000).split(".")
        forged = create_token("ann", "teacher", "attacker", 3600, now=1000).split(".")[1]
        with self.assertRaises(AuthError):
            decode_token(f"{h}.{forged}.{s}", SECRET, now=1001)

    def test_malformed(self):
        for bad in ("", "abc", "a.b", "a.b.c.d"):
            with self.assertRaises(AuthError):
                decode_token(bad, SECRET)


class SecretTests(unittest.TestCase):
    def test_secret_is_persisted(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / ".secret"
            first = get_secret(path)
            self.assertEqual(first, get_secret(path))
            self.assertGreaterEqual(len(first), 32)


if __name__ == "__main__":
    unittest.main()
