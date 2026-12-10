# Sign-in through auth.zyx.tw, the Python form of zyx-tw/auth client/gate.ts.
# Keep the two alike: the same cookie, checks and limits.
#
# 1. start() sends the browser to auth.zyx.tw with a random state in a cookie.
# 2. auth.zyx.tw posts a signed token back to /auth/callback.
# 3. callback() checks the signature, audience, age, state and replay, and
#    returns the grant. The service then makes its own session.
# 4. live(sid) asks auth.zyx.tw whether that session still stands, so a
#    sign-out or revoke there reaches the service.
import json
import secrets
import time
import urllib.parse
import urllib.request

import jwt

STATE_COOKIE = "__Host-gate_state"
MAX_TOKEN = 4096
MAX_BODY = 8192
REQUIRED = ["jti", "exp", "iat", "sub", "sid", "nonce", "auth_time", "sexp"]


class GateError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def fetch_live(url):
    with urllib.request.urlopen(url, timeout=5) as response:
        if response.status != 200:
            raise OSError(response.status)
        return json.loads(response.read(4096))


class Gate:
    def __init__(self, auth_origin, app, origin, public_jwk, spend, live_cache_s=10, live_grace_s=120, fetcher=fetch_live, clock=time.time):
        self.auth_origin = auth_origin
        self.app = app
        self.origin = origin
        self.key = jwt.PyJWK(public_jwk, "EdDSA").key
        # spend(jti, expires_at) marks a token id used; False if it already was.
        self.spend = spend
        self.live_cache_s = live_cache_s
        self.live_grace_s = live_grace_s
        self.fetcher = fetcher
        self.clock = clock
        self.answers = {}

    def start(self):
        """(location, set-cookie) for the 302 to auth.zyx.tw."""
        state = secrets.token_urlsafe(24)
        location = f"{self.auth_origin}/authorize?app={urllib.parse.quote(self.app)}&state={state}"
        cookie = f"{STATE_COOKIE}={state}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=300"
        return location, cookie

    clear_state = f"{STATE_COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0"

    def callback(self, method, headers, cookies, body):
        """The grant from a posted token: {sid, auth_time, expires_at, user}.
        body is the raw form, at most MAX_BODY bytes. Raises GateError."""
        if method != "POST":
            raise GateError(405, "method")
        # auth.zyx.tw's page posts the form, so the browser names it as Origin.
        if headers.get("origin") != self.auth_origin:
            raise GateError(403, "origin")
        if not (headers.get("content-type") or "").startswith("application/x-www-form-urlencoded"):
            raise GateError(415, "type")
        if len(body) > MAX_BODY:
            raise GateError(413, "size")
        state = cookies.get(STATE_COOKIE)
        if not state:
            raise GateError(400, "no state")
        token = urllib.parse.parse_qs(body.decode("utf-8", "replace")).get("token", [None])[0]
        if not isinstance(token, str) or len(token) > MAX_TOKEN:
            raise GateError(400, "token")
        try:
            claims = jwt.decode(
                token,
                self.key,
                algorithms=["EdDSA"],
                audience=self.origin,
                issuer=self.auth_origin,
                leeway=5,
                options={"require": REQUIRED},
            )
        except jwt.PyJWTError:
            raise GateError(403, "signature") from None
        # maxTokenAge 60 s with 5 s tolerance, as in gate.ts.
        if not isinstance(claims["iat"], (int, float)) or self.clock() - claims["iat"] > 65:
            raise GateError(403, "signature")
        if claims["nonce"] != state:
            raise GateError(403, "state")
        if not self.spend(str(claims["jti"]), claims["exp"] + 10):
            raise GateError(403, "replay")
        sid, auth_time, sexp, sub = claims["sid"], claims["auth_time"], claims["sexp"], claims["sub"]
        if not isinstance(sid, str) or not isinstance(auth_time, (int, float)) or not isinstance(sexp, (int, float)) or not isinstance(sub, str):
            raise GateError(403, "claims")
        name = claims.get("name")
        return {"sid": sid, "auth_time": auth_time, "expires_at": sexp, "user": {"id": sub, "name": name if isinstance(name, str) else sub}}

    def live(self, sid):
        """True while auth.zyx.tw says the session stands. A "no" counts at
        once. When auth cannot be reached, the last "yes" holds for the grace
        period, then fails closed. Blocking: call it off the event loop."""
        now = self.clock()
        last = self.answers.get(sid)
        if last and now - last["at"] < self.live_cache_s:
            return last["live"]
        try:
            live = self.fetcher(f"{self.auth_origin}/api/live?sid={urllib.parse.quote(sid)}").get("live") is True
            if len(self.answers) > 1000:
                self.answers.clear()
            self.answers[sid] = {"live": live, "at": now, "ok_at": now}
            return live
        except Exception:  # noqa: BLE001 - any failure to ask counts as "cannot reach"
            stands = bool(last) and last["live"] and now - last["ok_at"] < self.live_grace_s
            self.answers[sid] = {"live": stands, "at": now, "ok_at": last["ok_at"] if last else 0}
            return stands
