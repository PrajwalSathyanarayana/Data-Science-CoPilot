"""Utility — builds the account system from the settings: Supabase when it is configured, otherwise none (open mode).

Kept apart from the app factory so tests build their own fake accounts, and nothing here runs a network call:
the database and the key list are only reached when a request needs them.
"""
from typing import Optional

from ..config import SUPABASE_PUBLISHABLE_KEY, SUPABASE_SECRET_KEY, SUPABASE_URL
from ..db.supabase import SupabaseDatabase
from .accounts import Accounts
from .report_files import ReportFiles, SupabaseFiles
from .report_store import ReportStore
from .supabase_auth import SupabaseAuthenticator

SETTING_NAMES = ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_SECRET_KEY")


def accounts_from_config(url: str = SUPABASE_URL, publishable_key: str = SUPABASE_PUBLISHABLE_KEY,
                         secret_key: str = SUPABASE_SECRET_KEY) -> Optional[Accounts]:
    values = (url, publishable_key, secret_key)
    if not any(values):
        return None
    missing = [name for name, value in zip(SETTING_NAMES, values) if not value]
    if missing:
        # Half a setup would otherwise quietly run open: say what's missing instead
        raise RuntimeError(f"Supabase is partly configured: set {', '.join(missing)} too, or none of them")
    return Accounts(db=SupabaseDatabase(url, secret_key), auth=SupabaseAuthenticator(url, publishable_key))


def files_from_config(url: str = SUPABASE_URL, secret_key: str = SUPABASE_SECRET_KEY,
                      store: Optional[ReportStore] = None) -> Optional[ReportFiles]:
    """Supabase Storage when Supabase is configured (accounts_from_config checks all three settings), else None."""
    if not (url and secret_key):
        return None
    return SupabaseFiles(url, secret_key, store or ReportStore())
