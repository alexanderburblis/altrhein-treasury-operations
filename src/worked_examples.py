"""Worked examples for the README: every figure below is computed here and checked in tests/.

Run:  python src/worked_examples.py   (writes docs/worked_examples.md)
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from calendars import following
from collateral import CSA, collateral_value, dispute_split, standardised_im, variation_margin
import desk_data as dd
from instruments import CCS, CDS, synthetic_fixings
from sft import Repo, SecLoan

DOCS = Path(__file__).resolve().parents[1] / "docs"


def chf(x: float) -> str:
    return f"CHF {x:,.0f}"


def margin_call_example() -> dict:
    """The Dealer D margin call from MTM to closed dispute, 1-2 December 2026."""
    csa = dd.CSAS[dd.EXAMPLE_CPTY]
    held = collateral_value(dd.EXAMPLE_HOLDINGS)
    t = dd.build()
    dealer_mtm = t["FactDealerValuation"].query("cpty == @dd.EXAMPLE_CPTY")["mtm"].sum()
    call = variation_margin(dd.EXAMPLE_MTM, held, csa)
    split = dispute_split(call["amount"], dealer_mtm, held, csa)
    rec = t["FactRecTrades"].query("cpty == @dd.EXAMPLE_CPTY")
    driver = rec[rec["status"] != "Matched"].iloc[0]
    coupon = dd.example_irs_coupon()["net_to_altrhein"]
    corrected_mtm = dd.EXAMPLE_MTM - coupon
    recall = variation_margin(corrected_mtm, held, csa)
    residual = recall["amount"] - split["undisputed"]
    other_diff = (rec["mtm_diff"].sum() - driver["mtm_diff"])
    return {"csa": csa, "held": held, "holdings": dd.EXAMPLE_HOLDINGS, "mtm": dd.EXAMPLE_MTM,
            "dealer_mtm": dealer_mtm, "call": call, "split": split, "driver": driver, "coupon": coupon,
            "corrected_mtm": corrected_mtm, "recall": recall, "residual": residual,
            "residual_moves": abs(residual) >= csa.mta, "other_diff": other_diff, "n_trades": len(rec)}


def ccs_example() -> list[dict]:
    return dd.ccs_e0044()


def cds_example() -> dict:
    c = CDS("D-0013", "Dealer D", "Reference entity X (senior unsecured)", 10_000_000, 0.01, True,
            date(2026, 10, 14), date(2031, 12, 20))
    sched = c.premium_schedule()
    return {"cds": c, "next": sched[0], "second": sched[1],
            "upfront_150": c.upfront(0.015, 0.02, date(2026, 10, 14)),
            "upfront_70": c.upfront(0.007, 0.02, date(2026, 10, 14))}


def repo_example() -> dict:
    r = Repo("RR-0412", "Dealer B", True, 51_000_000, 0.02, 0.0025, date(2026, 11, 16), date(2026, 12, 16))
    mm = r.margin_maintenance(date(2026, 12, 1), 49_800_000)
    return {"repo": r, "mm": mm}


def slb_example() -> dict:
    s = SecLoan("SL-0233", "Custodian 2", 40_000, 98.50, 1.05, 35, date(2026, 10, 1))
    return {"loan": s, "fee": s.fee_accrued(date(2026, 12, 1)), "remargin": s.remargin(101.20, s.required_collateral),
            "dividend": s.manufactured_dividend(3.10)}


def im_example() -> dict:
    trades = [
        {"asset_class": "Interest rate", "bucket": "5y+", "notional": 12_000_000, "replacement_cost": 140_766},
        {"asset_class": "Interest rate", "bucket": "2-5y", "notional": 25_000_000, "replacement_cost": -210_000},
        {"asset_class": "FX", "notional": 20_000_000, "replacement_cost": 380_000},
        {"asset_class": "Credit", "bucket": "5y+", "notional": 10_000_000, "replacement_cost": -95_000},
    ]
    return {"trades": trades, **standardised_im(trades)}


def render() -> str:
    m = margin_call_example()
    c, s = m["call"], m["split"]
    h = "\n".join(f"| {x.asset} {('(' + x.bucket + ')') if x.bucket else ''} | {x.market_value:,.0f} | {x.haircut:.1%} | {x.collateral_value:,.0f} |" for x in m["holdings"])
    lines = [
        "# Worked examples", "",
        "Every number on this page is produced by `src/worked_examples.py` and checked by `tests/test_desk.py`. Synthetic data.", "",
        "## 1. Variation margin call, Dealer D, Tuesday 1 December 2026", "",
        f"CSA: threshold 0, minimum transfer amount {chf(m['csa'].mta)}, rounding {chf(m['csa'].rounding)} (deliveries up, returns down), "
        f"eligible collateral CHF cash and Swiss Confederation bonds, MTM tolerance {chf(m['csa'].mtm_tolerance)}, Altrhein is valuation agent, call cut-off {m['csa'].notification_cutoff}.", "",
        "| Collateral held | Market value | Haircut | Collateral value |", "| --- | ---: | ---: | ---: |", h,
        f"| **Total** | | | **{m['held']:,.0f}** |", "",
        f"1. **10:00 MTM in.** Altrhein's MTM of the {m['n_trades']} trades with Dealer D: **{chf(m['mtm'])}**.",
        f"2. **Credit support amount** = MTM − threshold + independent amounts = {chf(c['credit_support_amount'])}. Shortfall against collateral held: {chf(c['credit_support_amount'])} − {chf(m['held'])} = **{chf(c['shortfall'])}**.",
        f"3. **MTA test.** {chf(c['shortfall'])} ≥ {chf(m['csa'].mta)}, so a call goes out. Rounded up to {chf(m['csa'].rounding)}: **call {chf(c['amount'])}**, issued before the cut-off.",
        f"4. **Dealer's answer.** Dealer D values the portfolio at {chf(m['dealer_mtm'])}. On its numbers the call would be {chf(s['undisputed'])}, so it delivers **{chf(s['undisputed'])} the same day** and disputes **{chf(s['disputed'])}**. The dispute is logged with counterparty, amount and start date (FinfraV Art. 97).",
        f"5. **Portfolio reconciliation at trade level.** {m['n_trades'] - 1} of {m['n_trades']} trades match within the CHF 25,000 trade tolerance. One breaks: **{m['driver']['trade_id']}**, MTM difference {chf(m['driver']['mtm_diff'])}. The driver: the trade's annual coupon of {chf(m['coupon'])} (fixed 2.10% on CHF 12m, 30/360, against SARON compounded in arrears) settles today. Altrhein's valuation still included it; under the CSA, cash flows settling on the valuation date are excluded, as the dealer did.",
        f"6. **Fix.** The valuation convention is corrected for flows settling on the valuation date. Altrhein's MTM becomes {chf(m['corrected_mtm'])}; the recalculated call is {chf(m['recall']['amount'])}.",
        f"7. **Close.** Received {chf(s['undisputed'])} against a correct call of {chf(m['recall']['amount'])}: the residual {chf(m['residual'])} is below the MTA, so nothing more moves. The remaining MTM difference over the other {m['n_trades'] - 1} trades is {chf(m['other_diff'])}, inside tolerance. Dispute closed on day one; the KPI records one dispute, resolved in under one business day, cause: valuation convention.", "",
        "## 2. IRS coupon: fixed 30/360 against SARON compounded in arrears", "",
    ]
    cp = dd.example_irs_coupon()
    lines += [f"D-IRS-07: Altrhein receives 2.10% fixed on CHF 12,000,000 and pays SARON compounded in arrears with a two-business-day observation shift. Period {cp['period_start']:%d %b %Y} to {cp['period_end']:%d %b %Y}.", "",
              f"- Fixed leg: 12,000,000 × 2.10% × 360/360 = {chf(cp['fixed_amount'])}",
              f"- Floating leg: compounded SARON over {cp['fixing_days']} fixings = {cp['compounded_rate']:.4%}; 12,000,000 × rate × 365/360 = {chf(cp['floating_amount'])}",
              f"- Net to Altrhein on {cp['payment_date']:%d %b %Y}: **{chf(cp['net_to_altrhein'])}**. The rate is known on {cp['rate_known_on']:%d %b %Y}, two business days before payment, which is what the observation shift is for.",
              "- Compounding: ∏(1 + rᵢ × nᵢ/360) − 1, annualised × 360/N, with each fixing rᵢ weighted by the calendar days nᵢ it applies for (three over a weekend).", "",
              "## 3. Cross-currency swap with MTM reset (USD/CHF)", "",
              "E-0044: Altrhein receives USD SOFR and pays CHF SARON + 10 bp on CHF 20m. On an MTM-resetting CCS the USD notional is reset every quarter to CHF notional ÷ spot, so the FX exposure on the notional never builds up; the change in notional is paid on the reset date.", "",
              "| Date | Flow | USD | CHF |", "| --- | --- | ---: | ---: |"]
    for f in ccs_example():
        lines.append(f"| {f['date']:%d %b %Y} | {f['type']} | {f['usd']:,.0f} | {f['chf']:,.0f} |")
    k = cds_example()
    lines += ["", "## 4. CDS premium and upfront", "",
              f"D-0013: Altrhein buys protection on EUR 10m, standard coupon 100 bp, quarterly ACT/360 on the IMM dates (20 Mar, Jun, Sep, Dec, business-day adjusted).", "",
              f"- Next premium {k['next']['payment_date']:%d %b %Y}: 10,000,000 × 1% × {k['next']['days']}/360 = EUR {abs(k['next']['premium']):,.2f}, paid by Altrhein.",
              f"- Upfront: (par spread − coupon) × risky annuity × notional. At 150 bp the buyer pays EUR {k['upfront_150']:,.0f}; at 70 bp the buyer receives EUR {abs(k['upfront_70']):,.0f}.",
              "- Credit event, at process level: event notice → Determinations Committee decision → auction sets the final price → settlement of (1 − final price) × notional, less accrued premium → trade closed and collateral released.", ""]
    r = repo_example()
    rp, mm = r["repo"], r["mm"]
    lines += ["## 5. Reverse repo and margin maintenance", "",
              f"RR-0412: Altrhein lends cash to Dealer B against Swiss Confederation bonds worth CHF 51.0m, haircut 2%, rate 0.25%, 16 Nov to 16 Dec 2026.", "",
              f"- Purchase price = 51,000,000 × (1 − 2%) = {chf(rp.purchase_price)}",
              f"- Repurchase price = purchase price × (1 + 0.25% × 30/360) = {chf(rp.repurchase_price)}",
              f"- 1 Dec: bonds fall to CHF 49.8m. Exposure incl. accrued interest {chf(mm['exposure'])} against collateral after haircut {chf(mm['collateral_after_haircut'])}: Altrhein calls **{chf(mm['margin_call'])}** in more bonds or cash. Substitution: Dealer B may swap the bonds for other eligible bonds of equal value after haircut.", ""]
    sl = slb_example()
    ln = sl["loan"]
    lines += ["## 6. Securities lending", "",
              f"SL-0233: Altrhein lends 40,000 shares at CHF 98.50 to Custodian 2's borrower against collateral at 105%, fee 35 bp p.a.", "",
              f"- Loan value {chf(ln.loan_value)}; collateral required {chf(ln.required_collateral)}",
              f"- Fee accrued 1 Oct to 1 Dec: {chf(sl['fee'])}",
              f"- Price rises to CHF 101.20: borrower posts **{chf(sl['remargin'])}** more collateral",
              f"- Dividend of CHF 3.10 during the loan: borrower pays a manufactured dividend of {chf(sl['dividend'])}",
              "- Recall: Altrhein recalls to vote or sell; the borrower returns within the agreed settlement cycle. A late return is a settlement fail on the recall leg, which is what the October Custodian 2 signal in the control pack shows.", ""]
    im = im_example()
    lines += ["## 7. Initial margin, standardised schedule (illustration)", "",
              f"Altrhein is below the CHF 8bn threshold (FinfraV Art. 100), so no IM is exchanged. For four trades: gross IM {chf(im['gross_im'])}, net-to-gross ratio {im['ngr']:.2f}, net IM = 0.4 × gross + 0.6 × NGR × gross = **{chf(im['net_im'])}**.", ""]
    return "\n".join(lines)


def main():
    DOCS.mkdir(exist_ok=True)
    (DOCS / "worked_examples.md").write_text(render(), encoding="utf-8")


if __name__ == "__main__":
    main()
    print((DOCS / "worked_examples.md").read_text()[:6000])
