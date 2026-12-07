"""Measures for the Altrhein treasury operations control pack.

Every figure in the dashboards comes from a function here, and the tests in
tests/ check them against the planted issues and basic invariants.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data"
AS_OF = pd.Timestamp("2026-11-30")
AGE_BUCKETS = ["0–1 days", "2–5 days", "6–10 days", "over 10 days"]


def load() -> dict[str, pd.DataFrame]:
    dates = {"FactTrades": ["trade_date", "maturity"], "FactConfirmations": ["trade_date", "matched_date"],
             "FactPortfolioRecon": ["recon_date"], "FactNostroBreaks": ["open_date", "close_date"],
             "FactMarginCalls": ["call_date"], "FactSettlements": ["settle_date"], "FactCashflows": ["value_date"]}
    out = {}
    for f in DATA.glob("*.csv"):
        out[f.stem] = pd.read_csv(f, parse_dates=dates.get(f.stem, []))
    return out


def bday_age(start: pd.Series, asof: pd.Timestamp) -> pd.Series:
    return pd.Series(np.busday_count(start.values.astype("datetime64[D]"), np.datetime64(asof.date())), index=start.index)


def age_bucket(age: pd.Series) -> pd.Series:
    return pd.cut(age, [-1, 1, 5, 10, 10_000], labels=AGE_BUCKETS)


# Nostro reconciliation -------------------------------------------------------
def open_breaks(nb: pd.DataFrame, asof: pd.Timestamp = AS_OF) -> pd.DataFrame:
    m = (nb["open_date"] <= asof) & (nb["close_date"].isna() | (nb["close_date"] > asof))
    o = nb[m].copy()
    o["age_bd"] = bday_age(o["open_date"], asof)
    o["bucket"] = age_bucket(o["age_bd"])
    return o


def open_break_value_by_bucket(nb: pd.DataFrame) -> pd.DataFrame:
    days = pd.bdate_range(nb["open_date"].min(), AS_OF)
    rows = []
    for d in days:
        o = open_breaks(nb, d)
        s = o.groupby("bucket", observed=False)["amount_chf"].sum() / 1e6
        rows.append(s.rename(d))
    return pd.DataFrame(rows)


# Confirmations ---------------------------------------------------------------
def confirmed_within_t1(conf: pd.DataFrame) -> pd.Series:
    done = conf[conf["matched_date"].notna()]
    return (done["days_to_match"] <= 1).groupby(done["cpty"]).mean().mul(100).sort_values()


def confirmed_within_deadline(conf: pd.DataFrame, days: int = 2) -> pd.Series:
    """Share matched within the FinfraV Art. 95 deadline: two business days (three if concluded
    after 16:00, one more for complex trades or small counterparties). Trade times are not in the
    data, so the two-day deadline is applied to every trade."""
    done = conf[conf["matched_date"].notna()]
    return (done["days_to_match"] <= days).groupby(done["cpty"]).mean().mul(100).sort_values()


def unconfirmed_over_t1(conf: pd.DataFrame, asof: pd.Timestamp = AS_OF) -> pd.DataFrame:
    open_ = conf[conf["matched_date"].isna() | (conf["matched_date"] > asof)]
    age = bday_age(open_["trade_date"], asof)
    return open_[age > 1]


# Portfolio reconciliation ----------------------------------------------------
def recon_matrix(pr: pd.DataFrame) -> pd.DataFrame:
    return pr.groupby(["cpty", "recon_date"])["breaks"].sum().unstack("recon_date")


def recon_by_type(pr: pd.DataFrame, cpty: str | None = None) -> pd.Series:
    d = pr if cpty is None else pr[pr["cpty"] == cpty]
    return d.groupby("break_type")["breaks"].sum().sort_values()


# Margin calls ----------------------------------------------------------------
def margin_on_time(mc: pd.DataFrame) -> float:
    return float(mc["on_time"].mean() * 100)


def disputes_by_month(mc: pd.DataFrame) -> pd.DataFrame:
    d = mc[mc["disputed"]].copy()
    d["month"] = d["call_date"].dt.to_period("M").dt.to_timestamp()
    return d.groupby(["month", "cpty"])["amount_chf_m"].sum().unstack(fill_value=0)


# Settlement ------------------------------------------------------------------
def fail_rate_by_month(st: pd.DataFrame, cpty: str | None = None) -> pd.Series:
    d = st if cpty is None else st[st["cpty"] == cpty]
    return d.groupby(d["settle_date"].dt.to_period("M").dt.to_timestamp())["failed"].mean().mul(100)


def fails_by_reason(st: pd.DataFrame) -> pd.Series:
    return st[st["failed"]].groupby("fail_reason").size().sort_values()


# Cash ladder -----------------------------------------------------------------
def cash_ladder(cf: pd.DataFrame) -> pd.DataFrame:
    return cf.groupby(["value_date", "ccy"])["amount_chf_m"].sum().unstack(fill_value=0)


# Headline tiles --------------------------------------------------------------
def tiles(t: dict[str, pd.DataFrame]) -> dict[str, str]:
    ob = open_breaks(t["FactNostroBreaks"])
    unconf = unconfirmed_over_t1(t["FactConfirmations"])
    st = t["FactSettlements"]
    nov = st[st["settle_date"].dt.month == 11]
    return {
        "Open nostro breaks": f"{len(ob)}",
        "Open break value": f"CHF {ob['amount_chf'].sum()/1e6:.1f}m",
        "Unconfirmed > T+1": f"{len(unconf)}",
        "Margin calls on time": f"{margin_on_time(t['FactMarginCalls']):.1f}%",
        "Settlement fails, Nov": f"{nov['failed'].mean()*100:.1f}%",
    }
