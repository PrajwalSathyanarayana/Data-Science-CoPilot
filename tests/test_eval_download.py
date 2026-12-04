"""Tests for eval/download.py and the benchmark list in eval/datasets.yaml. No internet: zips are built here."""

import io
import zipfile

import pytest

from eval import download as dl


def make_zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


# --- The benchmark list itself ---


def test_the_benchmark_has_25_datasets_12_of_them_compared():
    datasets = dl.load_manifest()
    assert len(datasets) == 25
    assert sum(d["comparison"] for d in datasets) == 12


def test_every_dataset_is_cc_by_4_or_cc0_and_has_its_checksums():
    for d in dl.load_manifest():
        assert d["licence"] in {"CC-BY-4.0", "CC0-1.0"}, d["slug"]
        assert len(d["file_sha256"]) == 64, d["slug"]
        if d["source"] != "manual":
            assert len(d["sha256"]) == 64, d["slug"]


def test_targets_and_problem_types_agree():
    for d in dl.load_manifest():
        if d["target"]:
            assert d["problem"] in {"classification", "regression"}, d["slug"]
        else:
            assert d["problem"] in {None, "clustering"}, d["slug"]


def test_only_the_oversized_file_is_expected_to_be_refused():
    refused = [d["slug"] for d in dl.load_manifest() if d.get("expect") == "refused_too_large"]
    assert refused == ["household-power"]


def test_every_saved_file_is_a_type_strata_accepts():
    # Otherwise a dataset is refused for its file type and never tests what it was picked for
    from backend.config import ALLOWED_FILE_TYPE

    for d in dl.load_manifest():
        extension = dl.saved_path(d).suffix.lstrip(".").lower()
        assert extension in ALLOWED_FILE_TYPE, f"{d['slug']}: .{extension}"


def test_files_sit_directly_in_the_data_folder(tmp_path):
    for d in dl.load_manifest():
        assert dl.saved_path(d, tmp_path).parent == tmp_path


def test_a_licence_outside_the_rule_is_refused(tmp_path):
    bad = tmp_path / "datasets.yaml"
    bad.write_text(
        "datasets:\n  - {slug: x, name: X, source: manual, page: p, licence: CC-BY-NC-4.0, file: x.csv}\n",
        encoding="utf-8",
    )
    with pytest.raises(dl.DatasetError, match="licence"):
        dl.load_manifest(bad)


# --- The small pieces ---


def test_a_changed_file_is_refused():
    with pytest.raises(dl.DatasetError, match="does not match"):
        dl.check_sha256(b"new contents", dl.sha256_of(b"old contents"), "data.csv")


def test_a_file_is_read_from_a_zip_inside_a_zip():
    inner = make_zip({"bank-full.csv": b"age;y\n30;no\n"})
    outer = make_zip({"bank.zip": inner, "readme.txt": b"hello"})
    assert dl.read_from_zip(outer, "bank.zip>bank-full.csv") == b"age;y\n30;no\n"


def test_a_missing_file_in_the_zip_is_a_clear_error():
    with pytest.raises(dl.DatasetError, match="not in the downloaded zip"):
        dl.read_from_zip(make_zip({"a.csv": b"x"}), "b.csv")


def test_a_header_is_added_and_every_data_byte_is_kept():
    data = b"39, State-gov, ?\n50, Private, 13\n"
    assert dl.add_header(data, ["age", "workclass", "hours"]) == b"age,workclass,hours\n" + data
    assert dl.add_header(b"ham\thi\n", ["label", "message"], "\t") == b"label\tmessage\nham\thi\n"


def test_header_names_come_from_the_names_file():
    names = "intro\n@attribute state numeric\n@attribute communityname string\n@attribute ViolentCrimesPerPop numeric\n"
    assert dl.header_from_names(names) == ["state", "communityname", "ViolentCrimesPerPop"]


# --- Preparing a file ---


def uci_entry(archive: bytes, finished: bytes) -> dict:
    return {
        "slug": "tiny",
        "source": "uci",
        "uci_id": 1,
        "page": "https://archive.ics.uci.edu/dataset/1/tiny",
        "file": "tiny.data",
        "save_as": "tiny.csv",
        "header": ["a", "b"],
        "sha256": dl.sha256_of(archive),
        "file_sha256": dl.sha256_of(finished),
    }


def test_prepare_downloads_checks_and_saves_only_the_data_file(tmp_path, monkeypatch):
    archive = make_zip({"tiny.data": b"1,2\n", "tiny.names": b"notes"})
    entry = uci_entry(archive, b"a,b\n1,2\n")
    monkeypatch.setattr(dl, "fetch", lambda url: archive)

    path = dl.prepare(entry, data_dir=tmp_path)

    assert path.read_bytes() == b"a,b\n1,2\n"
    assert [p.name for p in tmp_path.iterdir()] == ["tiny.csv"]


def test_prepare_refuses_a_download_that_changed_at_its_source(tmp_path, monkeypatch):
    archive = make_zip({"tiny.data": b"1,2\n"})
    entry = uci_entry(archive, b"a,b\n1,2\n")
    monkeypatch.setattr(dl, "fetch", lambda url: make_zip({"tiny.data": b"9,9\n"}))

    with pytest.raises(dl.DatasetError, match="does not match"):
        dl.prepare(entry, data_dir=tmp_path)
    assert not any(tmp_path.iterdir())


def test_check_mode_never_downloads(tmp_path, monkeypatch):
    entry = uci_entry(b"zip", b"data")
    monkeypatch.setattr(dl, "fetch", lambda url: pytest.fail("check mode must not download"))
    with pytest.raises(dl.DatasetError, match="not downloaded yet"):
        dl.prepare(entry, offline=True, data_dir=tmp_path)


def test_a_missing_manual_download_says_where_to_put_it(tmp_path):
    entry = {"slug": "titanic", "source": "manual", "file": "Titanic-Dataset.csv",
             "manual": "Save it as eval/data/Titanic-Dataset.csv"}
    with pytest.raises(dl.DatasetError, match="eval/data/Titanic-Dataset.csv"):
        dl.prepare(entry, data_dir=tmp_path)


def test_every_quirk_is_plain_text():
    # A colon or comma inside an unquoted list item quietly turns it into something else in YAML
    for d in dl.load_manifest():
        assert all(isinstance(q, str) for q in d["quirks"]), d["slug"]
