"""Trade-level portfolio reconciliation against a dealer's file, and the FinfraG frequency test."""
from __future__ import annotations

import pandas as pd

KEY_FIELDS = ["product", "notional", "ccy", "maturity", "fixed_rate"]


def reconcile(ours: pd.DataFrame, theirs: pd.DataFrame, tolerance: float) -> pd.DataFrame:
    """Match on trade_id (UTI in practice). Each row ends up Matched, Field break,
    Missing at counterparty, Missing at Altrhein, or MTM outside tolerance."""
    m = ours.merge(theirs, on="trade_id", how="outer", suffixes=("_ours", "_theirs"), indicator=True)
    rows = []
    for _, r in m.iterrows():
        if r["_merge"] == "left_only":
            status, field = "Missing at counterparty", ""
        elif r["_merge"] == "right_only":
            status, field = "Missing at Altrhein", ""
        else:
            diffs = [f for f in KEY_FIELDS if str(r[f + "_ours"]) != str(r[f + "_theirs"])]
            if diffs:
                status, field = "Field break", ", ".join(diffs)
            elif abs(r["mtm_ours"] - r["mtm_theirs"]) > tolerance:
                status, field = "MTM outside tolerance", "mtm"
            else:
                status, field = "Matched", ""
        rows.append({"trade_id": r["trade_id"], "cpty": r.get("cpty_ours") if pd.notna(r.get("cpty_ours")) else r.get("cpty_theirs"),
                     "status": status, "field": field,
                     "mtm_ours": r.get("mtm_ours"), "mtm_theirs": r.get("mtm_theirs"),
                     "mtm_diff": (r.get("mtm_ours") or 0) - (r.get("mtm_theirs") or 0)})
    return pd.DataFrame(rows)


def finfrag_frequency(outstanding: int) -> str:
    """Required portfolio reconciliation frequency, Art. 96 para. 4 FinfraV
    (financial counterparties and large non-financial counterparties)."""
    if outstanding >= 500:
        return "Every business day"
    if outstanding >= 51:
        return "Weekly"
    return "Quarterly"


def compression_required(outstanding_uncleared: int) -> bool:
    """Altrhein policy for Art. 108 let. d FinfraG / Art. 98 FinfraV: compression is assessed half-yearly for
    counterparties with 500 or more non-centrally cleared OTC trades (the EMIR test, used here as the bank's
    trigger). FinfraV Art. 98 itself sets no trade count: where compression is not done, the reason is
    documented at least every six months."""
    return outstanding_uncleared >= 500
