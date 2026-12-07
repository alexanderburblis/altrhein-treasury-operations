"""Cash-flow engines for the derivatives the desk services: IRS, CCS and CDS.

All rates are synthetic. The point is the mechanics the desk checks every
morning: which fixing feeds which coupon, how a compounded-in-arrears rate is
built, what a notional exchange or an MTM reset pays, and what a CDS premium is.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import math

import numpy as np

from calendars import (act360, add_business_days, business_days, cds_roll_dates, following,
                       is_business_day, modified_following, thirty360)

SEED = 20261207


# Synthetic overnight fixings -------------------------------------------------
def synthetic_fixings(index: str, start: date, end: date) -> dict[date, float]:
    """Daily overnight fixings in decimal, published on business days of the index calendar.

    Levels are synthetic but plausible for 2025-26: SARON slightly below zero after
    the SNB cut to 0%, EUR STR near 2%, SOFR near 3.9%.
    """
    cal, level, vol = {"SARON": ("CH", -0.0004, 0.00008),
                       "ESTR": ("TARGET", 0.0192, 0.00005),
                       "SOFR": ("US", 0.0388, 0.00015)}[index]
    rng = np.random.default_rng(SEED + sum(map(ord, index)))
    out, d = {}, start
    while d <= end:
        if is_business_day(d, cal):
            out[d] = round(level + float(rng.normal(0, vol)), 6)
        d += timedelta(1)
    return out


def compounded_in_arrears(fixings: dict[date, float], start: date, end: date, cal: str,
                          shift: int = 2) -> tuple[float, list[dict]]:
    """Compounded overnight rate for [start, end) with an observation shift of `shift` business days.

    With an observation shift both the fixing and its day weight come from the shifted
    observation period, so the rate is known `shift` days before the payment date.
    Returns the annualised rate (ACT/360) and the daily table used to build it.
    """
    obs_start = add_business_days(start, -shift, cal)
    obs_end = add_business_days(end, -shift, cal)
    days = business_days(obs_start, obs_end, cal)
    growth, rows = 1.0, []
    for i, d in enumerate(days):
        nxt = days[i + 1] if i + 1 < len(days) else obs_end
        n = (nxt - d).days
        r = fixings[d]
        growth *= 1 + r * n / 360
        rows.append({"obs_date": d, "fixing": r, "days": n, "growth": growth})
    total_days = (obs_end - obs_start).days
    return (growth - 1) * 360 / total_days, rows


# Interest rate swap ----------------------------------------------------------
@dataclass
class IRS:
    trade_id: str
    cpty: str
    notional: float
    ccy: str
    fixed_rate: float
    receive_fixed: bool
    start: date
    maturity: date
    index: str = "SARON"
    cal: str = "CH"

    def periods(self) -> list[tuple[date, date]]:
        """Annual periods, unadjusted roll on the start day, modified following."""
        out, y = [], 0
        while True:
            s = self.start.replace(year=self.start.year + y)
            e = self.start.replace(year=self.start.year + y + 1)
            if s >= self.maturity:
                break
            out.append((modified_following(s, self.cal), modified_following(min(e, self.maturity), self.cal)))
            y += 1
        return out

    def period_cashflow(self, start: date, end: date, fixings: dict[date, float]) -> dict:
        fixed = self.notional * self.fixed_rate * thirty360(start, end)
        rate, rows = compounded_in_arrears(fixings, start, end, self.cal)
        floating = self.notional * rate * act360(start, end)
        sign = 1 if self.receive_fixed else -1
        return {"trade_id": self.trade_id, "period_start": start, "period_end": end,
                "payment_date": end, "fixed_amount": round(fixed, 2),
                "compounded_rate": rate, "floating_amount": round(floating, 2),
                "net_to_altrhein": round(sign * (fixed - floating), 2),
                "rate_known_on": add_business_days(end, -2, self.cal), "fixing_days": len(rows)}


# Cross-currency swap ---------------------------------------------------------
@dataclass
class CCS:
    """Altrhein receives USD SOFR on the USD notional and pays CHF SARON + spread."""
    trade_id: str
    cpty: str
    chf_notional: float
    fx_at_trade: float          # CHF per USD at inception
    start: date
    maturity: date
    spread: float = 0.0
    mtm_resetting: bool = False

    def schedule(self, fx_path: dict[date, float], fixings_usd: dict[date, float],
                 fixings_chf: dict[date, float]) -> list[dict]:
        """Quarterly flows from Altrhein's view (+ = receive). USD amounts converted at the date's FX.

        On an MTM-resetting CCS the USD notional is reset each period to CHF notional / FX,
        and the change in USD notional is exchanged at the reset date.
        """
        usd_notional = self.chf_notional / self.fx_at_trade
        flows = [{"date": self.start, "type": "Initial exchange", "usd": -usd_notional,
                  "chf": +self.chf_notional}]
        d = self.start
        while d < self.maturity:
            nxt = min(_add_months(d, 3), self.maturity)
            s, e = modified_following(d, "CH"), modified_following(nxt, "CH")
            r_usd, _ = compounded_in_arrears(fixings_usd, s, e, "US")
            r_chf, _ = compounded_in_arrears(fixings_chf, s, e, "CH")
            flows.append({"date": e, "type": "Interest", "usd": usd_notional * r_usd * act360(s, e),
                          "chf": -self.chf_notional * (r_chf + self.spread) * act360(s, e)})
            if self.mtm_resetting and nxt < self.maturity:
                new_usd = self.chf_notional / fx_path[e]
                # a larger USD notional means Altrhein lends more USD: it pays the increase
                flows.append({"date": e, "type": "MTM notional reset", "usd": -(new_usd - usd_notional), "chf": 0.0})
                usd_notional = new_usd
            d = nxt
        flows.append({"date": modified_following(self.maturity, "CH"), "type": "Final exchange",
                      "usd": usd_notional, "chf": -self.chf_notional})
        for f in flows:
            f["usd"], f["chf"] = round(f["usd"], 2), round(f["chf"], 2)
        return flows


def _add_months(d: date, m: int) -> date:
    y, mo = divmod(d.month - 1 + m, 12)
    return date(d.year + y, mo + 1, min(d.day, 28))


# Credit default swap ---------------------------------------------------------
@dataclass
class CDS:
    """Single-name CDS, standard coupon (100 or 500 bp), quarterly ACT/360 on IMM dates."""
    trade_id: str
    cpty: str
    reference: str
    notional: float
    coupon: float
    buy_protection: bool
    trade_date: date
    maturity: date
    recovery: float = 0.40
    cal: str = "TARGET"

    def premium_schedule(self) -> list[dict]:
        rolls = [following(d, self.cal) for d in cds_roll_dates(self.trade_date.year - 1, self.maturity.year)]
        rolls = [d for d in rolls if d <= following(self.maturity, self.cal)]
        accrual_start = max(d for d in rolls if d <= self.trade_date)
        out = []
        for pay in [d for d in rolls if d > self.trade_date]:
            end = pay
            last = pay == rolls[-1]
            days = (end - accrual_start).days + (1 if last else 0)  # last period includes maturity day
            amt = self.notional * self.coupon * days / 360
            sign = -1 if self.buy_protection else 1
            out.append({"trade_id": self.trade_id, "accrual_start": accrual_start, "payment_date": pay,
                        "days": days, "premium": round(sign * amt, 2)})
            accrual_start = pay
        return out

    def upfront(self, par_spread: float, discount_rate: float, valuation: date) -> float:
        """Points upfront for a standard-coupon CDS: (spread - coupon) x risky annuity x notional.

        Flat hazard rate lambda = spread / (1 - R); risky annuity summed over the quarterly premium dates.
        Positive = protection buyer pays.
        """
        lam = par_spread / (1 - self.recovery)
        annuity = 0.0
        prev = valuation
        for row in self.premium_schedule():
            t = (row["payment_date"] - valuation).days / 365
            if t <= 0:
                continue
            annuity += (row["payment_date"] - prev).days / 360 * math.exp(-(discount_rate + lam) * t)
            prev = row["payment_date"]
        return (par_spread - self.coupon) * annuity * self.notional
