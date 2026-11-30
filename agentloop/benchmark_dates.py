"""Strict calendar-date semantics; never guess locale, serial numbers or timezones."""
import re
from datetime import date, datetime, time

import pandas as pd


def calendar_date(value):
    if value is None or pd.isna(value):
        raise ValueError("Missing calendar date")
    if isinstance(value, datetime):
        if value.tzinfo is not None or value.time() != time(0):
            raise ValueError("Non-midnight or timezone-aware timestamp is not a date-only value")
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value).isoformat()
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]00:00:00(?:\.0+)?", value):
        return calendar_date(datetime.fromisoformat(value))
    raise ValueError("Expected an ISO calendar date or a native date at midnight")


def date_storage_matches(value, storage_type):
    if pd.isna(value):
        return True  # Null acceptance is checked independently.
    if storage_type == "text":
        return isinstance(value, str)
    if storage_type == "native_date":
        return isinstance(value, date)
    raise ValueError("Unknown explicit date storage type")
