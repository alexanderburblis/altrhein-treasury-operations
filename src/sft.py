"""Securities financing: repo / reverse repo and securities lending and borrowing."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from calendars import act360


@dataclass
class Repo:
    """Classic repo. Altrhein is the cash taker in a repo and the cash lender in a reverse repo."""
    trade_id: str
    cpty: str
    reverse: bool
    collateral_mv: float     # market value of the bonds at start (dirty)
    haircut: float           # e.g. 0.02
    rate: float              # repo rate, ACT/360
    start: date
    end: date

    @property
    def purchase_price(self) -> float:
        return self.collateral_mv * (1 - self.haircut)

    @property
    def repurchase_price(self) -> float:
        return self.purchase_price * (1 + self.rate * act360(self.start, self.end))

    def margin_maintenance(self, valuation: date, collateral_mv_now: float, threshold: float = 0.0) -> dict:
        """Margin needed so that collateral (after haircut) still covers cash plus accrued repo interest.

        Positive = the cash lender calls more collateral (or cash) from the cash taker.
        """
        exposure = self.purchase_price * (1 + self.rate * act360(self.start, valuation))
        cover = collateral_mv_now * (1 - self.haircut)
        gap = exposure - cover
        call = gap if abs(gap) > threshold else 0.0
        lender = "Altrhein" if self.reverse else self.cpty
        return {"exposure": exposure, "collateral_after_haircut": cover, "margin_call": call,
                "called_by": lender if call > 0 else (self.cpty if self.reverse else "Altrhein") if call < 0 else "-"}


@dataclass
class SecLoan:
    """Altrhein lends securities against cash or bond collateral."""
    trade_id: str
    cpty: str
    shares: int
    price: float
    collateral_margin: float   # 1.02 to 1.05
    fee_bp: float              # lending fee, bp p.a. on loan value, ACT/360
    start: date

    @property
    def loan_value(self) -> float:
        return self.shares * self.price

    @property
    def required_collateral(self) -> float:
        return self.loan_value * self.collateral_margin

    def fee_accrued(self, to: date) -> float:
        return self.loan_value * self.fee_bp / 10_000 * act360(self.start, to)

    def remargin(self, price_now: float, collateral_held: float) -> float:
        """Positive = borrower posts more collateral; negative = lender returns the excess."""
        return self.shares * price_now * self.collateral_margin - collateral_held

    def manufactured_dividend(self, dividend_per_share: float) -> float:
        """The borrower owns the shares over the record date and pays the lender the equivalent dividend."""
        return self.shares * dividend_per_share
