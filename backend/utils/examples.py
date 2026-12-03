"""Utility — the four sample reports on made-up data, shown to everyone on the home page.

Each is a real Strata run on one of the files in samples/, made once by scripts/make_examples.py and committed in
examples/<slug>/: report.json (what the report page shows), report.pdf, notebook.ipynb and meta.json (its name and
when it ran). They are fixed files, so they work the same in development, in CI and on the live site, with no
database and no sign-in, and they never expire.
"""
import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..config import EXAMPLES_DIR, SAMPLE_DATA_DIR

# The files a sample can be downloaded as, and the ones it is made of
EXAMPLE_DOWNLOADS = ["report.pdf", "notebook.ipynb"]
EXAMPLE_PARTS = ["report.json", "meta.json", *EXAMPLE_DOWNLOADS]


@dataclass(frozen=True)
class Example:
    slug: str  # its address on the site: /samples/<slug>
    file: str  # the made-up data, in samples/
    config: Dict[str, Any] = field(default_factory=dict)  # the upload settings, as a person would choose them


# Each answers the question on its home-page card. Three set the column to predict; customer usage leaves it to
# Strata, to show its suggestion
EXAMPLES: List[Example] = [
    Example("hospital-readmissions", "hospital_readmissions.xlsx", {"target_column": "readmitted_30d"}),
    Example("online-orders", "online_orders.csv", {"target_column": "order_value"}),
    Example("city-energy-daily", "city_energy_daily.csv", {"target_column": "energy_mwh", "date_dayfirst": True}),
    Example("customer-usage", "customer_usage.csv", {}),  # no column chosen: Strata suggests one (monthly spend)
]
BY_SLUG = {example.slug: example for example in EXAMPLES}


def example_folder(slug: str, root: Optional[str] = None) -> Optional[str]:
    """The folder of a known sample, or None. Only slugs on the list are ever turned into paths."""
    if slug not in BY_SLUG:
        return None
    return os.path.join(root or EXAMPLES_DIR, slug)


def load_example(slug: str, root: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The sample's page data in the same shape as a finished report's status, or None if it isn't made yet."""
    folder = example_folder(slug, root)
    if folder is None:
        return None
    try:
        with open(os.path.join(folder, "meta.json"), encoding="utf-8") as handle:
            meta = json.load(handle)
        with open(os.path.join(folder, "report.json"), encoding="utf-8") as handle:
            result = json.load(handle)
    except (OSError, ValueError):
        return None
    downloads = {name: f"/api/examples/{slug}/{name}" for name in EXAMPLE_DOWNLOADS
                 if os.path.isfile(os.path.join(folder, name))}
    return {
        "report_id": meta["report_id"], "status": "done", "step": "done", "dataset_name": meta["dataset_name"],
        "created_at": meta["created_at"], "finished_at": meta.get("finished_at"), "error": None, "expires_at": None,
        "result": result, "downloads": downloads,
    }


def example_data(slug: str, root: Optional[str] = None) -> Optional[str]:
    """The path of a sample's made-up data file, or None. The name comes from our own list, never the address."""
    example = BY_SLUG.get(slug)
    if example is None:
        return None
    path = os.path.join(root or SAMPLE_DATA_DIR, example.file)
    return path if os.path.isfile(path) else None


def example_file(slug: str, filename: str, root: Optional[str] = None) -> Optional[str]:
    """The path of one downloadable file of a sample, or None. Both names must be on our lists, and the final path
    must stay inside the sample's folder."""
    folder = example_folder(slug, root)
    if folder is None or filename not in EXAMPLE_DOWNLOADS:
        return None
    path = os.path.realpath(os.path.join(folder, filename))
    if not path.startswith(os.path.realpath(folder) + os.sep) or not os.path.isfile(path):
        return None
    return path
