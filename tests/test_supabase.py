"""Tests for the Supabase connection, offline: the requests the database sends, and the sign-in token checks
(signed here with a key made for the test, so the signatures are real but nothing reaches the network)."""
import json
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import httpx2 as httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from backend.db import Profile, ReportNotFound, ReportRecord, UsernameTaken
from backend.db.supabase import SupabaseDatabase, SupabaseError
from backend.utils.accounts import Identity
from backend.utils.accounts_setup import accounts_from_config
from backend.utils.supabase_auth import SupabaseAuthenticator

URL = "https://proj.supabase.co"
ISSUER = f"{URL}/auth/v1"
SINCE = datetime(2026, 11, 1, tzinfo=timezone.utc)
REPORT = {"id": "a" * 32, "owner_id": "u1", "is_example": False, "dataset_name": "w.csv", "status": "queued",
          "step": "", "error": None, "failure": None, "refunded": False, "cost_usd": 0, "created_at": "2026-11-29T15:00:00+00:00",
          "finished_at": None}


class FakeDataApi:
    """Records each request and answers from a list of (status, body, headers)."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        status, body, headers = self.answers.pop(0) if self.answers else (200, [], {})
        return httpx.Response(status, json=body, headers=headers)

    def params(self, i=-1):
        return {k: v[0] for k, v in parse_qs(urlsplit(str(self.requests[i].url)).query).items()}


def database(api, key="sb_secret_test"):
    return SupabaseDatabase(URL, key, client=httpx.Client(transport=httpx.MockTransport(api)))


# ---------------------------------------------------------------------------
# The database
# ---------------------------------------------------------------------------

def test_the_secret_key_goes_in_the_right_header():
    api = FakeDataApi((200, [], {}), (200, [], {}))
    database(api).get_report("a" * 32)
    assert api.requests[0].headers["apikey"] == "sb_secret_test"
    assert "authorization" not in api.requests[0].headers  # the new keys aren't tokens
    database(api, key="eyJold").get_report("a" * 32)
    assert api.requests[1].headers["authorization"] == "Bearer eyJold"  # the older service_role key is


def test_reading_a_report():
    api = FakeDataApi((200, [REPORT], {}))
    report = database(api).get_report("a" * 32)
    assert report.owner_id == "u1" and report.status == "queued"
    assert str(api.requests[0].url).startswith(f"{URL}/rest/v1/reports?")
    assert api.params() == {"select": "*", "id": f"eq.{'a' * 32}"}


def test_counting_reports_uses_the_counted_header_not_the_rows():
    api = FakeDataApi((200, [{"id": "x"}], {"content-range": "0-0/7"}), (200, [], {"content-range": "*/0"}))
    db = database(api)
    assert db.count_reports("u1", SINCE) == 7
    assert api.requests[0].headers["prefer"] == "count=exact"
    # A report moved here from a guest counts for that guest; one moved away from this guest still counts here
    assert api.params(0) == {"select": "id", "limit": "1", "or": "(and(owner_id.eq.u1,moved_from.is.null),moved_from.eq.u1)",
                             "created_at": "gte.2026-11-01T00:00:00+00:00", "refunded": "is.false", "is_example": "is.false"}
    assert db.count_refunds("u1", SINCE) == 0


def test_an_accounts_count_can_leave_out_reports_made_as_a_guest():
    api = FakeDataApi((200, [], {"content-range": "*/2"}))
    assert database(api).count_reports("u1", SINCE, guest_reports=False) == 2
    assert api.params(0)["made_as_guest"] == "is.false"


def test_moving_a_guests_reports_changes_only_their_live_ones():
    api = FakeDataApi((200, [], {"content-range": "*/1"}))
    assert database(api).move_guest_reports("g1", "u1", SINCE) == 1
    request = api.requests[0]
    assert request.method == "PATCH" and request.headers["prefer"] == "return=minimal,count=exact"
    assert api.params() == {"owner_id": "eq.g1", "deleted_at": "is.null", "is_example": "is.false",
                            "or": "(expires_at.is.null,expires_at.gt.2026-11-01T00:00:00+00:00)"}
    assert json.loads(request.content) == {"owner_id": "u1", "moved_from": "g1", "expires_at": None}


def test_spend_adds_every_reports_cost():
    api = FakeDataApi((200, [{"cost_usd": 0.136}, {"cost_usd": "0.209"}], {}))
    assert database(api).spend_since(SINCE) == pytest.approx(0.345)


def test_a_username_matches_only_itself_ignoring_capitals():
    api = FakeDataApi((200, [{"id": "u1"}], {}), (200, [{"id": "u1"}], {}))
    db = database(api)
    assert db.username_taken("Priya_S") is True
    assert api.params(0)["username"] == "ilike.Priya\\_S"  # "_" would otherwise match any letter
    assert db.username_taken("Priya_S", by_someone_else_than="u1") is False


def test_saving_a_taken_username_is_refused():
    taken = Profile(id="u2", first_name="P", last_name="S", username="priya", created_at=SINCE)
    with pytest.raises(UsernameTaken):
        database(FakeDataApi((200, [{"id": "u1"}], {}))).save_profile(taken)
    # Two people at the same moment: the database's unique index has the last word
    race = FakeDataApi((200, [], {}), (409, {"code": "23505", "message": "duplicate key"}, {}))
    with pytest.raises(UsernameTaken):
        database(race).save_profile(taken)


def test_updating_a_report_sends_only_the_changes():
    finished = {**REPORT, "status": "done", "cost_usd": 0.14}
    api = FakeDataApi((200, [REPORT], {}), (200, [finished], {}))
    updated = database(api).update_report("a" * 32, status="done", cost_usd=0.14)
    assert updated.status == "done"
    assert api.requests[1].method == "PATCH"
    assert json.loads(api.requests[1].content) == {"status": "done", "cost_usd": 0.14}


def test_updating_a_missing_report_or_a_bad_value():
    with pytest.raises(ReportNotFound):
        database(FakeDataApi((200, [], {}))).update_report("b" * 32, status="done")
    api = FakeDataApi((200, [REPORT], {}))
    with pytest.raises(Exception):
        database(api).update_report("a" * 32, status="finished")  # not a status
    assert len(api.requests) == 1  # refused before anything was sent


def test_a_duplicate_report_and_other_errors():
    with pytest.raises(ValueError, match="already exists"):
        database(FakeDataApi((409, {"code": "23505"}, {}))).add_report(ReportRecord.model_validate(REPORT))
    with pytest.raises(SupabaseError, match="401") as error:
        database(FakeDataApi((401, {"message": "Invalid API key"}, {}))).get_report("a" * 32)
    assert "sb_secret" not in str(error.value)


def test_others_reports_stay_hidden_from_a_user():
    db = database(FakeDataApi((200, [REPORT], {}), (200, [REPORT], {}), (200, [{**REPORT, "is_example": True, "owner_id": None}], {})))
    assert db.report_for_user("a" * 32, "u1") is not None
    assert db.report_for_user("a" * 32, "u2") is None
    assert db.report_for_user("a" * 32, None) is not None  # an example report


def test_network_events():
    api = FakeDataApi((201, None, {}), (200, [], {"content-range": "*/2"}), (204, None, {"content-range": "*/5"}))
    db = database(api)
    with pytest.raises(ValueError):
        db.add_network_event("203.0.113.7", "signup")  # a raw address is never stored
    db.add_network_event("f" * 64, "signup")
    assert json.loads(api.requests[0].content) == {"network": "f" * 64, "kind": "signup"}
    assert db.count_network_events("f" * 64, "signup", SINCE) == 2
    assert db.delete_network_events_before(SINCE) == 5
    assert api.requests[2].method == "DELETE" and api.params(2) == {"created_at": "lt.2026-11-01T00:00:00+00:00"}


def test_site_settings():
    api = FakeDataApi((200, [{"id": 1, "monthly_budget_usd": 15, "warning_at_usd": 12, "warning_sent_for": None}], {}))
    assert database(api).get_settings().monthly_budget_usd == 15


# ---------------------------------------------------------------------------
# Sign-in tokens
# ---------------------------------------------------------------------------

class KeyList:
    """Stands in for the project's published key list."""

    def __init__(self, private_key):
        self.key = jwt.PyJWK.from_dict({**json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key())),
                                        "alg": "ES256", "kid": "test-key"})

    def get_signing_key_from_jwt(self, token):
        if jwt.get_unverified_header(token).get("kid") != "test-key":
            raise jwt.PyJWKClientError("no such key")
        return self.key


PROJECT_KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())


def token(key=PROJECT_KEY, **changes):
    claims = {"sub": "user-1", "aud": "authenticated", "role": "authenticated", "iss": ISSUER,
              "exp": int(time.time()) + 3600, "is_anonymous": False, **changes}
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, key, algorithm="ES256", headers={"kid": "test-key"})


def checker(service=None):
    http = httpx.Client(transport=httpx.MockTransport(service or FakeDataApi()))
    return SupabaseAuthenticator(URL, "sb_publishable_test", http=http, keys=KeyList(PROJECT_KEY))


def test_a_signed_in_user_and_a_guest():
    assert checker().identify(token()) == Identity("user-1", False)
    assert checker().identify(token(sub="anon-1", is_anonymous=True)) == Identity("anon-1", True)


def test_a_new_token_is_accepted_when_our_clock_is_a_little_behind():
    issued = int(time.time()) + 3  # Supabase's clock is 3 seconds ahead of ours
    assert checker().identify(token(iat=issued, nbf=issued)) == Identity("user-1", False)


@pytest.mark.parametrize("bad", [
    token(exp=int(time.time()) - 600),           # expired (well past the clock allowance)
    token(aud="somewhere-else"),                 # for another service
    token(iss="https://other.supabase.co/auth/v1"),  # from another project
    token(role="service_role"),                  # the server's own role, never a person
    token(key=OTHER_KEY),                        # signed by someone else
    token(sub=None),                             # no user
    "not-a-token",
    jwt.encode({"sub": "user-1"}, None, algorithm="none"),  # unsigned
])
def test_a_bad_token_is_refused(bad):
    assert checker().identify(bad) is None


def test_older_shared_secret_tokens_are_checked_with_supabase():
    old = jwt.encode({"sub": "user-1", "aud": "authenticated"}, "shared-secret", algorithm="HS256")
    service = FakeDataApi((200, {"id": "user-1", "role": "authenticated", "is_anonymous": True}, {}), (401, {}, {}))
    auth = checker(service)
    assert auth.identify(old) == Identity("user-1", True)
    assert service.requests[0].headers["authorization"] == f"Bearer {old}"
    assert str(service.requests[0].url) == f"{ISSUER}/user"
    assert auth.identify(old) is None  # Supabase said no


# ---------------------------------------------------------------------------
# Setup from the settings
# ---------------------------------------------------------------------------

def test_setup_from_the_settings():
    assert accounts_from_config("", "", "") is None  # open mode
    with pytest.raises(RuntimeError, match="set SUPABASE_SECRET_KEY too"):
        accounts_from_config(URL, "sb_publishable_x", "")
    accounts = accounts_from_config(URL, "sb_publishable_x", "sb_secret_x")
    assert type(accounts.db).__name__ == "SupabaseDatabase" and type(accounts.auth).__name__ == "SupabaseAuthenticator"
