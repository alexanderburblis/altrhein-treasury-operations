"""Margin under a CSA: variation margin call, dispute split and illustrative initial margin."""
from __future__ import annotations

from dataclasses import dataclass, field
import math

# Haircuts on eligible collateral by residual maturity (BCBS-IOSCO standardised schedule,
# used here as the CSA schedule).
HAIRCUTS = {
    ("CHF cash", None): 0.0,
    ("Swiss Confederation bond", "0-1y"): 0.005,
    ("Swiss Confederation bond", "1-5y"): 0.02,
    ("Swiss Confederation bond", "5y+"): 0.04,
}


@dataclass
class CSA:
    cpty: str
    threshold_cpty: float = 0.0      # exposure the counterparty may run unsecured
    threshold_us: float = 0.0
    mta: float = 250_000.0
    rounding: float = 10_000.0
    ia_cpty: float = 0.0             # independent amount posted by the counterparty
    ia_us: float = 0.0
    eligible: tuple = ("CHF cash", "Swiss Confederation bond")
    valuation_agent: str = "Altrhein"
    notification_cutoff: str = "13:00 CET"
    mtm_tolerance: float = 100_000.0  # MTM difference accepted without dispute


@dataclass
class Holding:
    asset: str
    bucket: str | None
    market_value: float

    @property
    def haircut(self) -> float:
        return HAIRCUTS[(self.asset, self.bucket)]

    @property
    def collateral_value(self) -> float:
        return self.market_value * (1 - self.haircut)


def collateral_value(holdings: list[Holding]) -> float:
    """Post-haircut value; positive = collateral we hold, negative = collateral we posted."""
    return sum(h.collateral_value for h in holdings)


def round_up(x: float, step: float) -> float:
    return math.ceil(round(x / step, 9)) * step


def round_down(x: float, step: float) -> float:
    return math.floor(round(x / step, 9)) * step


def credit_support_amount(mtm: float, csa: CSA) -> float:
    """Collateral Altrhein should hold (+) or have posted (-) for a given MTM from its view."""
    if mtm >= 0:
        req = max(mtm - csa.threshold_cpty, 0.0)
    else:
        req = min(mtm + csa.threshold_us, 0.0)
    return req + csa.ia_cpty - csa.ia_us


def variation_margin(mtm: float, held: float, csa: CSA) -> dict:
    """Margin call for one valuation date, from Altrhein's side.

    shortfall = credit support amount - collateral held (post-haircut).
    Four outcomes above the minimum transfer amount:
      Call issued          counterparty delivers more collateral to Altrhein   (delivery: rounded up)
      Return call issued   counterparty returns collateral Altrhein posted     (return: rounded down)
      Call received        Altrhein delivers more collateral                    (delivery: rounded up)
      Return call received Altrhein returns collateral it holds                 (return: rounded down)
    Positive amount = collateral comes to Altrhein. Below the MTA nothing moves.
    """
    csa_amt = credit_support_amount(mtm, csa)
    shortfall = csa_amt - held
    if abs(shortfall) < csa.mta:
        return {"credit_support_amount": csa_amt, "shortfall": shortfall, "action": "No call (below MTA)", "amount": 0.0}
    if shortfall > 0:
        if held >= 0:
            action, amount = "Call issued", round_up(shortfall, csa.rounding)
        else:
            action, amount = "Return call issued", round_down(shortfall, csa.rounding)
    else:
        if held > 0:
            action, amount = "Return call received", -round_down(-shortfall, csa.rounding)
        else:
            action, amount = "Call received", -round_up(-shortfall, csa.rounding)
    return {"credit_support_amount": csa_amt, "shortfall": shortfall, "action": action, "amount": amount}


def dispute_split(call: float, other_mtm: float, held: float, csa: CSA) -> dict:
    """The paying side settles what its own valuation supports; the rest is disputed.

    For a call Altrhein issues, `other_mtm` is the dealer's MTM and the dealer pays the
    undisputed part. For a call Altrhein receives (computed on the dealer's MTM), `other_mtm`
    is Altrhein's MTM and Altrhein pays the undisputed part. Undisputed settles the same day.
    """
    theirs = variation_margin(other_mtm, held, csa)["amount"]
    if call >= 0:
        undisputed = min(max(theirs, 0.0), call)
    else:
        undisputed = max(min(theirs, 0.0), call)
    return {"called": call, "undisputed": undisputed, "disputed": call - undisputed}


# Initial margin, standardised schedule (illustrative) ---------------------------
IM_SCHEDULE = {  # % of notional
    ("Interest rate", "0-2y"): 0.01, ("Interest rate", "2-5y"): 0.02, ("Interest rate", "5y+"): 0.04,
    ("Credit", "0-2y"): 0.02, ("Credit", "2-5y"): 0.05, ("Credit", "5y+"): 0.10,
    ("FX", None): 0.06, ("Equity", None): 0.15, ("Commodity", None): 0.15,
}


def standardised_im(trades: list[dict]) -> dict:
    """Net standardised IM = 0.4 x gross + 0.6 x NGR x gross.

    trades: dicts with asset_class, bucket, notional, replacement_cost (MTM).
    NGR = net replacement cost / gross replacement cost.
    """
    gross = sum(t["notional"] * IM_SCHEDULE[(t["asset_class"], t.get("bucket"))] for t in trades)
    net_rc = max(sum(t["replacement_cost"] for t in trades), 0.0)
    gross_rc = sum(max(t["replacement_cost"], 0.0) for t in trades)
    ngr = net_rc / gross_rc if gross_rc else 0.0
    return {"gross_im": gross, "ngr": ngr, "net_im": 0.4 * gross + 0.6 * ngr * gross}
