from __future__ import annotations

import sys

from services.ingest.adapters.akshare_provider import list_akshare_functions


KEYWORDS = [
    "house",
    "price",
    "real_estate",
    "estate",
    "investment",
    "fixed_asset",
    "property",
    "realty",
    "china_real_estate",
    "housing",
    "yoy",
    "fangjia",
    "fang",
    "\u623f\u4ef7",
    "\u623f\u5730\u4ea7",
    "\u623f\u5730\u4ea7\u6295\u8d44",
    "\u56fa\u5b9a\u8d44\u4ea7",
]


def main() -> None:
    try:
        matches = list_akshare_functions(KEYWORDS)
    except Exception as exc:  # pragma: no cover
        print("akshare import failed:", exc)
        sys.exit(1)

    print("AkShare candidates (keyword match):")
    for name in matches:
        print(f"  - {name}")

    print("\nSuggested priority (macro_china/china first):")
    for name in matches:
        if "macro_china" in name or "china" in name:
            print(f"  - {name}")


if __name__ == "__main__":
    main()
