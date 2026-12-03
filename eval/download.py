"""Fetch the benchmark's datasets into eval/data/, exactly as listed in eval/datasets.yaml.

Run from the project root:
    python -m eval.download            download what is missing, then check every file
    python -m eval.download --check    check only: download nothing

eval/data/ holds only the finished data files, side by side (no zips, no folders). Each download is read in
memory and checked against its sha256 in datasets.yaml, so a file that changed at its source is refused
instead of quietly giving different results; only the one listed file is taken out of a zip, and it is saved
under a name chosen here, never one taken from the zip. Each finished file is checked too (file_sha256), so
--check works without the internet. Titanic is the one manual download: the script says where to put it.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

import yaml

EVAL_DIR = Path(__file__).resolve().parent
MANIFEST_PATH = EVAL_DIR / "datasets.yaml"
DATA_DIR = EVAL_DIR / "data"

ALLOWED_LICENCES = {"CC-BY-4.0", "CC0-1.0"}
UCI_DOWNLOAD = "https://archive.ics.uci.edu/static/public/{uci_id}/{name}.zip"
TIMEOUT_SECONDS = 120


class DatasetError(Exception):
    """A dataset could not be fetched or did not match what datasets.yaml promises."""


# --- Reading the list ---


def load_manifest(path: Path = MANIFEST_PATH) -> list[dict]:
    """Read datasets.yaml and check the fields every entry needs."""
    datasets = yaml.safe_load(path.read_text(encoding="utf-8"))["datasets"]
    slugs = set()
    for d in datasets:
        for field in ("slug", "name", "source", "page", "licence", "file"):
            if not d.get(field):
                raise DatasetError(f"{d.get('slug', '?')}: missing '{field}' in datasets.yaml")
        if d["licence"] not in ALLOWED_LICENCES:
            raise DatasetError(f"{d['slug']}: licence {d['licence']} is not CC BY 4.0 or CC0")
        if d["source"] != "manual" and not d.get("sha256"):
            raise DatasetError(f"{d['slug']}: downloaded datasets need a sha256")
        if not re.fullmatch(r"[a-z0-9-]+", d["slug"]) or d["slug"] in slugs:
            raise DatasetError(f"{d['slug']}: slugs must be unique, lower-case letters, digits and dashes")
        slugs.add(d["slug"])
    names = [saved_path(d).name.lower() for d in datasets]
    if len(set(names)) != len(names):
        raise DatasetError("two datasets would be saved under the same file name")
    return datasets


def saved_path(dataset: dict, data_dir: Path = DATA_DIR) -> Path:
    """Where the ready-to-upload file lives: directly in eval/data/."""
    name = dataset.get("save_as") or Path(dataset["file"].split(">")[-1]).name
    return data_dir / name


# --- Small pieces, each tested on its own ---


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_sha256(data: bytes, expected: str, what: str) -> None:
    actual = sha256_of(data)
    if actual != expected:
        raise DatasetError(f"{what}: checksum {actual[:12]}... does not match datasets.yaml ({expected[:12]}...)")


def read_from_zip(zip_bytes: bytes, file_spec: str) -> bytes:
    """Read one file out of a zip; 'outer.zip>inner.csv' steps into a zip inside the zip."""
    archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
    *outer, inner = file_spec.split(">")
    for step in outer:
        archive = zipfile.ZipFile(io.BytesIO(archive.read(step)))
    try:
        return archive.read(inner)
    except KeyError:
        raise DatasetError(f"'{inner}' is not in the downloaded zip") from None


def header_from_names(names_text: str) -> list[str]:
    """Column names from a UCI .names file's '@attribute <name> <type>' lines."""
    return re.findall(r"^@attribute\s+(\S+)\s+", names_text, flags=re.MULTILINE)


def add_header(data: bytes, columns: list[str], separator: str = ",") -> bytes:
    """Put a header line in front of a file that ships without one; every data byte is kept as it was."""
    if any(separator in c for c in columns):
        raise DatasetError("a column name contains the separator")
    return (separator.join(columns) + "\n").encode("utf-8") + data


# --- Fetching ---


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "strata-eval-download"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read()


def build(dataset: dict) -> bytes:
    """Download the dataset and return the finished file's bytes (nothing is written here)."""
    if dataset["source"] == "url":
        data = fetch(dataset["url"])
        check_sha256(data, dataset["sha256"], "download")
        return data
    if dataset["source"] != "uci":
        raise DatasetError(f"unknown source '{dataset['source']}'")
    name = dataset["page"].rstrip("/").split("/")[-1]
    archive = fetch(UCI_DOWNLOAD.format(uci_id=dataset["uci_id"], name=name))
    check_sha256(archive, dataset["sha256"], "download")
    return finish(dataset, archive)


def finish(dataset: dict, archive: bytes) -> bytes:
    """Take the listed file out of the zip and add its header line when it ships without one."""
    data = read_from_zip(archive, dataset["file"])
    columns = dataset.get("header")
    if dataset.get("header_from"):
        columns = header_from_names(read_from_zip(archive, dataset["header_from"]).decode("latin-1"))
    if columns:
        data = add_header(data, columns, dataset.get("separator", ","))
    return data


def prepare(dataset: dict, offline: bool = False, data_dir: Path = DATA_DIR) -> Path:
    """Make eval/data/<file> ready to upload, and return its path."""
    target = saved_path(dataset, data_dir)
    expected = dataset.get("file_sha256")

    if target.exists():
        if expected:
            check_sha256(target.read_bytes(), expected, target.name)
        return target
    if dataset["source"] == "manual":
        raise DatasetError(f"missing. {dataset['manual']}")
    if offline:
        raise DatasetError("not downloaded yet (run without --check)")

    data = build(dataset)
    if expected:
        check_sha256(data, expected, target.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch the benchmark datasets into eval/data/.")
    parser.add_argument("--check", action="store_true", help="check the files only; download nothing")
    args = parser.parse_args(argv)

    datasets = load_manifest()
    problems = 0
    for d in datasets:
        try:
            path = prepare(d, offline=args.check)
            size_mb = path.stat().st_size / 1_048_576
            print(f"PASS  {d['slug']:<22} {size_mb:7.1f} MB  {path.name}")
        except (DatasetError, OSError, zipfile.BadZipFile) as error:
            problems += 1
            print(f"FAIL  {d['slug']:<22} {error}")
    print(f"\n{len(datasets) - problems} of {len(datasets)} datasets ready")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
