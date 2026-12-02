"""Tests for scripts/generate_example_data.py: each sample dataset keeps the traits its home page card promises."""
import pandas as pd

from backend.utils.file_handler import load_file
from scripts.generate_example_data import city_energy_daily, customer_usage, hospital_readmissions, online_orders


def test_the_same_data_every_time():
    assert online_orders().equals(online_orders())
    assert customer_usage().equals(customer_usage())


def test_hospital_readmission_is_rare_and_stays_are_long_tailed():
    df = hospital_readmissions()
    assert df.shape == (2000, 12)
    share = (df["readmitted_30d"] == "yes").mean()
    assert 0.05 < share < 0.10  # rare: the "Rare outcome" card appears
    assert df["length_of_stay_days"].skew() > 1.5
    assert pd.api.types.is_datetime64_any_dtype(df["admitted_on"])  # real dates in the Excel file


def test_order_value_has_straight_curved_and_outlier_driven_links():
    df = online_orders()
    assert df.shape == (5000, 12)  # over 2,000 rows, so scatter plots show a sample
    value = df["order_value"]
    assert df["items"].corr(value) > 0.9  # straight line
    tickets = df["support_tickets"]
    assert tickets.corr(value) > 0.6 and tickets.corr(value, method="spearman") < 0.15  # only the bulk orders
    session = df["session_minutes"]
    assert session.corr(value, method="spearman") > session.corr(value) + 0.15  # a curve, not a line


def test_energy_has_day_first_dates_sensor_gaps_and_a_heatwave():
    df = city_energy_daily()
    assert df.shape == (730, 8)
    assert df["date"].iloc[12] == "13/01/2023"  # day first
    assert df["energy_mwh"].isna().sum() == 21
    dates = pd.to_datetime(df["date"], format="%d/%m/%Y")
    heatwave = (dates >= "2024-07-15") & (dates <= "2024-07-22")
    assert df.loc[heatwave, "avg_temp_c"].min() > 37
    assert df.loc[heatwave, "energy_mwh"].mean() > 1.5 * df["energy_mwh"].median()


def test_customers_have_placeholders_and_a_mostly_empty_column():
    df = customer_usage()
    assert df.shape == (3000, 14)
    assert (df["nps_score"] == "?").sum() > 100 and (df["avg_session_min"] == "?").sum() > 50
    assert df["referral_code"].isna().mean() > 0.9
    # Strata reads the '?' as missing, so the columns stay numbers
    loaded = load_file(df.to_csv(index=False).encode(), "customer_usage.csv")
    assert set(loaded.placeholders_read_as_missing) == {"nps_score", "avg_session_min"}
