import csv
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

CURRENT_DIR = Path(__file__).parent
PROJECT_ROOT = CURRENT_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.metrics import METRIC_META
from services.ingest.adapters import gacc, imf_sdmx, mof, nbs, pboc, safe, worldbank
from services.ingest.adapters import akshare_provider
from services.ingest.adapters.akshare_base import ProviderNotInstalledError

DATA_DIR = Path("data")
if not DATA_DIR.exists():
    DATA_DIR = CURRENT_DIR / ".." / "data"
CSV_PATH = DATA_DIR / "sample_metrics.csv"
DB_PATH = DATA_DIR / "metrics.db"
METRIC_ID = "YOUTH_UNEMPLOYMENT_PROXY"
DEPENDENCY_METRIC_ID = "DEPENDENCY_RATIO_PROXY"
SOURCE = "demo"

PROVIDER_FETCHERS = {
    "worldbank": worldbank.fetch_series,
    "akshare": akshare_provider.fetch_series,
    "nbs": nbs.fetch_series,
    "pboc": pboc.fetch_series,
    "safe": safe.fetch_series,
    "gacc": gacc.fetch_series,
    "mof": mof.fetch_series,
    "imf": None,
}
AKSHARE_PROVIDERS = {"nbs", "pboc", "safe", "gacc", "mof"}


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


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


def upsert_rows_to_db(
    rows: list[tuple], db_path: Path, conn: sqlite3.Connection | None = None
) -> None:
    if not rows:
        return
    owns_connection = conn is None
    if conn is None:
        conn = sqlite3.connect(str(db_path))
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
        if owns_connection:
            conn.commit()
    finally:
        if owns_connection:
            conn.close()


def ensure_metric_meta_table(conn: sqlite3.Connection) -> None:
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


def upsert_metric_meta(
    conn: sqlite3.Connection,
    metric_id: str,
    display_name_zh: str,
    source: str | None,
    wdi_code: str | None,
    missing_reason: str | None,
    higher_is_worse: bool | None,
    layer: str | None,
    group_name: str | None,
) -> None:
    conn.execute(
        """
        INSERT INTO metric_meta (
            metric_id,
            display_name_zh,
            source,
            wdi_code,
            missing_reason,
            higher_is_worse,
            layer,
            group_name
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(metric_id) DO UPDATE SET
            display_name_zh=excluded.display_name_zh,
            source=excluded.source,
            wdi_code=excluded.wdi_code,
            missing_reason=excluded.missing_reason,
            higher_is_worse=excluded.higher_is_worse,
            layer=excluded.layer,
            group_name=excluded.group_name
        """,
        (
            metric_id,
            display_name_zh,
            source,
            wdi_code,
            missing_reason,
            1 if higher_is_worse else 0 if higher_is_worse is not None else None,
            layer,
            group_name,
        ),
    )


def compute_yoy_from_level(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.sort_values("date")
    df["value"] = df["value"].astype(float).pct_change() * 100
    return df.dropna(subset=["value"])


def load_metric_series(conn: sqlite3.Connection, metric_id: str) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT date, value FROM metrics WHERE metric_id = ?",
        conn,
        params=(metric_id,),
    )
    if df.empty:
        return df
    return df.sort_values("date")


def compute_derived_series(
    conn: sqlite3.Connection, metric_id: str, derived: dict
) -> pd.DataFrame:
    inputs = derived.get("inputs") or []
    derived_type = derived.get("type")
    if derived_type == "copy" and len(inputs) != 1:
        raise ValueError("Copy-derived metric requires exactly one input.")
    if derived_type != "copy" and len(inputs) < 2 and not derived.get("formula"):
        raise ValueError("Derived metric requires at least two inputs.")

    data_frames = []
    for input_id in inputs:
        df = load_metric_series(conn, input_id)
        if df.empty:
            return pd.DataFrame(columns=["date", "value"])
        df = df.rename(columns={"value": input_id})
        data_frames.append(df)

    merged = data_frames[0]
    for df in data_frames[1:]:
        merged = merged.merge(df, on="date", how="inner")

    if merged.empty:
        return pd.DataFrame(columns=["date", "value"])

    if derived.get("formula"):
        local_dict = {key: merged[key] for key in inputs}
        merged["value"] = pd.eval(derived["formula"], local_dict=local_dict)
    elif derived_type == "ratio":
        merged["value"] = merged[inputs[0]] / merged[inputs[1]]
    elif derived_type == "pct_of_gdp":
        merged["value"] = merged[inputs[0]] / merged[inputs[1]] * 100
    elif derived_type == "copy":
        merged["value"] = merged[inputs[0]]
    else:
        raise ValueError(f"Unsupported derived type: {derived_type}")

    return merged[["date", "value"]]


def resolve_series_entry(series_map: dict, provider: str) -> tuple[str | None, str | None]:
    entry = series_map.get(provider)
    if isinstance(entry, dict):
        return entry.get("key"), entry.get("transform")
    if isinstance(entry, str):
        return entry, None
    return None, None


def resolve_series_key_from_legacy(meta: dict) -> tuple[str | None, str | None]:
    wdi_codes = meta.get("wdi_codes") or []
    level_codes = meta.get("level_codes") or []
    if level_codes:
        return level_codes[0], "yoy_from_level"
    if wdi_codes:
        return wdi_codes[0], None
    return None, None


def provider_source_label(provider: str) -> str:
    if provider in AKSHARE_PROVIDERS:
        return f"akshare:{provider}"
    return provider


def update_metric(
    metric_id: str,
    conn: sqlite3.Connection,
    updated: dict[str, str],
    failed: dict[str, dict],
    in_progress: set[str],
) -> None:
    if metric_id in updated or metric_id in failed:
        return
    if metric_id in in_progress:
        failed[metric_id] = {
            "provider": "derived",
            "reason": "provider_error",
            "message": "cycle detected in derived metrics",
        }
        return

    meta = METRIC_META.get(metric_id)
    if not meta:
        failed[metric_id] = {
            "provider": "meta",
            "reason": "provider_error",
            "message": "metric not found in METRIC_META",
        }
        return

    in_progress.add(metric_id)
    display_name = meta.get("name_cn", metric_id)
    group_name = meta.get("group", "")
    higher_is_worse = meta.get("better_direction") == "higher_is_worse"
    if meta.get("better_direction") == "lower_is_worse":
        higher_is_worse = False

    derived = meta.get("derived")
    providers_meta = meta.get("providers") or []
    if isinstance(providers_meta, dict):
        providers = list(providers_meta.keys())
    else:
        providers = list(providers_meta)
    series_map = meta.get("series_map") or {}
    if not providers and not derived:
        providers = ["worldbank"]

    last_error: tuple[str, str, str] | None = None
    for provider in providers:
        fetcher = PROVIDER_FETCHERS.get(provider)
        if provider == "imf":
            imf_cfg = series_map.get("imf")
            if not isinstance(imf_cfg, dict):
                last_error = ("no_mapping", provider, "missing imf series_map")
                continue
            dataset = imf_cfg.get("dataset")
            series_key = imf_cfg.get("series_key")
            country_code = imf_cfg.get("country_code", "CHN")
            start_year = imf_cfg.get("start_year")
            end_year = imf_cfg.get("end_year")
            if not dataset or not series_key:
                last_error = ("no_mapping", provider, "missing imf dataset/series_key")
                continue
            try:
                rows = imf_sdmx.fetch_series(
                    dataset,
                    series_key,
                    country_code,
                    start_year=start_year,
                    end_year=end_year,
                )
            except Exception as exc:
                last_error = ("provider_error", provider, str(exc))
                continue
            if not rows:
                last_error = ("empty_series", provider, "empty series")
                continue
            upsert_rows_to_db(
                [(metric_id, date, float(value), "imf") for date, value in rows],
                DB_PATH,
                conn=conn,
            )
            upsert_metric_meta(
                conn,
                metric_id,
                display_name,
                "imf",
                f"{dataset}:{series_key}",
                None,
                higher_is_worse,
                meta.get("layer"),
                group_name,
            )
            updated[metric_id] = "imf"
            in_progress.remove(metric_id)
            return
        if provider == "worldbank":
            wb_candidates = meta.get("wb_candidates") or []
            if wb_candidates:
                rows, used_code, reason = worldbank.fetch_with_fallback(
                    "CHN", wb_candidates
                )
                if rows:
                    upsert_rows_to_db(
                        [
                            (metric_id, date, float(value), "worldbank")
                            for date, value in rows
                        ],
                        DB_PATH,
                        conn=conn,
                    )
                    upsert_metric_meta(
                        conn,
                        metric_id,
                        display_name,
                        "worldbank",
                        used_code,
                        None,
                        higher_is_worse,
                        meta.get("layer"),
                        group_name,
                    )
                    updated[metric_id] = "worldbank"
                    in_progress.remove(metric_id)
                    return
                last_error = ("candidate_failed", provider, reason or "candidates_failed")
                continue
        if not fetcher:
            last_error = ("provider_error", provider, "provider not registered")
            continue

        if provider == "akshare":
            try:
                rows = fetcher(metric_id, meta)
            except ProviderNotInstalledError as exc:
                last_error = ("missing_dependency", provider, str(exc))
                continue
            except Exception as exc:
                last_error = ("provider_error", provider, str(exc))
                continue
            if not rows:
                last_error = ("empty_series", provider, "empty series")
                continue
            df = pd.DataFrame(rows, columns=["date", "value"])
            if df.empty:
                last_error = ("empty_series", provider, "empty series")
                continue
            source_label = provider_source_label(provider)
            upsert_rows_to_db(
                [
                    (metric_id, row["date"], float(row["value"]), source_label)
                    for _, row in df.iterrows()
                ],
                DB_PATH,
                conn=conn,
            )
            upsert_metric_meta(
                conn,
                metric_id,
                display_name,
                source_label,
                None,
                None,
                higher_is_worse,
                meta.get("layer"),
                group_name,
            )
            updated[metric_id] = source_label
            in_progress.remove(metric_id)
            return

        series_key, transform = resolve_series_entry(series_map, provider)
        if provider == "worldbank" and not series_key:
            series_key, transform = resolve_series_key_from_legacy(meta)
        if not series_key:
            last_error = ("no_mapping", provider, "missing series_map")
            continue

        try:
            rows = fetcher(series_key)
        except ProviderNotInstalledError as exc:
            last_error = ("missing_dependency", provider, str(exc))
            continue
        except Exception as exc:
            last_error = ("provider_error", provider, str(exc))
            continue

        if not rows:
            last_error = ("empty_series", provider, "empty series")
            continue

        df = pd.DataFrame(rows, columns=["date", "value"])
        if transform == "yoy_from_level":
            df = compute_yoy_from_level(df)
        if df.empty:
            last_error = ("empty_series", provider, "transform produced empty series")
            continue

        source_label = provider_source_label(provider)
        upsert_rows_to_db(
            [
                (metric_id, row["date"], float(row["value"]), source_label)
                for _, row in df.iterrows()
            ],
            DB_PATH,
            conn=conn,
        )
        upsert_metric_meta(
            conn,
            metric_id,
            display_name,
            source_label,
            series_key,
            None,
            higher_is_worse,
            meta.get("layer"),
            group_name,
        )
        updated[metric_id] = source_label
        in_progress.remove(metric_id)
        return

    if derived:
        for input_id in derived.get("inputs", []):
            update_metric(input_id, conn, updated, failed, in_progress)
        derived_df = compute_derived_series(conn, metric_id, derived)
        if derived_df.empty:
            missing_inputs = [
                input_id
                for input_id in derived.get("inputs", [])
                if input_id in failed
            ]
            message = "derived inputs missing"
            if missing_inputs:
                message = "missing inputs: " + ", ".join(missing_inputs)
            failed[metric_id] = {
                "provider": "derived",
                "reason": "missing_inputs",
                "message": message,
            }
            upsert_metric_meta(
                conn,
                metric_id,
                display_name,
                "derived",
                None,
                message,
                higher_is_worse,
                meta.get("layer"),
                group_name,
            )
            in_progress.remove(metric_id)
            return
        rows = [
            (metric_id, row["date"], float(row["value"]), "derived")
            for _, row in derived_df.iterrows()
        ]
        upsert_rows_to_db(rows, DB_PATH, conn=conn)
        upsert_metric_meta(
            conn,
            metric_id,
            display_name,
            "derived",
            None,
            None,
            higher_is_worse,
            meta.get("layer"),
            group_name,
        )
        updated[metric_id] = "derived"
        in_progress.remove(metric_id)
        return

    if last_error:
        reason_code, provider, message = last_error
    else:
        reason_code, provider, message = "provider_error", "unknown", "all providers failed"
    failed[metric_id] = {
        "provider": provider,
        "reason": reason_code,
        "message": message,
    }
    upsert_metric_meta(
        conn,
        metric_id,
        display_name,
        provider,
        series_key if "series_key" in locals() else None,
        message,
        higher_is_worse,
        meta.get("layer"),
        group_name,
    )
    in_progress.remove(metric_id)


def main() -> None:
    ensure_data_dir()
    if not CSV_PATH.exists():
        generate_sample_csv(str(CSV_PATH))
    else:
        ensure_dependency_metric(str(CSV_PATH))

    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = [
            (
                row["metric_id"],
                row["date"],
                float(row["value"]),
                row["source"],
            )
            for row in reader
            if not (
                METRIC_META.get(row["metric_id"], {})
                .get("derived", {})
                .get("type")
                == "copy"
            )
        ]
    upsert_rows_to_db(rows, DB_PATH)

    updated: dict[str, str] = {}
    failed: dict[str, dict] = {}
    in_progress: set[str] = set()

    conn = sqlite3.connect(str(DB_PATH))
    try:
        ensure_metric_meta_table(conn)
        for metric_id in METRIC_META.keys():
            update_metric(metric_id, conn, updated, failed, in_progress)
    finally:
        conn.commit()
        conn.close()

    print(f"Updated metrics count: {len(updated)}")
    print(f"Failed metrics count: {len(failed)}")

    if updated:
        print("Updated metrics:")
        for metric_id, provider in updated.items():
            print(f"  - {metric_id}: {provider}")
    else:
        print("Updated metrics: None")

    if failed:
        print("Missing or failed metrics:")
        for metric_id, info in failed.items():
            provider = info.get("provider", "unknown")
            reason = info.get("reason", "unknown")
            message = info.get("message", "")
            suffix = f" | {message}" if message else ""
            print(f"  - {metric_id}: {provider} | {reason}{suffix}")
    else:
        print("Missing or failed metrics: None")

    print(f"Updated database at {DB_PATH}")


if __name__ == "__main__":
    main()
