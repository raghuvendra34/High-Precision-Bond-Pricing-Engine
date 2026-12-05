"""Term sheet: an immutable, validated, hashable fixed-rate bond definition."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .calendars import BusinessDayConvention, Calendar
from .daycount import DayCount


@dataclass(frozen=True)
class Bond:
    isin: str
    coupon_rate: Decimal            # annual, as a fraction (0.0725 = 7.25%)
    frequency: int                  # coupons per year: 1, 2, 4 or 12
    issue_date: date
    maturity_date: date
    day_count: DayCount
    bdc: BusinessDayConvention = BusinessDayConvention.MODIFIED_FOLLOWING
    redemption: Decimal = Decimal(100)   # per 100 face
    eom: bool = False
    calendar: Calendar = field(default_factory=Calendar)

    def __post_init__(self):
        if not isinstance(self.coupon_rate, Decimal) or not isinstance(self.redemption, Decimal):
            raise TypeError("coupon_rate and redemption must be Decimal (no binary floats in term sheets)")
        if not self.coupon_rate.is_finite() or not (Decimal(0) <= self.coupon_rate < Decimal(1)):
            raise ValueError("coupon_rate must be in [0, 1)")
        if not self.redemption.is_finite() or self.redemption <= 0:
            raise ValueError("redemption must be > 0")
        if self.frequency not in (1, 2, 4, 12):
            raise ValueError("frequency must be 1, 2, 4 or 12")
        if self.maturity_date <= self.issue_date:
            raise ValueError("maturity must be after issue")

    @classmethod
    def from_dict(cls, d: dict, calendars: dict | None = None) -> "Bond":
        cal = Calendar()
        if d.get("calendar") and calendars:
            cal = calendars[d["calendar"]]
        return cls(
            isin=str(d["isin"]),
            coupon_rate=Decimal(str(d["coupon_rate"])),
            frequency=int(d["frequency"]),
            issue_date=date.fromisoformat(d["issue_date"]),
            maturity_date=date.fromisoformat(d["maturity_date"]),
            day_count=DayCount(d["day_count"]),
            bdc=BusinessDayConvention(d.get("bdc", "MODIFIED_FOLLOWING")),
            redemption=Decimal(str(d.get("redemption", "100"))),
            eom=bool(d.get("eom", False)),
            calendar=cal,
        )
