"""T3: parse the POS values. Every function raises ValueError for a value it can't accept."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Tashkent")

_ISO_SPACE_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_EU_SPACE_RE = re.compile(r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}:\d{2}$")
_ISO_TZ_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$")
_NUMBER_RE = re.compile(r"^-?\d+(?:[.,]\d+)?$")


def parse_sold_at(text: str) -> dt.datetime:
    """'2026-12-05 14:40:47', '05.12.2026 14:40:47' (Tashkent), '2026-12-05T09:40:47Z',
    '2026-12-05T14:40:47+05:00'  ->  timezone-aware datetime in Asia/Tashkent."""
    if not isinstance(text, str):
        raise ValueError(f"Expected string for sold_at, got {type(text).__name__}")
    s = text.strip()
    if _ISO_SPACE_RE.fullmatch(s):
        return dt.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
    if _EU_SPACE_RE.fullmatch(s):
        return dt.datetime.strptime(s, "%d.%m.%Y %H:%M:%S").replace(tzinfo=TZ)
    if _ISO_TZ_RE.fullmatch(s):
        iso = f"{s[:-1]}+00:00" if s.endswith("Z") else s
        return dt.datetime.fromisoformat(iso).astimezone(TZ)
    raise ValueError(f"Invalid sold_at timestamp: {text!r}")


def business_date_of(ts: dt.datetime) -> dt.date:
    """The business day of a timestamp: it runs from 04:00 to 03:59:59 next day, Tashkent time."""
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=TZ)
    return (ts.astimezone(TZ) - dt.timedelta(hours=4)).date()


def parse_decimal(text: str) -> Decimal:
    """'12500' -> 12500, '0,848' -> 0.848, '-2' -> -2. Anything else -> ValueError."""
    if not isinstance(text, str) or not _NUMBER_RE.fullmatch(text):
        raise ValueError(f"Invalid decimal value: {text!r}")
    return Decimal(text.replace(",", "."))


def parse_qty(text: str, unit: str) -> Decimal:
    """Not 0; a whole number when unit == 'pcs'. Negative = refund."""
    qty = parse_decimal(text)
    if qty == 0:
        raise ValueError("Quantity cannot be 0")
    if unit == "pcs":
        if qty != qty.to_integral_value():
            raise ValueError(f"Quantity for pcs must be a whole number: {text!r}")
    elif unit != "kg":
        raise ValueError(f"Unknown unit: {unit!r}")
    return qty


def parse_price(text: str) -> Decimal:
    """Greater than 0."""
    price = parse_decimal(text)
    if price <= 0:
        raise ValueError(f"Price must be greater than 0: {text!r}")
    return price


def parse_discount(text: str) -> Decimal:
    """'' -> 0, '0.15' / '0,15' / '15%' -> 0.15. Must be >= 0 and < 1."""
    if not isinstance(text, str):
        raise ValueError(f"Expected string for discount, got {type(text).__name__}")
    s = text.strip()
    if s == "":
        return Decimal("0")
    if s.endswith("%"):
        discount = parse_decimal(s[:-1]) / Decimal("100")
    else:
        discount = parse_decimal(s)
    if not (Decimal("0") <= discount < Decimal("1")):
        raise ValueError(f"Discount must be in [0, 1): {text!r}")
    return discount
