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
    "Dealer A": CSA("Dealer A", mta=500_000, rounding=100_000, mtm_tolerance=250_000, notification_cutoff="12:00"),
    "Dealer B": CSA("Dealer B", mta=250_000, rounding=10_000, notification_cutoff="13:00"),
    "Dealer C": CSA("Dealer C", mta=250_000, rounding=10_000, notification_cutoff="13:00"),
    "Dealer D": CSA("Dealer D", mta=250_000, rounding=10_000, notification_cutoff="13:00"),
    "Dealer E": CSA("Dealer E", mta=500_000, rounding=50_000, mtm_tolerance=150_000, notification_cutoff="10:00"),
    "Dealer F": CSA("Dealer F", mta=250_000, rounding=10_000, notification_cutoff="12:00"),
    "Dealer G": CSA("Dealer G", mta=250_000, rounding=10_000, notification_cutoff="13:00"),
    "Dealer H": CSA("Dealer H", mta=250_000, rounding=10_000, mtm_tolerance=150_000, notification_cutoff="13:00"),
}
CALL_ISSUED_AT = {"Dealer D": "10:40", "Dealer E": "10:40", "Dealer H": "10:45"}   # after the 09:52 MTM feed
# Dealer E: Altrhein holds CHF 11.7m of 5y+ Confederation bonds. The CSA haircut is 4%; Dealer E's
# collateral system maps the bonds to the 0-1y bucket (0.5%) and so values them higher.
E_HOLDINGS = [Holding("Swiss Confederation bond", "5y+", 11_700_000.0)]
E_MTM = 12_357_710.0
DEALER_HAIRCUT_OVERRIDE = {"Dealer E": {("Swiss Confederation bond", "5y+"): 0.005}}
# Collateral in transit: return calls agreed but not yet delivered. The collateral is still in the
# holdings, so today's run nets it out (+ = collateral on its way back to Altrhein).
PENDING_RETURNS = {"Dealer H": 180_000.0}   # 24 Nov return call, not delivered by Dealer H's custodian
SETTLES_NEXT_DAY = "settles 2 Dec"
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
    # Dealer E: a larger, mostly CCS exposure; the level is set so the margin example below is exact
    emask = book["cpty"] == "Dealer E"
    shift = E_MTM - book.loc[emask, "mtm"].sum()
    book.loc[emask, "mtm"] += round(shift / emask.sum())
    first_e = book.index[emask][0]
    book.loc[first_e, "mtm"] += E_MTM - book.loc[emask, "mtm"].sum()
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
    # Dealer G: a trade in the dealer's file only, unknown to Altrhein's front office and booking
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


DISPUTE_CAUSE = {"Dealer B": "Valuation: month-end MTM", "Dealer D": "Valuation convention",
                 "Dealer E": "Collateral valuation: haircut", "Dealer G": "Missing trade"}


def dealer_collateral_value(cpty: str, holdings: list[Holding]) -> float:
    """Collateral value as the dealer's system computes it (its own haircut where it differs from the CSA)."""
    over = DEALER_HAIRCUT_OVERRIDE.get(cpty, {})
    return sum(h.market_value * (1 - over.get((h.asset, h.bucket), h.haircut)) for h in holdings)


def margin_today(book: pd.DataFrame, theirs: pd.DataFrame, rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, hold_rows = [], []
    for cpty, csa in CSAS.items():
        mtm = book.loc[book["cpty"] == cpty, "mtm"].sum()
        their_mtm = theirs.loc[theirs["cpty"] == cpty, "mtm"].sum()
        if cpty == EXAMPLE_CPTY:
            holdings = EXAMPLE_HOLDINGS
        elif cpty == "Dealer E":
            rng.normal(0, 600_000)          # keep the random stream for the other dealers
            holdings = E_HOLDINGS
        else:  # collateral reflects yesterday's exposure
            prev = mtm - float(rng.normal(0, 600_000))
            if cpty in ("Dealer C", "Dealer G"):
                prev = mtm - float(rng.uniform(-150_000, 150_000))   # small move: below MTA
            cash = round(prev * 0.4, -3)
            holdings = [Holding("CHF cash", None, cash),
                        Holding("Swiss Confederation bond", "5y+", round((prev - cash) / 0.96, -3))]
        pending = PENDING_RETURNS.get(cpty, 0.0)
        held = collateral_value(holdings) + pending
        held_dealer = dealer_collateral_value(cpty, holdings) + pending
        ours = variation_margin(mtm, held, csa)
        theirs_vm = variation_margin(their_mtm, held_dealer, csa)
        if ours["amount"] > 0:                      # Altrhein issues: call computed on Altrhein's MTM
            call, action, basis = ours["amount"], ours["action"], "Altrhein MTM"
            split = dispute_split(call, their_mtm, held_dealer, csa)
        elif theirs_vm["amount"] < 0:               # dealer issues: call computed on the dealer's MTM
            call, action, basis = theirs_vm["amount"], theirs_vm["action"], "Dealer MTM"
            split = dispute_split(call, mtm, held, csa)
        else:
            call, action, basis = ours["amount"], ours["action"], ""
            split = {"undisputed": call, "disputed": 0.0}
        on_time = (CALL_ISSUED_AT[cpty] <= csa.notification_cutoff) if call > 0 else None
        if on_time is False:   # a call made after the notification time counts as made the next business day
            action = f"{action}, {SETTLES_NEXT_DAY}"
        rows.append({"cpty": cpty, "date": DESK_DAY, "mtm_altrhein": mtm, "mtm_dealer": their_mtm,
                     "collateral_held": held - pending, "in_transit": pending, "credit_support_amount": ours["credit_support_amount"],
                     "shortfall": ours["shortfall"], "threshold": csa.threshold_cpty, "mta": csa.mta,
                     "rounding": csa.rounding, "action": action, "call_basis": basis, "call_amount": call,
                     "undisputed": split["undisputed"], "disputed": split["disputed"],
                     "collateral_held_dealer_view": held_dealer, "cutoff": csa.notification_cutoff,
                     "issued_at": CALL_ISSUED_AT.get(cpty, "") if call > 0 else "",
                     "issued_by_cutoff": on_time,
                     "dispute_cause": DISPUTE_CAUSE.get(cpty, "") if split["disputed"] != 0 else ""})
        for h in holdings:
            hold_rows.append({"cpty": cpty, "asset": h.asset, "bucket": h.bucket or "", "ccy": "CHF",
                              "market_value": h.market_value, "haircut": h.haircut, "collateral_value": h.collateral_value,
                              "side": "Held by Altrhein" if h.market_value > 0 else "Posted by Altrhein"})
    return pd.DataFrame(rows), pd.DataFrame(hold_rows)


def dispute_log(calls: pd.DataFrame, theirs: pd.DataFrame) -> pd.DataFrame:
    """Open disputes, each with a cause and the arithmetic behind its amount."""
    c = calls.set_index("cpty")
    g9001 = theirs.loc[theirs["trade_id"] == "G-9001", "mtm"].iloc[0]
    e = c.loc["Dealer E"]
    gap = E_HOLDINGS[0].market_value * (E_HOLDINGS[0].haircut - DEALER_HAIRCUT_OVERRIDE["Dealer E"][("Swiss Confederation bond", "5y+")])
    e_mtm_diff = e["mtm_dealer"] - e["mtm_altrhein"]
    b = c.loc["Dealer B"]
    rows = [
        {"dispute_id": "DSP-1187", "cpty": "Dealer G", "opened": add_business_days(DESK_DAY, -7), "cause": DISPUTE_CAUSE["Dealer G"],
         "amount": round(abs(g9001), -4),
         "derivation": f"G-9001 (CHF 77m IRS) in Dealer G's portfolio at MTM CHF {g9001:,.0f}, not recognised by Altrhein front office; rounded to CHF 10k"},
        {"dispute_id": "DSP-1191", "cpty": "Dealer E", "opened": add_business_days(DESK_DAY, -6), "cause": DISPUTE_CAUSE["Dealer E"],
         "amount": abs(e["disputed"]),
         "derivation": (f"Dealer E applies 0.5% (0-1y bucket) to CHF 11.7m 5y+ Confederation bonds, CSA says 4%: "
                        f"11.7m x 3.5% = {gap:,.0f}, less MTM difference {e_mtm_diff:,.0f} = {gap - e_mtm_diff:,.0f}, "
                        f"calls rounded to CHF 50k: {abs(e['disputed']):,.0f} short again today")},
        {"dispute_id": "DSP-1201", "cpty": "Dealer B", "opened": DESK_DAY, "cause": DISPUTE_CAUSE["Dealer B"],
         "amount": abs(b["disputed"]),
         "derivation": (f"Dealer B called {abs(b['call_amount']):,.0f} on its MTM; CCS B-0007 and B-0016 outside tolerance; "
                        f"Altrhein paid its own figure {abs(b['undisputed']):,.0f}")},
        {"dispute_id": "DSP-1202", "cpty": EXAMPLE_CPTY, "opened": DESK_DAY, "cause": DISPUTE_CAUSE[EXAMPLE_CPTY],
         "amount": abs(c.loc[EXAMPLE_CPTY, "disputed"]),
         "derivation": "D-IRS-07 coupon CHF 256,814 settling today still in Altrhein's MTM; corrected and closed 15:00 (worked example)"},
    ]
    d = pd.DataFrame(rows)
    d["age_bd"] = [business_days_between(o, DESK_DAY) for o in d["opened"]]
    d["escalate"] = d["age_bd"] >= 5
    d["driver"] = d["derivation"]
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
        ("Portfolio reconciliation", "FinfraG 108b · FinfraV 96", f"All 8 dealers daily (legal minimum met); three-way: {len(t['FactRiskRec'])} open breaks", "On track"),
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
        ("Fund USD 40.0m for C-0007 final exchange", "Funding", "Treasury desk", "Today 15:00"),
        ("Dealer G dispute, 7 bd: front office to confirm or reject G-9001", "Missing trade", "Front office + Ops", "Today"),
        ("Dealer E dispute, 6 bd: agree the CSA haircut on 5y+ Confederation bonds (4%)", "Collateral valuation: haircut", "Department Head", "Today"),
        ("Settlement fail: 24 Nov return CHF 180k not delivered by Dealer H's custodian (SIX SIS) – chase, claim", "Settlement", "Collateral operations", "Today"),
        ("Dealer F: unconfirmed trades past deadline, raise at relationship level", "Confirmation", "Department Head", "This week"),
        ("Dealer A: book the half-yearly compression assessment", "Compression", "Treasury operations", "December"),
    ], columns=["exception", "cause", "owner", "due"]).assign(order=range(1, 7))


def risk_rec(book: pd.DataFrame, cpty_breaks: pd.DataFrame) -> pd.DataFrame:
    """Three-way OTC risk reconciliation: front-office risk vs booking, booking vs counterparty, margin MTM vs risk MTM."""
    b = book.set_index("trade_id")
    def mtm(t): return abs(float(b.loc[t, "mtm"]))
    rows = [  # leg 1: front-office risk positions vs back-office booking
        ("1 Front office vs booking", "A-0150", "Dealer A", "Trade missing in booking", "Booked in front-office risk 30 Nov 17:40, not yet in the booking system", mtm("A-0150"), 0),
        ("1 Front office vs booking", "C-0019", "Dealer C", "Notional mismatch", "Front office CHF 25.0m, booked CHF 2.5m", round(mtm("C-0019") * 0.9), 1),
        ("1 Front office vs booking", "F-0040", "Dealer F", "Date mismatch", "Maturity 15 Jun 2028 in front office, 15 Jul 2028 booked", 4_850.0, 2),
        ("1 Front office vs booking", "B-0090", "Dealer B", "MTM source", "Front office curve snapshot 16:00, booking end-of-day 17:30", 31_200.0, 0),
    ]
    for _, r in cpty_breaks.iterrows():   # leg 2: booking vs counterparty (portfolio reconciliation)
        val = abs(r["mtm_diff"]) if pd.notna(r["mtm_diff"]) else mtm(r["trade_id"]) if r["trade_id"] in b.index else 209_508.0
        detail = f"Field: {r['field']}" if pd.notna(r["field"]) and str(r["field"]).strip() else ("Trade in the dealer's file only" if r["status"] == "Missing at Altrhein" else "Trade not in the dealer's file")
        rows.append(("2 Booking vs counterparty", r["trade_id"], r["cpty"], r["status"], detail, val, int(r["age_bd"])))
    coupon = example_irs_coupon()["net_to_altrhein"]
    rows += [  # leg 3: MTM used for margin vs MTM in risk
        ("3 Margin MTM vs risk MTM", "D-IRS-07", "Dealer D", "Cash flow on valuation date", "Margin MTM 10:00 still includes today's coupon, risk MTM excludes it", round(coupon, 2), 0),
        ("3 Margin MTM vs risk MTM", "E-0044", "Dealer E", "FX fixing", "Margin MTM at 10:00 USD/CHF 0.8020, risk MTM at 0.8035 close", 37_400.0, 0),
    ]
    df = pd.DataFrame(rows, columns=["leg", "trade_id", "cpty", "break_type", "detail", "value_chf", "age_bd"])
    df["age_band"] = pd.cut(df["age_bd"], [-1, 0, 2, 5, 99], labels=["Today", "1-2 bd", "3-5 bd", "Over 5 bd"]).astype(str)
    return df


def collateral_movements(calls: pd.DataFrame) -> pd.DataFrame:
    """The settlement chain for today's collateral movements, as of 11:00."""
    c = calls.set_index("cpty")
    d, h, b = c.loc[EXAMPLE_CPTY, "undisputed"], c.loc["Dealer H", "call_amount"], c.loc["Dealer B", "undisputed"]
    chain = [
        ("Dealer D", "Receive CHF cash", d, "Cash", [("1 Booked", "Expected receipt booked in the collateral system", "10:42", "Done"),
            ("2 Four-eyes release", "Booking checked and released by a second person", "10:46", "Done"),
            ("3 SSI check", "Dealer D paying SSI matches static data", "10:46", "Done"),
            ("4 Settlement", "Incoming CHF via SIC", "10:57", "Done"),
            ("5 Statement match", "Matched on camt.054 credit for the SNB SIC account", "10:58", "Matched")]),
        ("Dealer H", "Return of posted bonds", h, "Securities", [("1 Booked", "Return of 5y+ Confederation bonds worth CHF 312,500 (CHF 300,000 after haircut) booked", "10:47", "Done"),
            ("2 Four-eyes release", "Receive-free instruction released by a second person", "10:51", "Done"),
            ("3 SSI check", "Dealer H SIX SIS delivering account matches static data", "10:51", "Done"),
            ("4 Settlement", "Receive free of payment via SIX SIS (MT540)", "10:53", "Instructed"),
            ("5 Statement match", "Match on custody statement (MT544)", "", "Pending")]),
        ("Dealer B", "Deliver CHF cash", b, "Cash", [("1 Booked", "Delivery of undisputed amount booked", "10:35", "Done"),
            ("2 Four-eyes release", "Payment released by a second person", "10:38", "Done"),
            ("3 SSI check", "Dealer B receiving SSI matches static data", "10:38", "Done"),
            ("4 Settlement", "MT202 via SIC", "10:41", "Done"),
            ("5 Statement match", "Matched on camt.054 debit", "10:44", "Matched")]),
    ]
    rows = []
    for cpty, what, amt, kind, steps in chain:
        for step, detail, at, status in steps:
            rows.append({"cpty": cpty, "movement": what, "amount_chf": abs(amt), "type": kind, "step": step,
                         "detail": detail, "time": at, "status": status})
    return pd.DataFrame(rows)


def collateral_chain(mv: pd.DataFrame) -> pd.DataFrame:
    """One row per movement, one column per step: time and status."""
    mv = mv.assign(cell=np.where(mv["time"] != "", mv["time"] + " " + mv["status"].str.lower(), mv["status"].str.lower()))
    w = mv.pivot_table(index=["cpty", "movement", "type", "amount_chf"], columns="step", values="cell", aggfunc="first").reset_index()
    w.columns.name = None
    w = w.rename(columns={"1 Booked": "booked", "2 Four-eyes release": "four_eyes", "3 SSI check": "ssi_check",
                          "4 Settlement": "settlement", "5 Statement match": "statement_match"})
    w["route"] = w["cpty"].map({"Dealer D": "SIC", "Dealer H": "SIX SIS (MT540)", "Dealer B": "MT202 via SIC"})
    w["order"] = w["cpty"].map({"Dealer D": 1, "Dealer H": 2, "Dealer B": 3})
    return w.sort_values("order")


def collateral_interest(holdings: pd.DataFrame) -> pd.DataFrame:
    """November interest on cash collateral at the CSA rate (SARON flat); the monthly statement is agreed with each dealer."""
    from instruments import compounded_in_arrears
    fx = synthetic_fixings("SARON", date(2026, 10, 1), date(2026, 12, 31))
    rate, _ = compounded_in_arrears(fx, date(2026, 11, 2), date(2026, 12, 1), "CH", shift=0)
    days = (date(2026, 12, 1) - date(2026, 11, 2)).days
    cash = holdings[holdings["asset"] == "CHF cash"].groupby("cpty")["market_value"].sum()
    rows = []
    for cpty, bal in cash.items():
        # cash Altrhein holds earns interest for the dealer, so Altrhein pays it; with SARON below zero the sign flips
        amt = -bal * rate * days / 360
        rows.append({"cpty": cpty, "ccy": "CHF", "cash_balance": bal, "rate": rate, "days": days, "interest_chf": round(amt, 2),
                     "statement": "Sent 1 Dec, awaiting dealer confirmation" if cpty == "Dealer F" else "Agreed with dealer"})
    return pd.DataFrame(rows)


def collateral_balances(holdings: pd.DataFrame, interest: pd.DataFrame) -> pd.DataFrame:
    g = holdings.pivot_table(index=["cpty", "ccy"], columns="asset", values="collateral_value", aggfunc="sum", fill_value=0.0).reset_index()
    g.columns.name = None
    g = g.rename(columns={"CHF cash": "cash_chf", "Swiss Confederation bond": "bonds_chf"})
    for col in ("cash_chf", "bonds_chf"):
        if col not in g:
            g[col] = 0.0
    g["total_chf"] = g["cash_chf"] + g["bonds_chf"]
    g["direction"] = np.where(g["total_chf"] >= 0, "Held", "Posted")
    g = g.merge(interest[["cpty", "interest_chf", "statement"]], on="cpty", how="left")
    g["interest_chf"] = g["interest_chf"].fillna(0.0)
    g["statement"] = g["statement"].fillna("No cash collateral")
    return g[["cpty", "ccy", "direction", "cash_chf", "bonds_chf", "total_chf", "interest_chf", "statement"]]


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
        "FactDisputes": dispute_log(calls, theirs), "FactLifecycle": lifecycle_events(), "FactCash": cash_position(),
        "DimControls": control_table(), "FactExceptions": exceptions(),
    }
    t["FactRecBreaks"] = rec[rec["status"] != "Matched"].copy()
    t["FactRiskRec"] = risk_rec(book, t["FactRecBreaks"])
    t["FactCollateralMovements"] = collateral_movements(calls)
    t["FactCollateralChain"] = collateral_chain(t["FactCollateralMovements"])
    t["FactCollateralInterest"] = collateral_interest(holdings)
    t["FactCollateralBalances"] = collateral_balances(holdings, t["FactCollateralInterest"])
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
