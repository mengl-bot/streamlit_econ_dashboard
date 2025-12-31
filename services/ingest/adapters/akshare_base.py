from __future__ import annotations

from datetime import datetime
import pandas as pd


DATE_COLUMN_CANDIDATES = (
    "date",
    "Date",
    "DATE",
    "\u65e5\u671f",
    "\u5e74\u6708",
    "\u5e74\u4efd",
    "\u65f6\u95f4",
    "\u6708\u4efd",
    "stat_date",
)

DATE_COLUMN_KEYWORDS = (
    "date",
    "time",
    "month",
    "year",
    "\u65e5\u671f",
    "\u65f6\u95f4",
    "\u5e74\u6708",
    "\u5e74\u4efd",
    "\u6708\u4efd",
)

VALUE_COLUMN_KEYWORDS = (
    "value",
    "index",
    "price",
    "rate",
    "yoy",
    "growth",
    "\u503c",
    "\u6307\u6570",
    "\u4ef7\u683c",
    "\u5e73\u5747\u4ef7",
    "\u540c\u6bd4",
    "\u589e\u901f",
    "\u53d8\u5316",
    "\u7eb8\u9762",
)


class ProviderNotInstalledError(RuntimeError):
    pass


def _load_akshare():
    try:
        import akshare as ak  # type: ignore
    except Exception as exc:  # pragma: no cover - runtime dependency
        raise ProviderNotInstalledError(
            "akshare is required for this provider but is not installed."
        ) from exc
    return ak


def _infer_column_by_keywords(
    df: pd.DataFrame, keywords: tuple[str, ...]
) -> str | None:
    for col in df.columns:
        col_lower = str(col).lower()
        if any(keyword in col_lower for keyword in keywords):
            return col
    return None


def _infer_date_column(df: pd.DataFrame, preferred: str | None) -> str:
    if preferred and preferred in df.columns:
        return preferred
    for candidate in DATE_COLUMN_CANDIDATES:
        if candidate in df.columns:
            return candidate
    keyword_match = _infer_column_by_keywords(df, DATE_COLUMN_KEYWORDS)
    if keyword_match:
        return keyword_match
    return df.columns[0]


def _infer_value_column(df: pd.DataFrame, preferred: str | None) -> str:
    if preferred and preferred in df.columns:
        return preferred
    keyword_match = _infer_column_by_keywords(df, VALUE_COLUMN_KEYWORDS)
    if keyword_match:
        return keyword_match
    numeric_cols = [
        col for col in df.columns if pd.api.types.is_numeric_dtype(df[col])
    ]
    if numeric_cols:
        return numeric_cols[0]
    for col in df.columns:
        if pd.to_numeric(df[col], errors="coerce").notna().any():
            return col
    return df.columns[-1]


def _normalize_date(value: object) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.strftime("%Y-%m")
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit() and len(text) == 4:
        return f"{text}-12"
    if len(text) >= 7:
        text = text.replace("/", "-")
        return text[:7]
    return None


def _normalize_series(
    df: pd.DataFrame,
    date_col: str,
    value_col: str,
    start: str | None,
    end: str | None,
) -> list[tuple[str, float]]:
    df = df.copy()
    df[date_col] = df[date_col].apply(_normalize_date)
    df = df.dropna(subset=[date_col])
    df[value_col] = pd.to_numeric(df[value_col], errors="coerce")
    df = df.dropna(subset=[value_col])
    if start:
        df = df[df[date_col] >= start]
    if end:
        df = df[df[date_col] <= end]
    return list(zip(df[date_col].tolist(), df[value_col].astype(float).tolist()))


def fetch_akshare_series(
    series_key: str, start: str | None = None, end: str | None = None
) -> list[tuple[str, float]]:
    ak = _load_akshare()
    parts = [part.strip() for part in series_key.split("|")]
    func_name = parts[0]
    date_col = parts[1] if len(parts) > 1 and parts[1] else None
    value_col = parts[2] if len(parts) > 2 and parts[2] else None

    func = getattr(ak, func_name, None)
    if func is None:
        raise RuntimeError(f"akshare function not found: {func_name}")
    df = func()
    if not isinstance(df, pd.DataFrame):
        raise RuntimeError(f"akshare function did not return DataFrame: {func_name}")
    if df.empty:
        return []
    date_col = _infer_date_column(df, date_col)
    value_col = _infer_value_column(df, value_col)
    return _normalize_series(df, date_col, value_col, start, end)


def ensure_series_key(series_key: str | None) -> str:
    if not series_key:
        raise ValueError("Missing series_key for provider.")
    return series_key
