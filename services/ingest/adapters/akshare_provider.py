from __future__ import annotations

from typing import Any

import pandas as pd

from .akshare_base import (
    ProviderNotInstalledError,
    _infer_date_column,
    _infer_value_column,
    _load_akshare,
    _normalize_series,
)


def list_akshare_functions(keyword: str | list[str]) -> list[str]:
    ak = _load_akshare()
    keywords = [keyword] if isinstance(keyword, str) else list(keyword)
    keywords = [word.lower() for word in keywords if word]
    matches = []
    for name in dir(ak):
        if name.startswith("_"):
            continue
        func = getattr(ak, name, None)
        if not callable(func):
            continue
        lower = name.lower()
        if any(word in lower for word in keywords):
            matches.append(name)
    return sorted(set(matches))


def _call_candidate(func: Any, args: dict[str, Any] | None = None) -> pd.DataFrame:
    if not callable(func):
        raise TypeError("AkShare function is not callable.")
    result = func(**(args or {}))
    if not isinstance(result, pd.DataFrame):
        raise TypeError("AkShare function did not return a DataFrame.")
    return result


def _collect_candidates(meta: dict) -> list[dict[str, Any]]:
    providers = meta.get("providers") or {}
    candidates: list[dict[str, Any]] = []
    candidate_names: list[str] = []

    ak_candidates = meta.get("akshare_candidates") or []
    for item in ak_candidates:
        if isinstance(item, dict):
            fn = item.get("fn")
            if isinstance(fn, str):
                candidates.append({"fn": fn, "args": item.get("args") or {}})
                candidate_names.append(fn)
        elif isinstance(item, str):
            candidates.append({"fn": item, "args": {}})
            candidate_names.append(item)
    if isinstance(providers, dict):
        akshare_cfg = providers.get("akshare") or {}
        for item in akshare_cfg.get("func_candidates") or []:
            if isinstance(item, str):
                candidates.append({"fn": item, "args": {}})
                candidate_names.append(item)

    series_map = meta.get("series_map") or {}
    series_entry = series_map.get("akshare")
    if isinstance(series_entry, (list, tuple)):
        for item in series_entry:
            if isinstance(item, str):
                candidates.append({"fn": item, "args": {}})
                candidate_names.append(item)
    elif isinstance(series_entry, str):
        candidates.append({"fn": series_entry, "args": {}})
        candidate_names.append(series_entry)

    akshare_keywords = meta.get("akshare_keywords") or []
    if akshare_keywords:
        discovered = list_akshare_functions(akshare_keywords)
        for name in discovered:
            if name not in candidate_names:
                candidates.append({"fn": name, "args": {}})
                candidate_names.append(name)

    return [item for item in candidates if item.get("fn")]


def fetch_series(
    metric_id: str,
    meta: dict,
    start: str | None = None,
    end: str | None = None,
) -> list[tuple[str, float]]:
    func_candidates = _collect_candidates(meta)
    if not func_candidates:
        raise ValueError("Missing akshare func_candidates/series_map for provider.")

    ak = _load_akshare()
    version = getattr(ak, "__version__", "unknown")
    errors: list[str] = []
    for candidate in func_candidates:
        func_name = candidate.get("fn")
        func_args = candidate.get("args") or {}
        func = getattr(ak, func_name, None)
        if func is None:
            errors.append(f"{func_name}=not_found")
            continue
        try:
            df = _call_candidate(func, func_args)
        except Exception as exc:
            errors.append(f"{func_name}={type(exc).__name__}:{exc}")
            continue
        if df.empty:
            errors.append(f"{func_name}=empty")
            continue
        date_col = _infer_date_column(df, None)
        value_col = _infer_value_column(df, None)
        print(f"[akshare] {metric_id} -> {func_name} (date={date_col}, value={value_col})")
        return _normalize_series(df, date_col, value_col, start, end)

    detail = ", ".join([item.get("fn", "") for item in func_candidates])
    error_detail = "; ".join(errors) if errors else "no candidates"
    raise RuntimeError(
        "akshare functions unavailable for "
        f"{metric_id}; tried={detail}; akshare_version={version}; "
        f"errors={error_detail}"
    )
