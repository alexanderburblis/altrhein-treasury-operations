"""Synthetic data for Altrhein Privatbank AG, a fictional Swiss private bank.

Treasury operations view: OTC derivatives (IRS, CCS, FX swaps), repo and
securities lending, confirmations, portfolio reconciliation with dealers,
nostro breaks, margin calls under CSAs and settlement fails.

Five issues are planted on purpose so the dashboards have something to find:
  1. Dealer C: CCS reset breaks in every weekly portfolio reconciliation from
     14 Sep 2026 until the reset calendar was corrected on 6 Nov 2026.
  2. Dealer F: confirmations match late (median three business days, a third within T+1).
  3. USD nostro: a duplicated incoming payment of USD 4.2m booked on
     14 Oct 2026, cleared on 27 Oct 2026.
  4. Dealer B: margin call disputes at each month-end from September.
  5. Custodian 2: securities-lending recalls fail in October 2026.

Run:  python src/generate_data.py   (writes CSV files to data/)
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

SEED = 20261207
START = pd.Timestamp("2026-07-01")
END = pd.Timestamp("2026-11-30")
AS_OF = END
DATA = Path(__file__).resolve().parents[1] / "data"

FX_TO_CHF = {"CHF": 1.0, "USD": 0.80, "EUR": 0.94, "GBP": 1.07}
DEALERS = [f"Dealer {c}" for c in "ABCDEFGH"]
CUSTODIANS = ["Custodian 1", "Custodian 2"]
CORRESPONDENTS = {"CHF": "SNB / SIC", "USD": "USD correspondent", "EUR": "EUR correspondent", "GBP": "GBP correspondent"}

DUPLICATE_USD = 4_200_000
DUPLICATE_OPEN = pd.Timestamp("2026-10-14")
DUPLICATE_CLOSE = pd.Timestamp("2026-10-27")
DEALER_C_START = pd.Timestamp("2026-09-14")
DEALER_C_FIX = pd.Timestamp("2026-11-06")


def bdays(start=START, end=END) -> pd.DatetimeIndex:
    return pd.bdate_range(start, end)


def counterparties() -> pd.DataFrame:
    rows = [{"cpty": d, "type": "Dealer", "csa": True} for d in DEALERS]
    rows += [{"cpty": c, "type": "Custodian", "csa": False} for c in CUSTODIANS]
    return pd.DataFrame(rows)


def trades(rng: np.random.Generator) -> pd.DataFrame:
    days = bdays()
    spec = {  # product: (count, currencies, notional range CHF m, tenor days range)
        "IRS": (130, ["CHF", "EUR", "USD"], (5, 60), (365, 3650)),
        "CCS": (95, ["USD", "EUR", "GBP"], (10, 120), (180, 1825)),
        "FX swap": (420, ["USD", "EUR", "GBP"], (5, 150), (7, 180)),
        "Repo": (160, ["CHF", "EUR", "USD"], (20, 250), (1, 90)),
        "Reverse repo": (190, ["CHF", "EUR", "USD"], (20, 300), (1, 90)),
        "SLB": (150, ["CHF", "EUR", "USD"], (2, 40), (5, 120)),
    }
    rows = []
    n = 0
    for product, (count, ccys, (lo, hi), (t_lo, t_hi)) in spec.items():
        for _ in range(count):
            n += 1
            td = days[rng.integers(0, len(days))]
            cpty = rng.choice(CUSTODIANS) if product == "SLB" else rng.choice(DEALERS)
            rows.append({
                "trade_id": f"T{n:05d}",
                "product": product,
                "cpty": cpty,
                "trade_date": td,
                "maturity": td + pd.Timedelta(days=int(rng.integers(t_lo, t_hi))),
                "ccy": rng.choice(ccys),
                "notional_chf_m": round(float(rng.uniform(lo, hi)), 1),
            })
    return pd.DataFrame(rows).sort_values("trade_date").reset_index(drop=True)


def confirmations(rng: np.random.Generator, tr: pd.DataFrame) -> pd.DataFrame:
    otc = tr[tr["product"].isin(["IRS", "CCS", "FX swap"])].copy()
    lags = []
    for cpty in otc["cpty"]:
        if cpty == "Dealer F":
            lags.append(int(rng.choice([0, 1, 1, 2, 3, 3, 4, 5, 6])))
        else:
            lags.append(int(rng.choice([0, 0, 0, 1, 1, 1, 2], p=[.3, .2, .15, .12, .1, .08, .05])))
    otc["days_to_match"] = lags
    otc["matched_date"] = [td + pd.offsets.BDay(l) for td, l in zip(otc["trade_date"], lags)]
    otc.loc[otc["matched_date"] > AS_OF, "matched_date"] = pd.NaT
    return otc[["trade_id", "product", "cpty", "trade_date", "matched_date", "days_to_match"]]


def portfolio_recon(rng: np.random.Generator, tr: pd.DataFrame) -> pd.DataFrame:
    fridays = pd.date_range(START, END, freq="W-FRI")
    otc = tr[tr["product"].isin(["IRS", "CCS", "FX swap"])]
    rows = []
    for d in fridays:
        live = otc[(otc["trade_date"] <= d) & (otc["maturity"] >= d)]
        for cpty in DEALERS:
            n = int((live["cpty"] == cpty).sum())
            b = {
                "Notional": int(rng.poisson(0.15)),
                "Rate / reset": int(rng.poisson(0.2)),
                "Maturity": int(rng.poisson(0.1)),
                "Missing trade": int(rng.poisson(0.15)),
                "MTM outside tolerance": int(rng.poisson(0.3)),
            }
            if cpty == "Dealer C" and DEALER_C_START <= d < DEALER_C_FIX:
                ccs_live = int(((live["cpty"] == cpty) & (live["product"] == "CCS")).sum())
                b["Rate / reset"] += max(4, ccs_live // 2)
            for btype, count in b.items():
                rows.append({"recon_date": d, "cpty": cpty, "trades_compared": n,
                             "break_type": btype, "breaks": count})
    return pd.DataFrame(rows)


def nostro_breaks(rng: np.random.Generator) -> pd.DataFrame:
    days = bdays()
    reasons = ["Timing", "Bank fees", "Unmatched receipt", "Amount difference"]
    rows = []
    n = 0
    for d in days:
        for ccy in FX_TO_CHF:
            for _ in range(int(rng.poisson(1.6 if ccy in ("CHF", "USD") else 0.9))):
                n += 1
                reason = rng.choice(reasons, p=[.55, .2, .15, .1])
                age = int(rng.choice([0, 1, 1, 2, 3, 4, 6, 8], p=[.3, .25, .15, .1, .08, .06, .04, .02]))
                amt_ccy = float(rng.lognormal(10.5, 1.2))
                if reason == "Bank fees":
                    amt_ccy = float(rng.uniform(50, 2500))
                rows.append({"break_id": f"N{n:05d}", "ccy": ccy, "nostro": CORRESPONDENTS[ccy],
                             "open_date": d, "close_date": d + pd.offsets.BDay(age),
                             "reason": reason, "amount_ccy": round(amt_ccy, 2)})
    n += 1
    rows.append({"break_id": f"N{n:05d}", "ccy": "USD", "nostro": CORRESPONDENTS["USD"],
                 "open_date": DUPLICATE_OPEN, "close_date": DUPLICATE_CLOSE,
                 "reason": "Duplicate receipt", "amount_ccy": float(DUPLICATE_USD)})
    df = pd.DataFrame(rows)
    df.loc[df["close_date"] > AS_OF, "close_date"] = pd.NaT
    df["amount_chf"] = (df["amount_ccy"] * df["ccy"].map(FX_TO_CHF)).round(2)
    return df


def margin_calls(rng: np.random.Generator) -> pd.DataFrame:
    days = bdays()
    month_ends = set(pd.date_range(START, END, freq="BME"))
    rows = []
    for d in days:
        for cpty in DEALERS:
            planted = cpty == "Dealer B" and d in month_ends and d >= pd.Timestamp("2026-09-01")
            if planted or rng.random() < 0.55:
                direction = rng.choice(["Issued", "Received"])
                amount = round(float(rng.lognormal(14.2, 0.8)) / 1e6, 2)
                on_time = bool(rng.random() < 0.96)
                disputed = bool(rng.random() < 0.03)
                if disputed:
                    amount = round(min(amount, 1.5), 2)  # routine disputes are small
                if planted:
                    disputed, amount = True, round(float(rng.uniform(6.5, 9.5)), 2)
                rows.append({"call_date": d, "cpty": cpty, "direction": direction,
                             "amount_chf_m": amount, "on_time": on_time, "disputed": disputed})
    return pd.DataFrame(rows)


def settlements(rng: np.random.Generator, tr: pd.DataFrame) -> pd.DataFrame:
    sec = tr[tr["product"].isin(["Repo", "Reverse repo", "SLB"])].copy()
    events = []
    for _, t in sec.iterrows():
        for leg, date in (("Start", t["trade_date"]), ("End / recall", t["maturity"])):
            if date > AS_OF:
                continue
            d = date if date.weekday() < 5 else date + pd.offsets.BDay(1)
            p_fail = 0.025
            if t["cpty"] == "Custodian 2" and leg == "End / recall" and d.month == 10:
                p_fail = 0.45
            failed = bool(rng.random() < p_fail)
            reason = ""
            if failed:
                reason = "Late return by custodian" if p_fail > 0.4 else rng.choice(
                    ["Insufficient securities", "SSI mismatch", "Late instruction"])
            events.append({"trade_id": t["trade_id"], "product": t["product"], "cpty": t["cpty"],
                           "leg": leg, "settle_date": d, "notional_chf_m": t["notional_chf_m"],
                           "failed": failed, "fail_reason": reason})
    return pd.DataFrame(events)


def cashflows(rng: np.random.Generator) -> pd.DataFrame:
    days = pd.bdate_range(AS_OF + pd.offsets.BDay(1), periods=10)
    rows = []
    for d in days:
        for product, scale in (("CCS exchange", 60), ("FX swap far leg", 90), ("IRS coupon", 6), ("Repo maturity", 120)):
            for ccy in ("CHF", "USD", "EUR", "GBP"):
                if rng.random() < 0.45:
                    rows.append({"value_date": d, "product": product, "ccy": ccy,
                                 "amount_chf_m": round(float(rng.normal(0, scale)), 1)})
    return pd.DataFrame(rows)


def main() -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(SEED)
    tr = trades(rng)
    tables = {
        "DimCounterparty": counterparties(),
        "FactTrades": tr,
        "FactConfirmations": confirmations(rng, tr),
        "FactPortfolioRecon": portfolio_recon(rng, tr),
        "FactNostroBreaks": nostro_breaks(rng),
        "FactMarginCalls": margin_calls(rng),
        "FactSettlements": settlements(rng, tr),
        "FactCashflows": cashflows(rng),
    }
    DATA.mkdir(exist_ok=True)
    for name, df in tables.items():
        df.to_csv(DATA / f"{name}.csv", index=False)
    return tables


if __name__ == "__main__":
    for k, v in main().items():
        print(f"{k:22s} {len(v):6d} rows")
