import sqlite3
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.metrics import METRIC_META

DATA_DIR = Path("data")
if not DATA_DIR.exists():
    DATA_DIR = Path(__file__).parent / ".." / "data"
DB_PATH = DATA_DIR / "metrics.db"


def main() -> None:
    if not DB_PATH.exists():
        print(f"Database not found at {DB_PATH}")
        return

    conn = sqlite3.connect(str(DB_PATH))
    try:
        df = pd.read_sql_query(
            "SELECT metric_id, date, value, source FROM metrics",
            conn,
        )
    finally:
        conn.close()

    if df.empty:
        print("No metrics data available.")
        return

    summary = (
        df.groupby("metric_id")
        .agg(
            count=("value", "count"),
            min_date=("date", "min"),
            max_date=("date", "max"),
            sources=("source", lambda s: ",".join(sorted(set(s)))),
        )
        .reset_index()
        .sort_values("metric_id")
    )
    print("Metric coverage summary:")
    print(summary.to_string(index=False))

    layer34_ids = [
        metric_id
        for metric_id, meta in METRIC_META.items()
        if meta.get("layer") in ("cycles_signals", "policy_feedback")
    ]
    available_ids = set(summary["metric_id"].tolist())
    present = [metric_id for metric_id in layer34_ids if metric_id in available_ids]
    missing = [metric_id for metric_id in layer34_ids if metric_id not in available_ids]
    total = len(layer34_ids)
    present_count = len(present)
    missing_count = len(missing)
    print("\nLayer3/4 coverage:")
    print(f"Total: {total} | Present: {present_count} | Missing: {missing_count}")
    if missing:
        print("Missing metric_ids:")
        for metric_id in missing:
            print(f"  - {metric_id}")

    availability_counts: dict[str, int] = {}
    for metric_id in layer34_ids:
        availability = METRIC_META.get(metric_id, {}).get("availability_cn", "unknown")
        availability_counts[availability] = availability_counts.get(availability, 0) + 1
    print("\nLayer3/4 availability breakdown:")
    for key in sorted(availability_counts):
        print(f"  - {key}: {availability_counts[key]}")

    present_list = sorted(present)
    missing_list = sorted(missing)
    print("\nLayer3/4 Present list:")
    for metric_id in present_list:
        print(f"  - {metric_id}")
    print("\nLayer3/4 Missing list:")
    for metric_id in missing_list:
        print(f"  - {metric_id}")


if __name__ == "__main__":
    main()
