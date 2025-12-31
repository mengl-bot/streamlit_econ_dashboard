from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import requests


BASE_URL = "https://dataservices.imf.org/REST/SDMX_JSON.svc"


def _project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _cache_dir() -> Path:
    return _project_root() / "data" / "cache"


def _safe_filename(text: str) -> str:
    return "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in text)


def _cache_path(dataset: str, series_key: str, country_code: str) -> Path:
    filename = f"imf_{dataset}_{country_code}_{series_key}.json"
    return _cache_dir() / _safe_filename(filename)


def _prefer_cache() -> bool:
    env_flags = (
        "STREAMLIT_CLOUD",
        "STREAMLIT_SHARING",
        "STREAMLIT_RUNTIME_ENV",
        "STREAMLIT_DEPLOYMENT",
        "IMF_CACHE_FIRST",
    )
    return any(os.getenv(flag) for flag in env_flags)


def _load_cache(path: Path) -> list[tuple[str, float]]:
    with path.open("r", encoding="utf-8") as f:
        payload = json.load(f)
    data = payload.get("data", [])
    return [(row[0], float(row[1])) for row in data]


def _save_cache(path: Path, url: str, data: list[tuple[str, float]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "url": url,
        "fetched_at": datetime.utcnow().isoformat() + "Z",
        "data": data,
    }
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def _normalize_time_period(value: str) -> str | None:
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit() and len(text) == 4:
        return f"{text}-12"
    if "Q" in text:
        year = text[:4]
        if not year.isdigit():
            return None
        quarter = text.split("Q")[-1]
        month = {"1": "03", "2": "06", "3": "09", "4": "12"}.get(quarter, "12")
        return f"{year}-{month}"
    if "-" in text and len(text) >= 7:
        return text[:7]
    return None


def _extract_series(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("CompactData", {}).get("DataSet", {}).get("Series")
    if data is None:
        return []
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _extract_obs(series: dict[str, Any]) -> list[dict[str, Any]]:
    obs = series.get("Obs")
    if obs is None:
        return []
    if isinstance(obs, list):
        return [item for item in obs if isinstance(item, dict)]
    if isinstance(obs, dict):
        return [obs]
    return []


def _build_url(
    dataset: str, series_key: str, start_year: str | None, end_year: str | None
) -> str:
    url = f"{BASE_URL}/CompactData/{dataset}/{series_key}"
    params = []
    if start_year:
        params.append(f"startPeriod={start_year}")
    if end_year:
        params.append(f"endPeriod={end_year}")
    if params:
        url += "?" + "&".join(params)
    return url


def _resolve_series_key(series_key: str, country_code: str) -> str:
    return series_key.format(country=country_code)


def fetch_series(
    dataset: str,
    series_key: str,
    country_code: str,
    start_year: str | None = None,
    end_year: str | None = None,
    force_refresh: bool = False,
) -> list[tuple[str, float]]:
    if not dataset or not series_key:
        raise ValueError("IMF dataset and series_key are required.")
    resolved_key = _resolve_series_key(series_key, country_code)
    cache_path = _cache_path(dataset, resolved_key, country_code)
    if not force_refresh and _prefer_cache() and cache_path.exists():
        return _load_cache(cache_path)

    url = _build_url(dataset, resolved_key, start_year, end_year)
    try:
        response = requests.get(url, timeout=(10, 30))
        response.raise_for_status()
    except Exception as exc:
        if cache_path.exists():
            print(f"[IMF] Request failed, falling back to cache: {exc}")
            return _load_cache(cache_path)
        raise RuntimeError(f"IMF SDMX request failed: {exc}") from exc

    payload = response.json()
    series_list = _extract_series(payload)
    if not series_list:
        if cache_path.exists():
            print("[IMF] Empty response, using cache.")
            return _load_cache(cache_path)
        return []

    rows: list[tuple[str, float]] = []
    for series in series_list:
        for obs in _extract_obs(series):
            time_period = obs.get("@TIME_PERIOD") or obs.get("TIME_PERIOD")
            value = obs.get("@OBS_VALUE") or obs.get("OBS_VALUE")
            if time_period is None or value is None:
                continue
            date = _normalize_time_period(str(time_period))
            if not date:
                continue
            try:
                val = float(value)
            except (TypeError, ValueError):
                continue
            rows.append((date, val))

    rows = sorted(set(rows), key=lambda item: item[0])
    if rows:
        _save_cache(cache_path, url, rows)
    return rows


def discover_series(
    dataset: str, keywords: list[str], country_code: str | None = None
) -> list[str]:
    if not dataset:
        raise ValueError("Dataset is required for discovery.")
    url = f"{BASE_URL}/DataStructure/{dataset}"
    response = requests.get(url, timeout=(10, 30))
    response.raise_for_status()
    payload = response.json()
    codelists = (
        payload.get("Structure", {})
        .get("CodeLists", {})
        .get("CodeList", [])
    )
    if isinstance(codelists, dict):
        codelists = [codelists]

    keyword_lower = [word.lower() for word in keywords]
    results: list[str] = []
    for codelist in codelists:
        codes = codelist.get("Code", [])
        if isinstance(codes, dict):
            codes = [codes]
        for code in codes:
            code_id = code.get("@value") or code.get("value")
            name = code.get("Name")
            if isinstance(name, list):
                name = name[0] if name else ""
            name_text = ""
            if isinstance(name, dict):
                name_text = name.get("#text", "")
            elif isinstance(name, str):
                name_text = name
            haystack = f"{code_id} {name_text}".lower()
            if any(word in haystack for word in keyword_lower):
                results.append(str(code_id))
    return sorted(set(results))
