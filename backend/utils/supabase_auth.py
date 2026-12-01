"""Utility — checks a Supabase sign-in token and says whose it is: a signed-in user, or a guest's anonymous sign-in.

Supabase signs each token with the project's private key and publishes the matching public keys (the "key list"),
so the server checks the signature, expiry, audience and issuer itself, with no secret and no call per request.
Projects still on the older shared-secret tokens are checked by asking Supabase's sign-in service instead.
"""
import logging
from typing import Optional

import httpx2 as httpx
import jwt

from .accounts import Identity

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10.0
SIGNED_IN_ROLE = "authenticated"  # every signed-in user and guest; the server's own key has another role
KEY_ALGORITHMS = ["ES256", "RS256"]
# Allowed difference between our clock and Supabase's: a token made a moment ago can look a few seconds
# "from the future" to a server whose clock is slightly behind, and must still be accepted
CLOCK_LEEWAY_SECONDS = 60


class SupabaseAuthenticator:
    def __init__(self, url: str, publishable_key: str, http: Optional[httpx.Client] = None,
                 keys: Optional[jwt.PyJWKClient] = None) -> None:
        self._auth = f"{url.rstrip('/')}/auth/v1"
        self._publishable_key = publishable_key
        self._http = http or httpx.Client(timeout=TIMEOUT_SECONDS)
        # The key list is fetched once and kept; a token signed by a new key fetches it again
        self._keys = keys or jwt.PyJWKClient(f"{self._auth}/.well-known/jwks.json", cache_keys=True, lifespan=3600)

    def identify(self, token: str) -> Optional[Identity]:
        try:
            algorithm = jwt.get_unverified_header(token).get("alg")
        except jwt.PyJWTError:
            return None
        if algorithm in KEY_ALGORITHMS:
            return self._from_signature(token)
        if algorithm == "HS256":
            return self._from_sign_in_service(token)
        return None  # anything else (including "none") is refused

    def _from_signature(self, token: str) -> Optional[Identity]:
        try:
            key = self._keys.get_signing_key_from_jwt(token)
            claims = jwt.decode(token, key.key, algorithms=KEY_ALGORITHMS, audience=SIGNED_IN_ROLE,
                                issuer=self._auth, leeway=CLOCK_LEEWAY_SECONDS, options={"require": ["exp", "sub", "aud", "iss"]})
        except jwt.PyJWTError:
            return None
        if claims.get("role") != SIGNED_IN_ROLE:
            return None
        return Identity(user_id=str(claims["sub"]), is_guest=bool(claims.get("is_anonymous", False)),
                        two_step_passed=claims.get("aal") == "aal2")

    def _from_sign_in_service(self, token: str) -> Optional[Identity]:
        try:
            response = self._http.get(f"{self._auth}/user",
                                      headers={"apikey": self._publishable_key, "Authorization": f"Bearer {token}"})
        except httpx.HTTPError:
            logger.warning("Couldn't reach Supabase's sign-in service to check a token")
            return None
        if response.status_code != 200:
            return None
        user = response.json()
        if user.get("role") != SIGNED_IN_ROLE or not user.get("id"):
            return None
        # The sign-in service has just confirmed the token, so its own claims can be read for the steps passed
        claims = jwt.decode(token, options={"verify_signature": False})
        return Identity(user_id=str(user["id"]), is_guest=bool(user.get("is_anonymous", False)),
                        two_step_passed=claims.get("aal") == "aal2")
