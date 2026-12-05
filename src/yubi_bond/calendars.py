"""Business-day calendar and adjustment conventions."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum


class BusinessDayConvention(str, Enum):
    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"


@dataclass(frozen=True)
class Calendar:
    """Saturday/Sunday weekend plus an explicit holiday set (hashable, so cache-safe)."""

    holidays: frozenset = frozenset()

    def is_business_day(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def adjust(self, d: date, bdc: BusinessDayConvention) -> date:
        if bdc is BusinessDayConvention.UNADJUSTED or self.is_business_day(d):
            return d
        if bdc is BusinessDayConvention.PRECEDING:
            return self._roll(d, -1)
        fwd = self._roll(d, 1)
        if bdc is BusinessDayConvention.FOLLOWING:
            return fwd
        # MODIFIED_FOLLOWING: never cross into the next month
        return fwd if fwd.month == d.month else self._roll(d, -1)

    def add_business_days(self, d: date, n: int) -> date:
        if n < 0:
            raise ValueError("n must be >= 0")
        cur = d
        while n > 0:
            cur += timedelta(days=1)
            if self.is_business_day(cur):
                n -= 1
        return cur

    def _roll(self, d: date, step: int) -> date:
        cur = d
        while not self.is_business_day(cur):
            cur += timedelta(days=step)
        return cur
