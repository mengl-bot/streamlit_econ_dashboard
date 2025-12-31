from __future__ import annotations

import sys
from pathlib import Path

CURRENT_DIR = Path(__file__).parent
PROJECT_ROOT = CURRENT_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.metrics import METRIC_META  # noqa: E402
from services.ingest.adapters import imf_sdmx  # noqa: E402


def _iter_imf_metrics() -> list[tuple[str, dict]]:
    results = []
    for metric_id, meta in METRIC_META.items():
        series_map = meta.get("series_map") or {}
        imf_cfg = series_map.get("imf")
        if isinstance(imf_cfg, dict):
            results.append((metric_id, imf_cfg))
    return results


def main() -> None:
    metrics = _iter_imf_metrics()
    if not metrics:
        print("No IMF metrics configured.")
        return

    print("Refreshing IMF cache...")
    for metric_id, cfg in metrics:
        dataset = cfg.get("dataset")
        series_key = cfg.get("series_key")
        country_code = cfg.get("country_code", "CHN")
        start_year = cfg.get("start_year")
        end_year = cfg.get("end_year")
        if not dataset or not series_key:
            print(f"[skip] {metric_id}: missing dataset/series_key")
            continue
        rows = imf_sdmx.fetch_series(
            dataset,
            series_key,
            country_code,
            start_year=start_year,
            end_year=end_year,
            force_refresh=True,
        )
        print(f"[ok] {metric_id}: {len(rows)} rows")


if __name__ == "__main__":
    main()
