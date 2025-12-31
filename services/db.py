import os
import sqlite3

import pandas as pd


def get_available_metrics(db_path: str) -> set[str]:
    if not os.path.exists(db_path):
        return set()
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("SELECT DISTINCT metric_id FROM metrics").fetchall()
        return {row[0] for row in rows}
    finally:
        conn.close()


def load_series(db_path: str, metric_id: str) -> pd.DataFrame:
    if not os.path.exists(db_path):
        return pd.DataFrame(columns=["metric_id", "date", "value", "source"])
    conn = sqlite3.connect(db_path)
    try:
        df = pd.read_sql_query(
            "SELECT metric_id, date, value, source FROM metrics WHERE metric_id = ?",
            conn,
            params=(metric_id,),
        )
    finally:
        conn.close()
    if df.empty:
        return df
    return df.sort_values("date")


def load_metric_meta(db_path: str) -> dict[str, dict]:
    if not os.path.exists(db_path):
        return {}
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS metric_meta (
                metric_id TEXT PRIMARY KEY,
                display_name_zh TEXT,
                source TEXT,
                wdi_code TEXT,
                missing_reason TEXT,
                higher_is_worse INTEGER,
                layer TEXT,
                group_name TEXT
            )
            """
        )
        df = pd.read_sql_query(
            "SELECT metric_id, display_name_zh, source, wdi_code, missing_reason, higher_is_worse, layer, group_name FROM metric_meta",
            conn,
        )
    finally:
        conn.close()
    if df.empty:
        return {}
    return {
        row["metric_id"]: row
        for _, row in df.iterrows()
    }
