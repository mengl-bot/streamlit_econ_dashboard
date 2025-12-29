import time

import pandas as pd
import requests
from requests import exceptions as req_exc


def _get_with_retries(url: str) -> requests.Response:
    backoffs = [1, 2, 4, 8, 16]
    last_exc = None
    for attempt, backoff in enumerate(backoffs, start=1):
        try:
            response = requests.get(url, timeout=(10, 120))
            response.raise_for_status()
            return response
        except (req_exc.Timeout, req_exc.ConnectionError, req_exc.HTTPError) as exc:
            last_exc = exc
            print(f"Retry {attempt}/{len(backoffs)} for {url}")
            time.sleep(backoff)
    raise RuntimeError(f"World Bank request failed after retries: {url}") from last_exc


def _fetch_page(url: str) -> list[dict]:
    response = _get_with_retries(url)
    payload = response.json()
    if not isinstance(payload, list) or len(payload) < 2:
        raise ValueError("Unexpected World Bank API response format.")
    return payload


def fetch_worldbank_series(country_code: str, indicator_code: str) -> pd.DataFrame:
    base_url = (
        "https://api.worldbank.org/v2/country/"
        f"{country_code}/indicator/{indicator_code}"
    )
    per_page = 2000
    first_url = f"{base_url}?format=json&per_page={per_page}&page=1"
    payload = _fetch_page(first_url)
    meta = payload[0] or {}
    pages = int(meta.get("pages", 1))

    rows = []
    for page in range(1, pages + 1):
        page_url = f"{base_url}?format=json&per_page={per_page}&page={page}"
        page_payload = _fetch_page(page_url)
        data = page_payload[1] or []
        for item in data:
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
