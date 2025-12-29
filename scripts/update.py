import csv
import os
import sqlite3
import sys
from datetime import datetime

import pandas as pd

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from services.ingest.adapters.worldbank import fetch_worldbank_series

DATA_DIR = "data"
CSV_PATH = os.path.join(DATA_DIR, "sample_metrics.csv")
DB_PATH = os.path.join(DATA_DIR, "metrics.db")
METRIC_ID = "YOUTH_UNEMPLOYMENT_PROXY"
DEPENDENCY_METRIC_ID = "DEPENDENCY_RATIO_PROXY"
SOURCE = "demo"


def ensure_data_dir() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)


def generate_sample_csv(path: str) -> None:
    rows = []
    rows.extend(_generate_youth_unemployment_rows())
    rows.extend(_generate_dependency_ratio_rows())

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["metric_id", "date", "value", "source"]
        )
        writer.writeheader()
        writer.writerows(rows)


def _add_months(dt: datetime, months: int) -> datetime:
    year = dt.year + (dt.month - 1 + months) // 12
    month = (dt.month - 1 + months) % 12 + 1
    return datetime(year, month, 1)


def _generate_youth_unemployment_rows() -> list[dict[str, str]]:
    start = datetime(2010, 1, 1)
    end = datetime(2025, 12, 1)
    rows = []

    current = start
    value = 10.0
    while current <= end:
        rows.append(
            {
                "metric_id": METRIC_ID,
                "date": current.strftime("%Y-%m"),
                "value": f"{value:.2f}",
                "source": SOURCE,
            }
        )
        # Simple deterministic drift to keep demo stable across runs.
        value += 0.2
        if value > 18:
            value = 9.5
        current = _add_months(current, 1)
    return rows


def _generate_dependency_ratio_rows() -> list[dict[str, str]]:
    start = datetime(2000, 1, 1)
    end = datetime(2025, 12, 1)
    rows = []

    current = start
    value = 48.0
    while current <= end:
        rows.append(
            {
                "metric_id": DEPENDENCY_METRIC_ID,
                "date": current.strftime("%Y-%m"),
                "value": f"{value:.2f}",
                "source": SOURCE,
            }
        )
        value += 0.03
        current = _add_months(current, 1)
    return rows


def ensure_dependency_metric(csv_path: str) -> None:
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    if any(row["metric_id"] == DEPENDENCY_METRIC_ID for row in rows):
        return

    rows.extend(_generate_dependency_ratio_rows())
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["metric_id", "date", "value", "source"]
        )
        writer.writeheader()
        writer.writerows(rows)


def upsert_csv_to_db(csv_path: str, db_path: str) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS metrics (
                metric_id TEXT NOT NULL,
                date TEXT NOT NULL,
                value REAL NOT NULL,
                source TEXT NOT NULL,
                PRIMARY KEY (metric_id, date)
            )
            """
        )

        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = [
                (
                    row["metric_id"],
                    row["date"],
                    float(row["value"]),
                    row["source"],
                )
                for row in reader
            ]

        conn.executemany(
            """
            INSERT INTO metrics (metric_id, date, value, source)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(metric_id, date) DO UPDATE SET
                value=excluded.value,
                source=excluded.source
            """,
            rows,
        )
        conn.commit()
    finally:
        conn.close()


def upsert_rows_to_db(df: pd.DataFrame, db_path: str) -> None:
    if df.empty:
        return
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS metrics (
                metric_id TEXT NOT NULL,
                date TEXT NOT NULL,
                value REAL NOT NULL,
                source TEXT NOT NULL,
                PRIMARY KEY (metric_id, date)
            )
            """
        )
        rows = list(
            df[["metric_id", "date", "value", "source"]].itertuples(
                index=False, name=None
            )
        )
        conn.executemany(
            """
            INSERT INTO metrics (metric_id, date, value, source)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(metric_id, date) DO UPDATE SET
                value=excluded.value,
                source=excluded.source
            """,
            rows,
        )
        conn.commit()
    finally:
        conn.close()


def main() -> None:
    ensure_data_dir()
    if not os.path.exists(CSV_PATH):
        generate_sample_csv(CSV_PATH)
    else:
        ensure_dependency_metric(CSV_PATH)
    upsert_csv_to_db(CSV_PATH, DB_PATH)

    worldbank_series = [
        ("CN_DEPENDENCY_RATIO", "CHN", "SP.POP.DPND"),
        ("CN_WORKING_AGE_POP_1564", "CHN", "SP.POP.1564.TO"),
        ("CN_LABOR_PARTICIPATION", "CHN", "SL.TLF.CACT.ZS"),
        ("CN_URBANIZATION_RATE", "CHN", "SP.URB.TOTL.IN.ZS"),
        ("CN_POPULATION_TOTAL", "CHN", "SP.POP.TOTL"),
        ("CN_POP_GROWTH_ANNUAL_PCT", "CHN", "SP.POP.GROW"),
        ("CN_ENERGY_USE_PER_CAP", "CHN", "EG.USE.PCAP.KG.OE"),
        ("CN_TERTIARY_ENROLL_GROSS", "CHN", "SE.TER.ENRR"),
        ("CN_CPI_INFLATION_YOY", "CHN", "FP.CPI.TOTL.ZG"),
    ]
    for metric_id, country_code, indicator_code in worldbank_series:
        try:
            df = fetch_worldbank_series(country_code, indicator_code)
            if df.empty:
                print(f"[WARN] No World Bank data for {metric_id}.")
                continue
            df["metric_id"] = metric_id
            df["source"] = "worldbank"
            upsert_rows_to_db(df, DB_PATH)
            print(f"Updated World Bank series {metric_id}.")
        except Exception as exc:
            print(f"[WARN] Failed to fetch {metric_id}: {exc}")
    print(f"Updated database at {DB_PATH}")


if __name__ == "__main__":
    main()
