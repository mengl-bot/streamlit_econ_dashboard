from __future__ import annotations

from .akshare_base import ensure_series_key, fetch_akshare_series


def fetch_series(
    series_key: str, start: str | None = None, end: str | None = None
) -> list[tuple[str, float]]:
    series_key = ensure_series_key(series_key)
    return fetch_akshare_series(series_key, start=start, end=end)
