import json
import time
import unittest

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from observer.gate import STATE_COOKIE, Gate, GateError

AUTH = "https://auth.zyx.tw"
ORIGIN = "https://observer.zyx.tw"


class GateTest(unittest.TestCase):
    def setUp(self):
        self.private = Ed25519PrivateKey.generate()
        public = json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(self.private.public_key()))
        self.spent = set()

        def spend(jti, expires_at):
            if jti in self.spent:
                return False
            self.spent.add(jti)
            return True

        self.answer = {"live": True}
        self.gate = Gate(AUTH, "observer", ORIGIN, public, spend, fetcher=self.fetch)
        self.state = "s" * 32

    def fetch(self, url):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def token(self, **changes):
        now = int(time.time())
        claims = {"iss": AUTH, "aud": ORIGIN, "jti": "j1", "iat": now, "exp": now + 60, "sub": "owner", "sid": "sid1", "nonce": self.state, "auth_time": now, "sexp": now + 3600, "name": "Loki"}
        claims.update(changes)
        claims = {k: v for k, v in claims.items() if v is not None}
        return jwt.encode(claims, self.private, algorithm="EdDSA")

    def post(self, token, origin=AUTH, state=None, kind="application/x-www-form-urlencoded"):
        body = f"token={token}".encode()
        return self.gate.callback("POST", {"origin": origin, "content-type": kind}, {STATE_COOKIE: state or self.state}, body)

    def refuses(self, status, **kwargs):
        with self.assertRaises(GateError) as caught:
            self.post(**kwargs)
        self.assertEqual(caught.exception.status, status)

    def test_accepts_a_good_token(self):
        grant = self.post(self.token())
        self.assertEqual(grant["sid"], "sid1")
        self.assertEqual(grant["user"], {"id": "owner", "name": "Loki"})

    def test_refuses_a_replay(self):
        token = self.token()
        self.post(token)
        self.refuses(403, token=token)

    def test_refuses_other_origin_audience_state_key_and_age(self):
        self.refuses(403, token=self.token(), origin="https://evil.example")
        self.refuses(403, token=self.token(aud="https://nas.zyx.tw", jti="j2"))
        self.refuses(403, token=self.token(jti="j3"), state="t" * 32)
        other = Ed25519PrivateKey.generate()
        now = int(time.time())
        forged = jwt.encode({"iss": AUTH, "aud": ORIGIN, "jti": "j4", "iat": now, "exp": now + 60, "sub": "owner", "sid": "s", "nonce": self.state, "auth_time": now, "sexp": now + 9}, other, algorithm="EdDSA")
        self.refuses(403, token=forged)
        self.refuses(403, token=self.token(jti="j5", iat=int(time.time()) - 120))
        self.refuses(403, token=self.token(jti="j6", sid=None))
        self.refuses(415, token=self.token(jti="j7"), kind="text/plain")

    def test_live_follows_auth_and_fails_closed(self):
        self.assertTrue(self.gate.live("a"))
        self.answer = {"live": False}
        self.assertTrue(self.gate.live("a"))  # cached for live_cache_s
        self.gate.live_cache_s = 0
        self.assertFalse(self.gate.live("a"))
        self.answer = OSError("down")
        self.assertFalse(self.gate.live("b"))


if __name__ == "__main__":
    unittest.main()
