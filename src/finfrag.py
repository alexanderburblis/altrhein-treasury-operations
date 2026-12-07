"""Swiss risk-mitigation duties for non-cleared OTC derivatives, mapped to the desk's controls.

Sources: FinfraG (FinMIA, SR 958.1) Art. 104, 108, 109, 110 and FinfraV (FinMIO, SR 958.11)
Art. 95, 96, 97, 100, 100a, 101a, 104. Text checked against the published ordinance in December
2026. Altrhein is a financial counterparty and below the CHF 8bn initial-margin threshold.
"""
import pandas as pd

CONTROLS = [
    {"duty": "Timely confirmation", "source": "FinfraG Art. 108 let. a; FinfraV Art. 95",
     "rule": "Mutual confirmation within 2 business days; 3 if concluded after 16:00; one extra day for complex trades or small counterparties",
     "control": "Confirmation matching run 09:30 and 15:00; unconfirmed trades aged against their deadline",
     "kpi": "Share confirmed within deadline; trades past deadline",
     "emir": "EMIR: T+1 for financial counterparties"},
    {"duty": "Portfolio reconciliation", "source": "FinfraG Art. 108 let. b; FinfraV Art. 96",
     "rule": "Key terms and valuations; every business day from 500 outstanding trades, weekly from 51 to 499, quarterly up to 50",
     "control": "Frequency derived per counterparty from the outstanding count; trade-level rec of population, key fields and MTM",
     "kpi": "Recs done on schedule; open breaks by age and value",
     "emir": "EMIR: same bands for financial counterparties"},
    {"duty": "Dispute resolution", "source": "FinfraG Art. 108 let. c; FinfraV Art. 97",
     "rule": "Record each dispute with duration, counterparty and amount; escalate disputes not resolved within 5 business days",
     "control": "Dispute log from the margin process; automatic escalation on day 5",
     "kpi": "Open disputes by age and value; disputes over 5 business days",
     "emir": "EMIR adds reporting of disputes over EUR 15m open 15 business days"},
    {"duty": "Portfolio compression", "source": "FinfraG Art. 108 let. d",
     "rule": "Compress where it meaningfully reduces counterparty risk; where not done, document why at least every six months (FinfraV Art. 98)",
     "control": "Half-yearly assessment, bank policy: every counterparty with 500 or more non-cleared trades",
     "kpi": "Counterparties at or above 500 trades", "emir": "EMIR: assessment at least twice a year from 500 trades"},
    {"duty": "Daily valuation", "source": "FinfraG Art. 109",
     "rule": "Outstanding trades valued daily (mark-to-market, or mark-to-model where markets are inactive)",
     "control": "MTM feed loaded by 10:00 and compared with each dealer's valuation", "kpi": "Valuation feed on time",
     "emir": "EMIR: same"},
    {"duty": "Variation margin", "source": "FinfraG Art. 110; FinfraV Art. 101a, 100a, 104",
     "rule": "VM recalculated at least every business day and paid on the calculation day; exchange may be waived below CHF 500,000; collateral from the admissible list, revalued daily",
     "control": "Calls calculated from 10:00 MTM, issued before the CSA cut-off, settlement checked same day",
     "kpi": "Calls issued and settled on time", "emir": "EMIR: minimum transfer amount up to EUR 500,000"},
    {"duty": "Initial margin", "source": "FinfraV Art. 100 para. 3",
     "rule": "Only above CHF 8bn average gross non-cleared notional (March to May month-ends)",
     "control": "Annual threshold test; Altrhein is below it, IM shown for illustration",
     "kpi": "Average gross notional vs CHF 8bn", "emir": "EMIR: EUR 8bn"},
    {"duty": "Trade reporting", "source": "FinfraG Art. 104",
     "rule": "Report to a trade repository by the business day after conclusion, modification or termination",
     "control": "T+1 reporting check against the trade population", "kpi": "Reports accepted by the repository",
     "emir": "EMIR: both counterparties report (the financial counterparty reports for a small NFC)"},
]


def control_table() -> pd.DataFrame:
    return pd.DataFrame(CONTROLS)
