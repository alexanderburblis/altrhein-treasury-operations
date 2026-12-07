# Worked examples

Every number on this page is produced by `src/worked_examples.py` and checked by `tests/test_desk.py`. Synthetic data.

## 1. Variation margin call, Dealer D, Tuesday 1 December 2026

CSA: threshold 0, minimum transfer amount CHF 250,000, rounding CHF 10,000 (deliveries up, returns down), eligible collateral CHF cash and Swiss Confederation bonds, MTM tolerance CHF 100,000, Altrhein is valuation agent, call cut-off 13:00 CET.

| Collateral held | Market value | Haircut | Collateral value |
| --- | ---: | ---: | ---: |
| CHF cash  | 1,497,000 | 0.0% | 1,497,000 |
| Swiss Confederation bond (1-5y) | 2,350,000 | 2.0% | 2,303,000 |
| **Total** | | | **3,800,000** |

1. **10:00 MTM in.** Altrhein's MTM of the 14 trades with Dealer D: **CHF 4,372,400**.
2. **Credit support amount** = MTM − threshold + independent amounts = CHF 4,372,400. Shortfall against collateral held: CHF 4,372,400 − CHF 3,800,000 = **CHF 572,400**.
3. **MTA test.** CHF 572,400 ≥ CHF 250,000, so a call goes out. Rounded up to CHF 10,000: **call CHF 580,000**, issued before the cut-off.
4. **Dealer's answer.** Dealer D values the portfolio at CHF 4,098,557. On its numbers the call would be CHF 300,000, so it delivers **CHF 300,000 the same day** and disputes **CHF 280,000**. The dispute is logged with counterparty, amount and start date (FinfraV Art. 97).
5. **Portfolio reconciliation at trade level.** 13 of 14 trades match within the CHF 25,000 trade tolerance. One breaks: **D-IRS-07**, MTM difference CHF 256,814. The driver: the trade's annual coupon of CHF 256,814 (fixed 2.10% on CHF 12m, 30/360, against SARON compounded in arrears) settles today. Altrhein's valuation still included it; under the CSA, cash flows settling on the valuation date are excluded, as the dealer did.
6. **Fix.** The valuation convention is corrected for flows settling on the valuation date. Altrhein's MTM becomes CHF 4,115,586; the recalculated call is CHF 320,000.
7. **Close.** Received CHF 300,000 against a correct call of CHF 320,000: the residual CHF 20,000 is below the MTA, so nothing more moves. The remaining MTM difference over the other 13 trades is CHF 17,029, inside tolerance. Dispute closed on day one; the KPI records one dispute, resolved in under one business day, cause: valuation convention.

## 2. IRS coupon: fixed 30/360 against SARON compounded in arrears

D-IRS-07: Altrhein receives 2.10% fixed on CHF 12,000,000 and pays SARON compounded in arrears with a two-business-day observation shift. Period 01 Dec 2025 to 01 Dec 2026.

- Fixed leg: 12,000,000 × 2.10% × 360/360 = CHF 252,000
- Floating leg: compounded SARON over 252 fixings = -0.0396%; 12,000,000 × rate × 365/360 = CHF -4,814
- Net to Altrhein on 01 Dec 2026: **CHF 256,814**. The rate is known on 27 Nov 2026, two business days before payment, which is what the observation shift is for.
- Compounding: ∏(1 + rᵢ × nᵢ/360) − 1, annualised × 360/N, with each fixing rᵢ weighted by the calendar days nᵢ it applies for (three over a weekend).

## 3. Cross-currency swap with MTM reset (USD/CHF)

E-0044: Altrhein receives USD SOFR and pays CHF SARON + 10 bp on CHF 20m. On an MTM-resetting CCS the USD notional is reset every quarter to CHF notional ÷ spot, so the FX exposure on the notional never builds up; the change in notional is paid on the reset date.

| Date | Flow | USD | CHF |
| --- | --- | ---: | ---: |
| 02 Sep 2026 | Initial exchange | -24,691,358 | 20,000,000 |
| 02 Dec 2026 | Interest | 243,232 | -3,039 |
| 02 Dec 2026 | MTM notional reset | -246,298 | 0 |
| 02 Mar 2027 | Interest | 243,046 | -3,016 |
| 02 Mar 2027 | MTM notional reset | 487,778 | 0 |
| 02 Jun 2027 | Interest | 243,695 | -3,067 |
| 02 Jun 2027 | MTM notional reset | -707,355 | 0 |
| 02 Sep 2027 | Interest | 250,555 | -3,002 |
| 02 Sep 2027 | Final exchange | 25,157,233 | -20,000,000 |

## 4. CDS premium and upfront

D-0013: Altrhein buys protection on EUR 10m, standard coupon 100 bp, quarterly ACT/360 on the IMM dates (20 Mar, Jun, Sep, Dec, business-day adjusted).

- Next premium 21 Dec 2026: 10,000,000 × 1% × 91/360 = EUR 25,277.78, paid by Altrhein.
- Upfront: (par spread − coupon) × risky annuity × notional. At 150 bp the buyer pays EUR 233,404; at 70 bp the buyer receives EUR 145,048.
- Credit event, at process level: event notice → Determinations Committee decision → auction sets the final price → settlement of (1 − final price) × notional, less accrued premium → trade closed and collateral released.

## 5. Reverse repo and margin maintenance

RR-0412: Altrhein lends cash to Dealer B against Swiss Confederation bonds worth CHF 51.0m, haircut 2%, rate 0.25%, 16 Nov to 16 Dec 2026.

- Purchase price = 51,000,000 × (1 − 2%) = CHF 49,980,000
- Repurchase price = purchase price × (1 + 0.25% × 30/360) = CHF 49,990,412
- 1 Dec: bonds fall to CHF 49.8m. Exposure incl. accrued interest CHF 49,985,206 against collateral after haircut CHF 48,804,000: Altrhein calls **CHF 1,181,206** in more bonds or cash. Substitution: Dealer B may swap the bonds for other eligible bonds of equal value after haircut.

## 6. Securities lending

SL-0233: Altrhein lends 40,000 shares at CHF 98.50 to Custodian 2's borrower against collateral at 105%, fee 35 bp p.a.

- Loan value CHF 3,940,000; collateral required CHF 4,137,000
- Fee accrued 1 Oct to 1 Dec: CHF 2,337
- Price rises to CHF 101.20: borrower posts **CHF 113,400** more collateral
- Dividend of CHF 3.10 during the loan: borrower pays a manufactured dividend of CHF 124,000
- Recall: Altrhein recalls to vote or sell; the borrower returns within the agreed settlement cycle. A late return is a settlement fail on the recall leg, which is what the October Custodian 2 signal in the control pack shows.

## 7. Initial margin, standardised schedule (illustration)

Altrhein is below the CHF 8bn threshold (FinfraV Art. 100), so no IM is exchanged. For four trades: gross IM CHF 3,180,000, net-to-gross ratio 0.41, net IM = 0.4 × gross + 0.6 × NGR × gross = **CHF 2,062,531**.
