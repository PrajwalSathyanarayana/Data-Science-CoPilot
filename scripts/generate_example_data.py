"""Build the four made-up datasets behind the website's sample reports, in samples/.

Each one shows a different side of Strata (see the home page's sample cards):
- hospital_readmissions.xlsx  a rare yes/no outcome, a long-tailed length of stay, an Excel file
- online_orders.csv           predicting a number: straight-line, curved and outlier-driven links
- city_energy_daily.csv       day-first dates, trends and seasons, missing sensor days, a heatwave spike
- customer_usage.csv          no column to predict (groups instead), '?' placeholders, a mostly empty column

Every value comes from numpy's random generator with a fixed seed, so re-running gives identical files.
The data is invented: no real person, patient, shop or city. Run from the project root:
    python -m scripts.generate_example_data
"""
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.generate_sample_data import write_excel_if_changed

OUT_DIR = Path(__file__).resolve().parent.parent / "samples"


def _yes_no(flags: np.ndarray) -> np.ndarray:
    return np.where(flags, "yes", "no")


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-x))


def hospital_readmissions(n: int = 2000) -> pd.DataFrame:
    """Patients discharged in 2024. About 8% come back within 30 days; long stays, earlier admissions, no
    follow-up and discharge to a nursing facility make it more likely. Length of stay has a long right tail."""
    rng = np.random.default_rng(101)
    age = np.clip(rng.normal(62, 16, n).round(), 18, 97).astype(int)
    department = rng.choice(["General medicine", "Cardiology", "Orthopaedics", "Oncology", "Neurology"], n,
                            p=[0.34, 0.22, 0.18, 0.14, 0.12])
    stay = np.clip(np.round(rng.lognormal(1.35, 0.65, n)), 1, 75).astype(int)
    medications = np.clip(rng.poisson(4 + (age - 40) / 12, n), 0, 30)
    prior = rng.poisson(0.6 + (age > 70) * 0.6, n)
    diabetes = rng.random(n) < 0.18 + (age > 60) * 0.08
    discharge = rng.choice(["Home", "Home with care", "Nursing facility"], n, p=[0.68, 0.2, 0.12])
    follow_up = rng.random(n) < 0.72

    risk = (-4.6 + 0.09 * np.minimum(stay, 30) + 0.7 * prior + 1.2 * (~follow_up)
            + 0.9 * (discharge == "Nursing facility") + 0.4 * diabetes + 0.015 * (age - 60))
    readmitted = rng.random(n) < _sigmoid(risk)

    admitted = pd.Timestamp("2024-01-01") + pd.to_timedelta(rng.integers(0, 366, n), unit="D")
    order = np.argsort(admitted.values, kind="stable")
    frame = pd.DataFrame({
        "patient_id": [f"P{10000 + i}" for i in range(n)],
        "admitted_on": admitted,
        "age": age,
        "sex": rng.choice(["F", "M"], n),
        "department": department,
        "length_of_stay_days": stay,
        "num_medications": medications,
        "prior_admissions": prior,
        "has_diabetes": _yes_no(diabetes),
        "discharged_to": discharge,
        "follow_up_booked": _yes_no(follow_up),
        "readmitted_30d": _yes_no(readmitted),
    })
    frame = frame.iloc[order].reset_index(drop=True)
    frame["patient_id"] = [f"P{10000 + i}" for i in range(n)]
    return frame


def online_orders(n: int = 5000) -> pd.DataFrame:
    """A year of web-shop orders. order_value rises in a straight line with items, follows a curve with
    session_minutes (more browsing helps, then levels off) and a U-shape with customer_age, and is linked to
    support_tickets only through 15 bulk orders: an outlier-driven link."""
    rng = np.random.default_rng(202)
    items = 1 + rng.poisson(2.2, n)
    session = np.round(rng.gamma(2.2, 7, n), 1)
    age = np.clip(rng.normal(41, 13, n).round(), 18, 80).astype(int)
    discount = rng.choice([0, 5, 10, 15, 20, 30], n, p=[0.42, 0.18, 0.16, 0.1, 0.09, 0.05])
    tickets = rng.choice([0, 1, 2, 3], n, p=[0.72, 0.18, 0.07, 0.03])

    value = (12 + 17.5 * items + 38 * (1 - np.exp(-session / 14)) + 0.035 * (age - 41) ** 2
             - 0.6 * discount + rng.normal(0, 9, n))
    bulk = rng.choice(n, 15, replace=False)  # a few business buyers: huge orders, many support tickets
    items[bulk] = rng.integers(40, 70, 15)
    value[bulk] = 900 + 22 * items[bulk] + rng.normal(0, 60, 15)
    tickets[bulk] = rng.integers(12, 30, 15)

    dates = pd.Timestamp("2024-01-01") + pd.to_timedelta(np.sort(rng.integers(0, 366, n)), unit="D")
    return pd.DataFrame({
        "order_id": [f"ORD-{200000 + i}" for i in range(n)],
        "order_date": dates.strftime("%Y-%m-%d"),
        "region": rng.choice(["North", "South", "East", "West"], n, p=[0.3, 0.22, 0.26, 0.22]),
        "channel": rng.choice(["Website", "Mobile app", "Marketplace"], n, p=[0.5, 0.35, 0.15]),
        "customer_type": rng.choice(["New", "Returning"], n, p=[0.38, 0.62]),
        "customer_age": age,
        "items": items,
        "discount_pct": discount,
        "session_minutes": session,
        "support_tickets": tickets,
        "shipping_days": np.clip(rng.poisson(3, n) + 1, 1, 12),
        "order_value": np.round(np.maximum(value, 5), 2),
    })


def city_energy_daily(days: int = 730) -> pd.DataFrame:
    """Two years of a city's daily electricity use, dates written day-first (31/12/2024). Use follows the weather
    in a U-shape (heating in winter, cooling in summer), is lower at weekends and on holidays, grows about 3% a
    year, jumps during a July 2024 heatwave, and is missing on 21 days when the meter sensor was down."""
    rng = np.random.default_rng(303)
    dates = pd.date_range("2023-01-01", periods=days, freq="D")
    season = np.cos(2 * np.pi * (dates.dayofyear.values - 200) / 365.25)  # 1 in mid-July, -1 in mid-January
    temp = 12 + 11 * season + rng.normal(0, 2.6, days)
    heatwave = (dates >= "2024-07-15") & (dates <= "2024-07-22")
    temp[heatwave] = rng.uniform(37.5, 41.5, heatwave.sum())
    humidity = np.clip(68 - 12 * season + rng.normal(0, 7, days), 20, 100)
    solar = np.clip(8 + 5 * season + rng.normal(0, 2, days), 0, 15.5)
    weekend = dates.dayofweek.values >= 5
    holiday_days = {"2023-01-01", "2023-05-01", "2023-07-01", "2023-12-25", "2023-12-26",
                    "2024-01-01", "2024-05-01", "2024-07-01", "2024-12-25", "2024-12-26"}
    holiday = np.array([d.strftime("%Y-%m-%d") in holiday_days for d in dates])

    years = np.arange(days) / 365.25
    energy = ((5200 + 0.03 * 5200 * years + 9.5 * (temp - 17) ** 2) * np.where(weekend, 0.86, 1.0)
              * np.where(holiday, 0.8, 1.0) + rng.normal(0, 110, days))
    energy[heatwave] *= rng.uniform(1.18, 1.3, heatwave.sum())
    peak = energy / 24 * rng.uniform(1.32, 1.45, days)

    energy_text = np.round(energy, 1).astype(object)
    peak_text = np.round(peak, 1).astype(object)
    sensor_down = rng.choice(np.flatnonzero(~heatwave), 21, replace=False)  # blank in the file
    energy_text[sensor_down] = None
    peak_text[sensor_down] = None
    return pd.DataFrame({
        "date": dates.strftime("%d/%m/%Y"),
        "avg_temp_c": np.round(temp, 1),
        "humidity_pct": np.round(humidity).astype(int),
        "solar_hours": np.round(solar, 1),
        "day_type": np.where(weekend, "Weekend", "Weekday"),
        "public_holiday": _yes_no(holiday),
        "energy_mwh": energy_text,
        "peak_demand_mw": peak_text,
    })


def customer_usage(n: int = 3000) -> pd.DataFrame:
    """Customers of a made-up software product, from four kinds of user (busy teams, power users, casual users,
    dormant accounts) that the columns separate. Nothing here is an outcome to predict. nps_score and
    avg_session_min have '?' where the answer wasn't recorded; referral_code is blank for almost everyone."""
    rng = np.random.default_rng(404)
    kinds = rng.choice(4, n, p=[0.18, 0.22, 0.38, 0.22])
    # One row per kind: logins/month, session minutes, features used, storage GB, team size, spend
    centre = np.array([
        [62, 34, 14, 120, 18, 240],  # busy teams
        [48, 52, 11, 45, 1, 39],     # power users
        [12, 14, 4, 6, 1, 12],       # casual users
        [1, 5, 1, 1, 1, 0],          # dormant accounts
    ], dtype=float)
    spread = np.array([12, 9, 2.5, 30, 6, 60], dtype=float)
    values = centre[kinds] + rng.normal(0, 1, (n, 6)) * spread * np.array([[1, 1, 1, 1, 1, 1]])
    values = np.maximum(values, 0)
    plan = np.array(["Team", "Pro", "Basic", "Free"])[kinds]
    switch = rng.random(n) < 0.12  # some customers sit on a plan that doesn't match how they use it
    plan[switch] = rng.choice(["Free", "Basic", "Pro", "Team"], switch.sum())

    nps = np.clip(np.round(np.array([8, 9, 6, 4])[kinds] + rng.normal(0, 1.6, n)), 0, 10).astype(int).astype(object)
    nps[rng.random(n) < 0.07] = "?"
    session = np.round(values[:, 1], 1).astype(object)
    session[rng.random(n) < 0.04] = "?"
    referral = np.array([None] * n, dtype=object)
    referred = rng.random(n) < 0.06
    referral[referred] = [f"REF{code:05d}" for code in rng.integers(0, 99999, referred.sum())]
    return pd.DataFrame({
        "customer_id": [f"C{50000 + i}" for i in range(n)],
        "country": rng.choice(["Canada", "United States", "United Kingdom", "Germany", "India", "Australia"], n,
                              p=[0.2, 0.3, 0.14, 0.12, 0.14, 0.1]),
        "plan": plan,
        "months_as_customer": np.clip(rng.integers(1, 61, n) + (kinds == 0) * 10, 1, 72),
        "logins_per_month": np.round(values[:, 0]).astype(int),
        "avg_session_min": session,
        "features_used": np.clip(np.round(values[:, 2]), 0, 20).astype(int),
        "storage_gb": np.round(values[:, 3], 1),
        "team_size": np.maximum(np.round(values[:, 4]), 1).astype(int),
        "support_tickets_90d": rng.poisson(np.array([3, 1.5, 0.6, 0.1])[kinds]),
        "monthly_spend_usd": np.round(values[:, 5], 2),
        "nps_score": nps,
        "days_since_last_login": np.round(rng.exponential(np.array([2, 2, 9, 70])[kinds])).astype(int),
        "referral_code": referral,
    })


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    write_excel_if_changed(OUT_DIR / "hospital_readmissions.xlsx", {"patients": hospital_readmissions()})
    online_orders().to_csv(OUT_DIR / "online_orders.csv", index=False)
    city_energy_daily().to_csv(OUT_DIR / "city_energy_daily.csv", index=False)
    customer_usage().to_csv(OUT_DIR / "customer_usage.csv", index=False)
    for path in sorted(OUT_DIR.glob("*.*")):
        print(f"wrote {path.relative_to(OUT_DIR.parent)} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
