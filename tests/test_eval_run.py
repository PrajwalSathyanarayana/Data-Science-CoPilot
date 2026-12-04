"""Tests for eval/run.py that never start an analysis: the list of uploads and the guard on paid runs."""

from eval import run as R


def test_a_full_run_is_25_files_10_fault_copies_and_10_repeats():
    items = R.uploads()
    groups = [u.group for u in items]
    assert (groups.count("clean"), groups.count("fault"), groups.count("repeat")) == (25, 10, 10)
    assert len({u.name for u in items}) == 45


def test_each_repeated_file_runs_three_times_in_all():
    names = [u.name for u in R.uploads()]
    for slug in R.REPEATED:
        assert [n for n in names if n.split("#")[0] == slug] == [slug, f"{slug}#2", f"{slug}#3"]


def test_only_the_oversized_file_expects_a_refusal():
    assert [u.name for u in R.uploads() if u.expect != "analysed"] == ["household-power"]


def test_only_picks_names_and_their_repeats():
    assert [u.name for u in R.uploads({"iris", "fault-08-bike-dates"})] == ["iris", "fault-08-bike-dates"]
    assert [u.name for u in R.uploads({"titanic"})] == ["titanic", "titanic#2", "titanic#3"]


def test_uploads_are_sent_without_a_target_or_settings():
    assert R.UPLOAD_SETTINGS == "{}"


def test_a_live_run_without_confirm_stops_before_any_analysis(capsys, tmp_path, monkeypatch):
    data = tmp_path / "iris.csv"
    data.write_text("a\n1\n")
    monkeypatch.setattr(R, "uploads", lambda only=None: [R.Upload("iris", "clean", data, "analysed")])
    monkeypatch.setattr(R, "RUNS_DIR", tmp_path / "runs")
    assert R.main(["--live"]) == 1
    assert "Add --confirm to run it" in capsys.readouterr().out
    assert not (tmp_path / "runs").exists()  # no run folder was started
