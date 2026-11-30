"""Checks the connection to the real Supabase project in .env: sign-in tokens, tables, file storage, access rules.

Free (Supabase's free tier; no AI calls). It signs in once as a guest, works with one test report (its row and
small stand-in files), one network record, checks what that guest can and can't see, then deletes everything it
made, including the guest.
No key is printed.

Run from the project root:
    python -m scripts.check_supabase
"""
import hashlib
import json
import os
import sys
import tempfile
from datetime import timedelta

import httpx2 as httpx
import jwt

from backend.config import SUPABASE_PUBLISHABLE_KEY, SUPABASE_SECRET_KEY, SUPABASE_URL
from backend.db import ReportRecord
from backend.utils.accounts_setup import accounts_from_config, files_from_config
from backend.utils.report_store import ReportStore, new_report_id, utc_now
from scripts.smoke.common import SmokeRunner


def main() -> None:
    accounts = accounts_from_config()
    if accounts is None:
        sys.exit("Supabase isn't set up in .env (SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, SUPABASE_SECRET_KEY)")
    runner = SmokeRunner("Supabase: sign-in, tables and access rules on the real project")
    url = SUPABASE_URL.rstrip("/")
    http = httpx.Client(timeout=15)
    server = {"apikey": SUPABASE_SECRET_KEY}
    if SUPABASE_SECRET_KEY.startswith("eyJ"):
        server["Authorization"] = f"Bearer {SUPABASE_SECRET_KEY}"
    db, now = accounts.db, utc_now()
    report_id, network = new_report_id(), hashlib.sha256(b"strata-check " + now.isoformat().encode()).hexdigest()
    guest_id = None

    try:
        runner.section("Guest sign-in")
        signed_in = http.post(f"{url}/auth/v1/signup", headers={"apikey": SUPABASE_PUBLISHABLE_KEY}, json={})
        runner.check("anonymous sign-in allowed", 200, signed_in.status_code)
        if signed_in.status_code != 200:
            print("  Turn on 'Allow anonymous sign-ins' (Authentication > Sign In / Providers), then run again.")
            return
        token = signed_in.json()["access_token"]
        guest_id = signed_in.json()["user"]["id"]
        print(f"  token signing: {jwt.get_unverified_header(token).get('alg')}")
        identity = accounts.auth.identify(token)
        runner.check("the server recognises the guest", (guest_id, True),
                     (identity.user_id, identity.is_guest) if identity else None)
        runner.check("a changed token is refused", None, accounts.auth.identify(token[:-4] + "AAAA"))

        runner.section("Tables (as the server)")
        settings = db.get_settings()
        runner.check("budget and warning level", (15.0, 12.0), (settings.monthly_budget_usd, settings.warning_at_usd))
        db.add_report(ReportRecord(id=report_id, owner_id=guest_id, dataset_name="check.csv", status="queued", created_at=now))
        db.update_report(report_id, status="done", cost_usd=0.01, finished_at=now)
        runner.check("report saved and updated", ("done", 0.01), (db.get_report(report_id).status, db.get_report(report_id).cost_usd))
        runner.check("counted for its owner", 1, db.count_reports(guest_id, now - timedelta(minutes=5)))
        runner.check("listed for its owner", [report_id], [r.id for r in db.reports_of(guest_id)])
        runner.check("in this month's spend", True, db.spend_since(now - timedelta(minutes=5)) >= 0.01)
        db.add_network_event(network, "guest_report")
        runner.check("network record counted", 1, db.count_network_events(network, "guest_report", now - timedelta(minutes=5)))

        runner.section("File storage (as the server)")
        store = ReportStore(tempfile.mkdtemp())
        files = files_from_config(store=store)
        os.makedirs(store.folder(report_id))
        for name in ("report.json", "report.pdf", "notebook.ipynb", "analysis.json"):
            with open(os.path.join(store.folder(report_id), name), "w", encoding="utf-8") as handle:
                json.dump({"check": name}, handle)
        files.publish(report_id)
        runner.check("page read back", {"check": "report.json"}, files.public_report(report_id))
        runner.check("full results read back", {"check": "analysis.json"}, files.analysis(report_id))
        links = files.download_links(report_id)
        runner.check("links only for the downloads", ["notebook.ipynb", "report.pdf"], sorted(links))
        fetched = http.get(links.get("report.pdf", url))
        runner.check("a download link works without signing in", (200, {"check": "report.pdf"}),
                     (fetched.status_code, fetched.json() if fetched.status_code == 200 else None))

        runner.section("Access rules (as the guest)")
        guest = {"apikey": SUPABASE_PUBLISHABLE_KEY, "Authorization": f"Bearer {token}"}
        rest = f"{url}/rest/v1"
        own = http.get(f"{rest}/reports", params={"select": "id"}, headers=guest)
        runner.check("sees their own report", [report_id], [row["id"] for row in own.json()])
        runner.check("can't see the budget", [], http.get(f"{rest}/site_settings", params={"select": "*"}, headers=guest).json())
        runner.check("can't see network records", [], http.get(f"{rest}/network_events", params={"select": "id"}, headers=guest).json())
        forged = http.post(f"{rest}/reports", headers=guest, json={"id": new_report_id(), "owner_id": guest_id,
                                                                     "dataset_name": "x.csv", "status": "done"})
        runner.check("can't add a report", True, forged.status_code in (401, 403))
        edited = http.patch(f"{rest}/reports", params={"id": f"eq.{report_id}"}, json={"refunded": True},
                            headers={**guest, "Prefer": "return=representation"})
        runner.check("can't refund their own report", (False, []),
                     (db.get_report(report_id).refunded, edited.json() if edited.status_code < 400 else []))
        storage = f"{url}/storage/v1/object"
        for label, path in (("can't open their PDF without a link", f"{report_id}/report.pdf"),
                            ("can't open the full results", f"internal/{report_id}/analysis.json")):
            runner.check(label, False, http.get(f"{storage}/authenticated/reports/{path}", headers=guest).status_code == 200)
        signed = http.post(f"{storage}/sign/reports/internal/{report_id}/analysis.json", json={"expiresIn": 60}, headers=guest)
        runner.check("can't make a link to the full results", False, signed.status_code == 200)
    finally:
        # Clean up everything this check made: the files, the network record, the report, and the guest
        http.request("DELETE", f"{url}/storage/v1/object/reports", headers=server, json={"prefixes": [
            f"{report_id}/{name}" for name in ("report.json", "report.pdf", "notebook.ipynb")] + [f"internal/{report_id}/analysis.json"]})
        http.delete(f"{url}/rest/v1/network_events", params={"network": f"eq.{network}"}, headers=server)
        http.delete(f"{url}/rest/v1/reports", params={"id": f"eq.{report_id}"}, headers=server)
        if guest_id:
            gone = http.delete(f"{url}/auth/v1/admin/users/{guest_id}", headers=server)
            print(f"\n  cleaned up (guest removed: {'yes' if gone.status_code in (200, 204) else gone.status_code})")
    runner.finish()


if __name__ == "__main__":
    main()
