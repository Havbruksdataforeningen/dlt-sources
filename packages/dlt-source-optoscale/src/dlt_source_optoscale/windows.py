"""Which days a request asks for. A route answers only so many days at a time."""

from collections.abc import Iterator
from datetime import date, timedelta

Window = tuple[date, date]
"""The first and the last day asked for, both included."""


def split(first: date, last: date, days: int) -> Iterator[Window]:
    """`first` to `last` in windows of at most `days`, the earliest first."""
    while first <= last:
        to = min(first + timedelta(days=days - 1), last)
        yield first, to
        first = to + timedelta(days=1)


def back_from(last: date, earliest: date, days: int) -> Iterator[Window]:
    """The window of `days` that ends on `last`, then the one before it, and so on back to `earliest`."""
    while True:
        first = max(last - timedelta(days=days - 1), earliest)
        yield first, last
        if first <= earliest:
            return
        last = first - timedelta(days=1)


def clip(first: date, last: date, from_date: str | None, to_date: str | None) -> Window:
    """The days from `first` to `last` that are inside a window the caller chose. Either end may be left open."""
    start = max(first, date.fromisoformat(from_date)) if from_date else first
    end = min(last, date.fromisoformat(to_date)) if to_date else last
    return start, end


def first_day_to_read(first: date, last: date, read: dict[str, str] | None, lookback_days: int) -> date:
    """Where a series that is not read whole starts, given the days it has `read` before.

    A first contact reads every day, and so does a first day that has moved backwards. After that a run starts
    `lookback_days` before the last day it has read. What Optoscale changes further back than that is not seen.
    """
    if not read or first < date.fromisoformat(read["from"]):
        return first
    return max(first, min(date.fromisoformat(read["to"]), last) - timedelta(days=lookback_days))
