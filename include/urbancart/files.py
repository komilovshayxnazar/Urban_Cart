"""T1-T2: find the POS files of a business day and decide whether enough stores have arrived."""
from __future__ import annotations

import csv
import datetime as dt
import re
from pathlib import Path

SALES_FILE_RE = re.compile(
    r"(?P<store>[A-Za-z0-9]+?)(?:_v(?P<version>\d+))?\.csv",
    re.IGNORECASE,
)


def list_sales_files(landing_dir, business_date: dt.date) -> dict[str, Path]:
    """T1. {store_id: path} of the files that count for this business day (DATASET.md §2)."""
    day_dir = Path(landing_dir) / "sales" / business_date.isoformat()
    if not day_dir.is_dir():
        return {}

    best: dict[str, tuple[int, Path]] = {}
    for path in sorted(day_dir.iterdir()):
        match = SALES_FILE_RE.fullmatch(path.name)
        if not match or not path.is_file() or path.stat().st_size == 0:
            continue
        store_id = match["store"].upper()
        version = int(match["version"] or 1)
        if store_id not in best or version > best[store_id][0]:
            best[store_id] = (version, path)

    return {store_id: path for store_id, (_, path) in best.items()}


def expected_stores(landing_dir, business_date: dt.date) -> list[str]:
    """T2. Sorted ids of the stores that are open on this business day (landing/stores.csv)."""
    stores_path = Path(landing_dir) / "stores.csv"
    expected: list[str] = []
    with stores_path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            opened = dt.date.fromisoformat(row["opened_on"].strip())
            closed_raw = row["closed_on"].strip()
            closed = dt.date.fromisoformat(closed_raw) if closed_raw else None
            if opened <= business_date and (closed is None or business_date < closed):
                expected.append(row["store_id"].strip().upper())
    return sorted(expected)


def sales_ready(landing_dir, business_date: dt.date, min_share: float) -> bool:
    """T2. True when files from at least `min_share` of the expected stores have arrived."""
    expected = set(expected_stores(landing_dir, business_date))
    if not expected:
        return True
    present = expected & list_sales_files(landing_dir, business_date).keys()
    return len(present) / len(expected) >= min_share
