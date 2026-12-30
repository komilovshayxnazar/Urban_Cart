"""T4: read one POS file into valid rows and rejects."""
from __future__ import annotations

import csv
import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import parsing

_SPACE_RE = re.compile(r"\s+")
_CENT = Decimal("0.01")
_ONE = Decimal("1")


@dataclass
class Batch:
    """The result of reading one POS file (given: don't change it)."""
    file_name: str
    rows: list[dict] = field(default_factory=list)       # valid, de-duplicated lines
    rejects: list[tuple[int, str]] = field(default_factory=list)   # (line_number, reason)
    rows_read: int = 0
    duplicates: int = 0


def load_catalog(landing_dir) -> dict[str, str]:
    """sku -> unit ('pcs' or 'kg'). Given."""
    with open(Path(landing_dir) / "catalog" / "products.csv", newline="", encoding="utf-8") as f:
        return {r["sku"].strip().upper(): r["unit"].strip() for r in csv.DictReader(f)}


def read_sales_file(path, business_date: dt.date, catalog: dict[str, str]) -> Batch:
    """T4. Read one POS file: valid de-duplicated rows, rejects with line numbers (DATASET.md §2)."""
    file_path = Path(path)
    batch = Batch(file_name=file_path.name)
    seen: set[tuple[str, int]] = set()

    with file_path.open(encoding="utf-8", newline="") as f:
        header = f.readline()
        if not header:
            return batch
        delimiter = ";" if ";" in header else ","
        f.seek(0)
        reader = csv.DictReader(f, delimiter=delimiter)

        for file_line_no, row in enumerate(reader, start=2):
            batch.rows_read += 1

            # 1. BAD_TIMESTAMP
            try:
                sold_at = parsing.parse_sold_at((row.get("sold_at") or "").strip())
            except ValueError:
                batch.rejects.append((file_line_no, "BAD_TIMESTAMP"))
                continue

            # 2. WRONG_DATE
            if parsing.business_date_of(sold_at) != business_date:
                batch.rejects.append((file_line_no, "WRONG_DATE"))
                continue

            # 3. UNKNOWN_SKU
            sku = _SPACE_RE.sub("", row.get("sku") or "").upper()
            unit = catalog.get(sku)
            if unit is None:
                batch.rejects.append((file_line_no, "UNKNOWN_SKU"))
                continue

            # 4. BAD_QTY
            try:
                qty = parsing.parse_qty((row.get("qty") or "").strip(), unit)
            except ValueError:
                batch.rejects.append((file_line_no, "BAD_QTY"))
                continue

            # 5. BAD_PRICE
            try:
                unit_price = parsing.parse_price((row.get("unit_price") or "").strip())
            except ValueError:
                batch.rejects.append((file_line_no, "BAD_PRICE"))
                continue

            # 6. BAD_DISCOUNT
            try:
                discount = parsing.parse_discount(row.get("discount") or "")
            except ValueError:
                batch.rejects.append((file_line_no, "BAD_DISCOUNT"))
                continue

            receipt_id = (row.get("receipt_id") or "").strip()
            line_no = int((row.get("line_no") or "").strip())
            payment = (row.get("payment") or "").strip().upper()

            key = (receipt_id, line_no)
            if key in seen:
                batch.duplicates += 1
                continue
            seen.add(key)

            amount = (qty * unit_price * (_ONE - discount)).quantize(_CENT, rounding=ROUND_HALF_UP)

            batch.rows.append(
                {
                    "receipt_id": receipt_id,
                    "line_no": line_no,
                    "sold_at": sold_at,
                    "sku": sku,
                    "qty": qty,
                    "unit_price": unit_price,
                    "discount": discount,
                    "amount": amount,
                    "payment": payment,
                }
            )

    return batch
