import time

import pandas as pd
import requests
from requests import exceptions as req_exc


def _get_with_retries(
    url: str, max_retries: int = 3, timeout: tuple[int, int] = (10, 30)
) -> requests.Response:
    backoffs = [1, 2, 4, 8, 16][:max_retries]
    last_exc = None
    for attempt, backoff in enumerate(backoffs, start=1):
        try:
            response = requests.get(url, timeout=timeout)
            response.raise_for_status()
            return response
        except (req_exc.Timeout, req_exc.ConnectionError, req_exc.HTTPError) as exc:
            last_exc = exc
            print(f"Retry {attempt}/{len(backoffs)} for {url}")
            time.sleep(backoff)
    raise RuntimeError(f"World Bank request failed after retries: {url}") from last_exc


def _extract_message(payload: object) -> str | None:
    if isinstance(payload, dict):
        message = payload.get("message") or payload.get("error")
        if isinstance(message, dict):
            return message.get("value") or str(message)
        if message:
            return str(message)
    if isinstance(payload, list) and payload:
        first = payload[0]
        if isinstance(first, dict):
            message = first.get("message") or first.get("error")
            if isinstance(message, dict):
                return message.get("value") or str(message)
            if message:
                return str(message)
    return None


def worldbank_indicator_exists(code: str) -> bool:
    if not code:
        return False
    url = f"https://api.worldbank.org/v2/indicator/{code}?format=json"
    try:
        response = _get_with_retries(url, max_retries=2, timeout=(5, 10))
        payload = response.json()
    except Exception as exc:
        print(f"[WorldBank] indicator_exists failed for {code}: {exc}")
        return False
    if isinstance(payload, list) and payload:
        meta = payload[0]
        if isinstance(meta, dict) and meta.get("id") == code:
            return True
    message = _extract_message(payload)
    if message:
        print(f"[WorldBank] indicator_exists: {code} -> {message}")
    return False


def _fetch_page(
    url: str, max_retries: int = 3, timeout: tuple[int, int] = (10, 30)
) -> list[dict]:
    response = _get_with_retries(url, max_retries=max_retries, timeout=timeout)
    payload = response.json()
    if isinstance(payload, list) and len(payload) >= 2:
        return payload
    message = _extract_message(payload)
    if message:
        print(f"[WorldBank] API message for {url}: {message}")
    else:
        print(f"[WorldBank] Unexpected response format for {url}.")
    return []


def fetch_worldbank_series(
    country_code: str,
    indicator_code: str,
    max_retries: int = 3,
    timeout: tuple[int, int] = (10, 30),
) -> pd.DataFrame:
    base_url = (
        "https://api.worldbank.org/v2/country/"
        f"{country_code}/indicator/{indicator_code}"
    )
    per_page = 2000
    first_url = f"{base_url}?format=json&per_page={per_page}&page=1"
    payload = _fetch_page(first_url, max_retries=max_retries, timeout=timeout)
    if not payload:
        return pd.DataFrame(columns=["metric_id", "date", "value", "source"])
    meta = payload[0] or {}
    if not isinstance(meta, dict):
        print(f"[WorldBank] Unexpected metadata format for {indicator_code}.")
        return pd.DataFrame(columns=["metric_id", "date", "value", "source"])
    try:
        pages = int(meta.get("pages", 1))
    except (TypeError, ValueError):
        pages = 1

    rows = []
    for page in range(1, pages + 1):
        page_url = f"{base_url}?format=json&per_page={per_page}&page={page}"
        page_payload = _fetch_page(
            page_url, max_retries=max_retries, timeout=timeout
        )
        if not page_payload or len(page_payload) < 2:
            continue
        data = page_payload[1] or []
        if not isinstance(data, list):
            continue
        for item in data:
            if not isinstance(item, dict):
                continue
            value = item.get("value")
            year = item.get("date")
            if value is None or year is None:
                continue
            rows.append(
                {
                    "metric_id": indicator_code,
                    "date": f"{year}-12",
                    "value": float(value),
                    "source": "worldbank",
                }
            )

    return pd.DataFrame(rows, columns=["metric_id", "date", "value", "source"])


def fetch_with_fallback(
    country_code: str,
    indicator_codes: list[str],
    start: str | None = None,
    end: str | None = None,
) -> tuple[list[tuple[str, float]], str | None, str | None]:
    last_error = None
    for code in indicator_codes:
        if not code:
            continue
        if not worldbank_indicator_exists(code):
            last_error = f"not_found:{code}"
            continue
        try:
            df = fetch_worldbank_series(country_code, code, max_retries=3)
        except Exception as exc:
            last_error = f"request_failed:{code}:{exc}"
            continue
        if df.empty:
            first_url = (
                "https://api.worldbank.org/v2/country/"
                f"{country_code}/indicator/{code}?format=json&per_page=1&page=1"
            )
            probe = _fetch_page(first_url, max_retries=1, timeout=(5, 10))
            if not probe:
                last_error = f"invalid_format:{code}"
            else:
                last_error = f"empty_series:{code}"
            continue
        if start:
            df = df[df["date"] >= start]
        if end:
            df = df[df["date"] <= end]
        if df.empty:
            last_error = f"empty_series:{code}"
            continue
        rows = list(zip(df["date"].tolist(), df["value"].astype(float).tolist()))
        return rows, code, None

    reason = None
    if last_error:
        reason = f"候选均失败，最后失败原因: {last_error}"
    return [], None, reason


def fetch_worldbank_series_with_fallback(
    country_code: str,
    indicator_codes: list[str],
    max_retries: int = 3,
    timeout: tuple[int, int] = (10, 30),
) -> tuple[pd.DataFrame, str | None, str | None]:
    indicator_errors = []
    for code in indicator_codes:
        try:
            df = fetch_worldbank_series(
                country_code,
                code,
                max_retries=max_retries,
                timeout=timeout,
            )
        except ValueError as exc:
            indicator_errors.append(("indicator_not_found", str(exc)))
            continue
        except Exception as exc:
            indicator_errors.append(("request_failed", str(exc)))
            continue
        if df.empty:
            indicator_errors.append(("country_gap", "No data for country"))
            continue
        return df, code, None

    if any(err[0] == "indicator_not_found" for err in indicator_errors):
        return (
            pd.DataFrame(columns=["metric_id", "date", "value", "source"]),
            None,
            "指标不存在",
        )
    if any(err[0] == "country_gap" for err in indicator_errors):
        return (
            pd.DataFrame(columns=["metric_id", "date", "value", "source"]),
            None,
            "中国缺口",
        )
    return (
        pd.DataFrame(columns=["metric_id", "date", "value", "source"]),
        None,
        "获取失败",
    )


def fetch_series(
    series_key: str, start: str | None = None, end: str | None = None
) -> list[tuple[str, float]]:
    if not series_key:
        raise ValueError("Missing series_key for worldbank provider.")
    country_code = "CHN"
    indicator_code = series_key
    if ":" in series_key:
        country_code, indicator_code = series_key.split(":", 1)
    df = fetch_worldbank_series(country_code, indicator_code, max_retries=3)
    if df.empty:
        return []
    if start:
        df = df[df["date"] >= start]
    if end:
        df = df[df["date"] <= end]
    return list(zip(df["date"].tolist(), df["value"].astype(float).tolist()))
