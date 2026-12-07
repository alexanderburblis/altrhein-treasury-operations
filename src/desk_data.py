"""The desk on one day: Tuesday 1 December 2026.

Builds the snapshot the treasury operations desk works from in the morning: CSAs, the OTC
book with Altrhein's and each dealer's valuation, collateral held, today's margin calls,
the dispute log, the trade-level portfolio reconciliation, lifecycle events for today and
tomorrow, cash by currency and the FinfraG control status. Everything is synthetic.

Run:  python src/desk_data.py   (writes CSV files to data/desk/)
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from calendars import add_business_days, business_days_between
from collateral import CSA, Holding, collateral_value, dispute_split, variation_margin
from finfrag import control_table
from instruments import IRS, synthetic_fixings
from recon import compression_required, finfrag_frequency, reconcile

SEED = 20261201
DESK_DAY = date(2026, 12, 1)
TOMORROW = add_business_days(DESK_DAY, 1)
OUT = Path(__file__).resolve().parents[1] / "data" / "desk"
DEALERS = [f"Dealer {c}" for c in "ABCDEFGH"]

# The worked example: Dealer D -------------------------------------------------------
EXAMPLE_CPTY = "Dealer D"
EXAMPLE_MTM = 4_372_400.0
EXAMPLE_HOLDINGS = [Holding("CHF cash", None, 1_497_000.0),
                    Holding("Swiss Confederation bond", "1-5y", 2_350_000.0)]
EXAMPLE_IRS = IRS("D-IRS-07", EXAMPLE_CPTY, 12_000_000, "CHF", 0.021, True,
                  date(2023, 12, 1), date(2030, 12, 1))
TRADE_TOLERANCE = 25_000.0

CSAS = {
    "Dealer A": CSA("Dealer A", mta=500_000, rounding=100_000, mtm_tolerance=250_000),
    "Dealer B": CSA("Dealer B", mta=250_000, rounding=10_000),
    "Dealer C": CSA("Dealer C", mta=250_000, rounding=10_000),
    "Dealer D": CSA("Dealer D", mta=250_000, rounding=10_000),
    "Dealer E": CSA("Dealer E", mta=500_000, rounding=50_000, mtm_tolerance=150_000),
    "Dealer F": CSA("Dealer F", mta=250_000, rounding=10_000),
    "Dealer G": CSA("Dealer G", mta=250_000, rounding=10_000),
    "Dealer H": CSA("Dealer H", mta=250_000, rounding=10_000, mtm_tolerance=150_000),
}
OUTSTANDING = {"Dealer A": 512, "Dealer B": 140, "Dealer C": 88, "Dealer D": 14,
               "Dealer E": 61, "Dealer F": 44, "Dealer G": 37, "Dealer H": 26}


def example_irs_coupon() -> dict:
    fx = synthetic_fixings("SARON", date(2025, 11, 1), date(2026, 12, 31))
    return EXAMPLE_IRS.period_cashflow(date(2025, 12, 1), date(2026, 12, 1), fx)


def ccs_e0044() -> list[dict]:
    """MTM-resetting USD/CHF CCS with Dealer E; its 2 December flows feed the lifecycle calendar."""
    from calendars import following
    from instruments import CCS
    usd = synthetic_fixings("SOFR", date(2026, 8, 1), date(2027, 9, 30))
    chf = synthetic_fixings("SARON", date(2026, 8, 1), date(2027, 9, 30))
    fx = {following(date(2026, 12, 2)): 0.8020, following(date(2027, 3, 2)): 0.8180, following(date(2027, 6, 2)): 0.7950}
    c = CCS("E-0044", "Dealer E", 20_000_000, 0.8100, date(2026, 9, 2), date(2027, 9, 2), spread=0.0010, mtm_resetting=True)
    return c.schedule(fx, usd, chf)


def _book(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    mix = [("IRS", "CHF", 0.30), ("IRS", "EUR", 0.10), ("IRS", "USD", 0.08), ("CCS", "USD", 0.08),
           ("CCS", "EUR", 0.04), ("FX swap", "USD", 0.22), ("FX forward", "EUR", 0.16), ("CDS", "EUR", 0.02)]
    p = np.array([m[2] for m in mix]); p /= p.sum()
    for cpty, n in OUTSTANDING.items():
        if cpty == EXAMPLE_CPTY:
            continue
        for i in range(n):
            prod, ccy, _ = mix[rng.choice(len(mix), p=p)]
            mat = pd.Timestamp(DESK_DAY) + pd.Timedelta(days=int(rng.integers(20, 3650 if prod in ("IRS", "CCS") else 360)))
            rows.append({"trade_id": f"{cpty[-1]}-{i + 1:04d}", "cpty": cpty, "product": prod, "ccy": ccy,
                         "notional": float(rng.integers(2, 80) * 1_000_000), "maturity": mat.date(),
                         "fixed_rate": round(float(rng.uniform(0.002, 0.035)), 4) if prod == "IRS" else 0.0,
                         "mtm": round(float(rng.normal(0, 180_000)), 0)})
    # Dealer D: 14 trades whose MTM sums exactly to the worked-example figure
    d = [("IRS", "CHF"), ("IRS", "CHF"), ("IRS", "EUR"), ("CCS", "USD"), ("FX swap", "USD"), ("FX swap", "USD"),
         ("FX forward", "EUR"), ("IRS", "CHF"), ("FX swap", "EUR"), ("CCS", "EUR"), ("IRS", "USD"),
         ("FX forward", "USD"), ("CDS", "EUR"), ("FX swap", "GBP")]
    mtms = np.round(rng.normal(310_000, 220_000, len(d)), 0)
    for i, (prod, ccy) in enumerate(d):
        tid = EXAMPLE_IRS.trade_id if i == 6 else f"D-{i + 1:04d}"
        if tid == EXAMPLE_IRS.trade_id:
            prod, ccy = "IRS", "CHF"
        rows.append({"trade_id": tid, "cpty": EXAMPLE_CPTY, "product": prod, "ccy": ccy,
                     "notional": EXAMPLE_IRS.notional if tid == EXAMPLE_IRS.trade_id else float(rng.integers(3, 40) * 1_000_000),
                     "maturity": EXAMPLE_IRS.maturity if tid == EXAMPLE_IRS.trade_id else (pd.Timestamp(DESK_DAY) + pd.Timedelta(days=int(rng.integers(60, 2000)))).date(),
                     "fixed_rate": EXAMPLE_IRS.fixed_rate if tid == EXAMPLE_IRS.trade_id else (0.012 if prod == "IRS" else 0.0),
                     "mtm": float(mtms[i])})
    book = pd.DataFrame(rows)
    dmask = book["cpty"] == EXAMPLE_CPTY
    book.loc[dmask & (book["trade_id"] == "D-0001"), "mtm"] += EXAMPLE_MTM - book.loc[dmask, "mtm"].sum()
    return book


def _dealer_file(book: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Each dealer's view of the same trades, with planted differences."""
    th = book.copy()
    th["mtm"] = th["mtm"] - np.round(rng.normal(0, 2_500, len(th)), 0)
    # Worked example: Altrhein's valuation still includes the D-IRS-07 coupon settling today,
    # the dealer's (correctly, per the CSA) excludes cash flows paid on the valuation date
    coupon = example_irs_coupon()["net_to_altrhein"]
    th.loc[th["trade_id"] == EXAMPLE_IRS.trade_id, "mtm"] = (
        book.loc[book["trade_id"] == EXAMPLE_IRS.trade_id, "mtm"].iloc[0] - coupon)
    # Dealer A: two maturities booked one day off (static data), one trade missing at the dealer
    a = th[th["cpty"] == "Dealer A"].index
    for i in a[:2]:
        th.at[i, "maturity"] = th.at[i, "maturity"] + pd.Timedelta(days=1)
    th = th.drop(a[2])
    # Dealer F: three late-confirmed trades not yet in the dealer's file
    th = th.drop(th[th["cpty"] == "Dealer F"].index[:3])
    # Dealer B: MTM outside tolerance on two CCS around month-end
    b = th[(th["cpty"] == "Dealer B") & (th["product"] == "CCS")].index[:2]
    th.loc[b, "mtm"] -= [410_000, 285_000]
    # Dealer G: a trade the dealer shows but Altrhein does not (booked to the wrong counterparty)
    extra = th[th["cpty"] == "Dealer H"].iloc[[0]].copy()
    extra["trade_id"], extra["cpty"] = "G-9001", "Dealer G"
    return pd.concat([th, extra], ignore_index=True)


def _break_ages(rec: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    rec = rec.copy()
    opened = []
    for _, r in rec.iterrows():
        if r["status"] == "Matched":
            opened.append(pd.NaT)
        elif r["trade_id"] == EXAMPLE_IRS.trade_id:
            opened.append(pd.Timestamp(DESK_DAY))
        elif r["cpty"] == "Dealer B":   # surfaced in today's rec of the dealer's month-end valuation
            rng.integers(0, 9)          # draw anyway so the other breaks keep their ages
            opened.append(pd.Timestamp(DESK_DAY))
        else:
            opened.append(pd.Timestamp(add_business_days(DESK_DAY, -int(rng.integers(0, 9)))))
    rec["opened"] = opened
    rec["age_bd"] = [business_days_between(o.date(), DESK_DAY) if pd.notna(o) else np.nan for o in rec["opened"]]
    return rec


def margin_today(book: pd.DataFrame, theirs: pd.DataFrame, rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, hold_rows = [], []
    for cpty, csa in CSAS.items():
        mtm = book.loc[book["cpty"] == cpty, "mtm"].sum()
        their_mtm = theirs.loc[theirs["cpty"] == cpty, "mtm"].sum()
        if cpty == EXAMPLE_CPTY:
            holdings = EXAMPLE_HOLDINGS
        else:  # collateral reflects yesterday's exposure
            prev = mtm - float(rng.normal(0, 600_000))
            if cpty in ("Dealer C", "Dealer G"):
                prev = mtm - float(rng.uniform(-150_000, 150_000))   # small move: below MTA
            cash = round(prev * 0.4, -3)
            holdings = [Holding("CHF cash", None, cash),
                        Holding("Swiss Confederation bond", "5y+", round((prev - cash) / 0.96, -3))]
        held = collateral_value(holdings)
        ours = variation_margin(mtm, held, csa)
        theirs_vm = variation_margin(their_mtm, held, csa)
        if ours["amount"] > 0:                      # Altrhein issues: call computed on Altrhein's MTM
            call, action, basis = ours["amount"], ours["action"], "Altrhein MTM"
            split = dispute_split(call, their_mtm, held, csa)
        elif theirs_vm["amount"] < 0:               # dealer issues: call computed on the dealer's MTM
            call, action, basis = theirs_vm["amount"], theirs_vm["action"], "Dealer MTM"
            split = dispute_split(call, mtm, held, csa)
        else:
            call, action, basis = ours["amount"], ours["action"], ""
            split = {"undisputed": call, "disputed": 0.0}
        rows.append({"cpty": cpty, "date": DESK_DAY, "mtm_altrhein": mtm, "mtm_dealer": their_mtm,
                     "collateral_held": held, "credit_support_amount": ours["credit_support_amount"],
                     "shortfall": ours["shortfall"], "threshold": csa.threshold_cpty, "mta": csa.mta,
                     "rounding": csa.rounding, "action": action, "call_basis": basis, "call_amount": call,
                     "undisputed": split["undisputed"], "disputed": split["disputed"],
                     "issued_by_cutoff": (cpty != "Dealer E") if call > 0 else None})
        for h in holdings:
            hold_rows.append({"cpty": cpty, "asset": h.asset, "bucket": h.bucket or "", "market_value": h.market_value,
                              "haircut": h.haircut, "collateral_value": h.collateral_value})
    return pd.DataFrame(rows), pd.DataFrame(hold_rows)


def dispute_log(calls: pd.DataFrame) -> pd.DataFrame:
    rows = [  # open from earlier days
        {"dispute_id": "DSP-1187", "cpty": "Dealer G", "opened": add_business_days(DESK_DAY, -7), "amount": 640_000, "driver": "Missing trade (booked to wrong counterparty)"},
        {"dispute_id": "DSP-1191", "cpty": "Dealer E", "opened": add_business_days(DESK_DAY, -6), "amount": 410_000, "driver": "CCS MTM reset valued off different FX fixing"},
        {"dispute_id": "DSP-1194", "cpty": "Dealer H", "opened": add_business_days(DESK_DAY, -5), "amount": 180_000, "driver": "Valuation: EUR curve date"},
    ]
    n = 1200
    drivers = {EXAMPLE_CPTY: "D-IRS-07: coupon settling today still in Altrhein MTM (resolved 15:00, see worked example)",
               "Dealer B": "Dealer B call on month-end MTM: CCS B-0007 and B-0016 outside tolerance; Altrhein pays its own figure"}
    for _, c in calls[calls["disputed"] != 0].iterrows():
        n += 1
        rows.append({"dispute_id": f"DSP-{n}", "cpty": c["cpty"], "opened": DESK_DAY, "amount": abs(c["disputed"]),
                     "driver": drivers.get(c["cpty"], "Valuation difference")})
    d = pd.DataFrame(rows)
    d["age_bd"] = [business_days_between(o, DESK_DAY) for o in d["opened"]]
    d["escalate"] = d["age_bd"] >= 5
    return d


def lifecycle_events() -> pd.DataFrame:
    c = example_irs_coupon()
    ccs = ccs_e0044()
    ev = [
        (DESK_DAY, "D-IRS-07", "Dealer D", "IRS", "CHF", "Coupon net (fixed 30/360 vs SARON compounded)", c["net_to_altrhein"], True, True),
        (DESK_DAY, "B-0031", "Dealer B", "IRS", "EUR", "Floating reset, EUR STR compounded period roll", 0.0, True, True),
        (DESK_DAY, "E-0012", "Dealer E", "CCS", "USD", "Quarterly interest, USD SOFR leg", 96_400.0, True, True),
        (DESK_DAY, "E-0012", "Dealer E", "CCS", "CHF", "Quarterly interest, CHF SARON leg", -1_850.0, True, True),
        (DESK_DAY, "A-0102", "Dealer A", "FX swap", "USD", "Far leg: pay USD 30.0m", -30_000_000.0, True, True),
        (DESK_DAY, "A-0102", "Dealer A", "FX swap", "CHF", "Far leg: receive CHF", 23_910_000.0, True, True),
        (TOMORROW, "E-0044", "Dealer E", "CCS", "USD", "Quarterly interest, USD SOFR leg", ccs[1]["usd"], True, True),
        (TOMORROW, "E-0044", "Dealer E", "CCS", "CHF", "Quarterly interest, CHF SARON + 10 bp leg", ccs[1]["chf"], True, True),
        (TOMORROW, "E-0044", "Dealer E", "CCS", "USD", "MTM notional reset: USD notional up at spot 0.8020", ccs[2]["usd"], True, True),
        (TOMORROW, "C-0007", "Dealer C", "CCS", "USD", "Final exchange: pay USD 40.0m", -40_000_000.0, True, False),
        (TOMORROW, "C-0007", "Dealer C", "CCS", "CHF", "Final exchange: receive CHF", 35_600_000.0, True, True),
        (TOMORROW, "F-0021", "Dealer F", "IRS", "USD", "Coupon net (fixed vs SOFR)", -184_300.0, False, True),
        (TOMORROW, "H-0005", "Dealer H", "FX forward", "EUR", "Settlement: receive EUR 12.0m", 12_000_000.0, True, True),
    ]
    df = pd.DataFrame(ev, columns=["value_date", "trade_id", "cpty", "product", "ccy", "event", "amount_ccy", "confirmed", "funded"])
    df["status"] = np.where(~df["confirmed"], "Not confirmed", np.where(~df["funded"], "Not funded", "Ready"))
    return df


def cash_position() -> pd.DataFrame:
    return pd.DataFrame([
        {"ccy": "CHF", "account": "SNB sight deposits (SIC)", "statement": "camt.053 received 06:12", "received": True, "opening_m": 1_842.6, "forecast_eod_m": 1_806.1, "actual_eod_m": 1_812.4},
        {"ccy": "USD", "account": "USD correspondent", "statement": "camt.053 received 06:40", "received": True, "opening_m": 64.2, "forecast_eod_m": 35.0, "actual_eod_m": 34.6},
        {"ccy": "EUR", "account": "EUR correspondent (TARGET2)", "statement": "camt.053 received 06:18", "received": True, "opening_m": 118.9, "forecast_eod_m": 121.5, "actual_eod_m": 121.3},
        {"ccy": "GBP", "account": "GBP correspondent", "statement": "camt.053 missing at 07:30, received 08:10", "received": False, "opening_m": 9.7, "forecast_eod_m": 9.7, "actual_eod_m": 9.6},
    ])


def frequency_table(rec: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for c, n in OUTSTANDING.items():
        r = rec[rec["cpty"] == c]
        rows.append({"cpty": c, "outstanding": n, "finfrag_minimum": finfrag_frequency(n),
                     "altrhein_policy": "Every business day", "compression_check": compression_required(n), "compression": "Due" if compression_required(n) else "-",
                     "matched": int((r["status"] == "Matched").sum()), "breaks": int((r["status"] != "Matched").sum())})
    return pd.DataFrame(rows)


def control_status(t: dict[str, pd.DataFrame], hist: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Today's status of each FinfraG risk-mitigation control, for the Department Head pack."""
    import metrics as m
    conf = m.confirmed_within_t1(hist["FactConfirmations"])
    rec, disp, calls = t["FactRecTrades"], t["FactDisputes"], t["FactMarginToday"]
    legal = m.confirmed_within_deadline(hist["FactConfirmations"])
    issued = calls[calls["call_amount"] > 0]
    on_time = issued["issued_by_cutoff"].astype(bool)
    late = ", ".join(issued.loc[~on_time, "cpty"])
    rows = [
        ("Timely confirmation", "FinfraG 108a · FinfraV 95", f"Dealer F: {legal['Dealer F']:.0f}% within legal deadline, {conf['Dealer F']:.0f}% within T+1 target", "Action"),
        ("Portfolio reconciliation", "FinfraG 108b · FinfraV 96", f"All 8 dealers daily (legal minimum met); {int((rec['status'] != 'Matched').sum())} open breaks", "On track"),
        ("Dispute resolution", "FinfraG 108c · FinfraV 97", f"{int(disp['escalate'].sum())} disputes at 5+ business days escalated", "Action"),
        ("Portfolio compression", "FinfraG 108d", "Dealer A at 512 trades: assessment due this half-year", "Action"),
        ("Daily valuation", "FinfraG 109", "MTM feed in at 09:52", "On track"),
        ("Variation margin", "FinfraG 110 · FinfraV 101a", f"{int(on_time.sum())} of {len(issued)} calls issued before cut-off; {late} late", "Action"),
        ("Initial margin", "FinfraV 100", "Below CHF 8bn: not applicable", "On track"),
        ("Trade reporting", "FinfraG 104", "All T+1 reports accepted", "On track"),
    ]
    df = pd.DataFrame(rows, columns=["duty", "source", "today", "status"])
    df["order"] = range(1, len(df) + 1)
    return df


def exceptions() -> pd.DataFrame:
    return pd.DataFrame([
        ("Fund USD 40.0m for C-0007 final exchange", "Treasury desk", "Today 15:00"),
        ("Dealer G dispute, 7 bd: move trade G-9001 to the right counterparty", "Ops + front office", "Today"),
        ("Dealer E and H disputes, 5-6 bd: escalate to the dealers' collateral heads", "Department Head", "Today"),
        ("Dealer F: unconfirmed trades past deadline, raise at relationship level", "Department Head", "This week"),
        ("Dealer A: book the half-yearly compression assessment", "Treasury operations", "December"),
    ], columns=["exception", "owner", "due"]).assign(order=range(1, 6))


def build() -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(SEED)
    book = _book(rng)
    for _, e in lifecycle_events().drop_duplicates("trade_id").iterrows():
        m = book["trade_id"] == e["trade_id"]
        book.loc[m, ["product", "ccy"]] = [e["product"], e["ccy"]]
        if e["product"] != "IRS":
            book.loc[m, "fixed_rate"] = 0.0
    theirs = _dealer_file(book, rng)
    rec = _break_ages(reconcile(book, theirs, TRADE_TOLERANCE), rng)
    calls, holdings = margin_today(book, theirs, rng)
    t = {
        "DimCSA": pd.DataFrame([vars(c) | {"eligible": ", ".join(c.eligible)} for c in CSAS.values()]),
        "FactBook": book, "FactDealerValuation": theirs, "FactRecTrades": rec,
        "FactRecFrequency": frequency_table(rec), "FactMarginToday": calls, "FactCollateral": holdings,
        "FactDisputes": dispute_log(calls), "FactLifecycle": lifecycle_events(), "FactCash": cash_position(),
        "DimControls": control_table(), "FactExceptions": exceptions(),
    }
    t["FactRecBreaks"] = rec[rec["status"] != "Matched"].copy()
    return t


def main() -> dict[str, pd.DataFrame]:
    import metrics as m
    t = build()
    t["FactControlStatus"] = control_status(t, m.load())
    OUT.mkdir(parents=True, exist_ok=True)
    for k, v in t.items():
        v.to_csv(OUT / f"{k}.csv", index=False)
    return t


if __name__ == "__main__":
    for k, v in main().items():
        print(f"{k:22s} {len(v):5d} rows")
