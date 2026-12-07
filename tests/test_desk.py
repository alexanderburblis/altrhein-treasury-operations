"""Checks for the desk calculations and every figure in docs/worked_examples.md."""
import sys
from datetime import date
from pathlib import Path

import math

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import calendars as cal  # noqa: E402
import collateral as col  # noqa: E402
import desk_data as dd  # noqa: E402
import instruments as ins  # noqa: E402
import recon  # noqa: E402
import sft  # noqa: E402
import worked_examples as we  # noqa: E402


@pytest.fixture(scope="module")
def desk():
    return dd.build()


# Calendars and day counts -------------------------------------------------------
def test_easter_and_swiss_holidays():
    assert cal.easter(2026) == date(2026, 4, 5)
    assert not cal.is_business_day(date(2026, 8, 1))          # Swiss National Day
    assert not cal.is_business_day(date(2026, 5, 14))         # Ascension 2026
    assert cal.is_business_day(date(2026, 5, 14), "TARGET")


def test_thirty360_full_year_and_month_end():
    assert cal.thirty360(date(2025, 12, 1), date(2026, 12, 1)) == 1.0
    assert cal.thirty360(date(2026, 1, 31), date(2026, 3, 31)) == pytest.approx(60 / 360)


def test_cds_roll_date_adjusted_to_monday():
    assert cal.following(date(2026, 12, 20), "TARGET") == date(2026, 12, 21)


# Rates and instruments --------------------------------------------------------
def test_compounding_a_flat_rate_returns_that_rate():
    fx = {d: 0.01 for d in cal.business_days(date(2026, 1, 1), date(2026, 12, 31))}
    r, rows = ins.compounded_in_arrears(fx, date(2026, 3, 2), date(2026, 6, 1), "CH")
    assert r == pytest.approx(0.01, rel=5e-3)            # compounding adds a hair above simple
    assert r > 0.01
    assert sum(x["days"] for x in rows) == (rows[-1]["obs_date"] - rows[0]["obs_date"]).days + rows[-1]["days"]


def test_irs_coupon_worked_example():
    c = dd.example_irs_coupon()
    assert c["fixed_amount"] == 252_000.0
    assert c["net_to_altrhein"] == pytest.approx(c["fixed_amount"] - c["floating_amount"])
    assert c["rate_known_on"] == date(2026, 11, 27)


def test_ccs_notional_flows_net_to_zero_and_reset_direction():
    flows = dd.ccs_e0044()
    usd_notional = sum(f["usd"] for f in flows if f["type"] != "Interest")
    assert usd_notional == pytest.approx(0, abs=1)
    reset = [f for f in flows if f["type"] == "MTM notional reset"][0]
    assert reset["usd"] < 0          # CHF strengthened, USD notional up, Altrhein pays the increase


def test_cds_premium_and_upfront_signs():
    k = we.cds_example()
    assert k["next"]["payment_date"] == date(2026, 12, 21) and k["next"]["days"] == 91
    assert k["next"]["premium"] == pytest.approx(-25_277.78, abs=0.01)
    assert k["upfront_150"] > 0 > k["upfront_70"]


# Margin -----------------------------------------------------------------------
def test_margin_call_worked_example():
    m = we.margin_call_example()
    assert m["held"] == 3_800_000
    assert m["call"]["shortfall"] == pytest.approx(572_400)
    assert m["call"]["amount"] == 580_000                     # rounded up to CHF 10k
    assert m["split"]["undisputed"] + m["split"]["disputed"] == 580_000
    assert m["split"]["disputed"] > m["csa"].mtm_tolerance
    assert m["driver"]["trade_id"] == "D-IRS-07"
    assert m["driver"]["mtm_diff"] == pytest.approx(m["coupon"])
    assert not m["residual_moves"]                            # residual below MTA: dispute closes
    assert abs(m["other_diff"]) < m["csa"].mtm_tolerance


def test_below_mta_nothing_moves_and_returns_round_down():
    csa = col.CSA("X", mta=250_000, rounding=10_000)
    assert col.variation_margin(1_200_000, 1_000_000, csa)["amount"] == 0
    ret = col.variation_margin(500_000, 1_000_000, csa)
    assert ret["amount"] == -500_000 and ret["action"] == "Return call received"
    assert col.variation_margin(495_001, 1_000_000, csa)["amount"] == -500_000
    assert col.variation_margin(4_372_400, 3_800_000, col.CSA("X", threshold_cpty=1_000_000))["amount"] == -420_000  # threshold 1m: return 427,600 rounded down


def test_standardised_im_formula():
    im = we.im_example()
    assert im["gross_im"] == 3_180_000
    assert im["net_im"] == pytest.approx(0.4 * im["gross_im"] + 0.6 * im["ngr"] * im["gross_im"])


@pytest.mark.parametrize("cpty", list(dd.CSAS))
def test_margin_row_matches_its_csa(desk, cpty):
    """Each row of today's margin run checked against its own CSA terms."""
    r = desk["FactMarginToday"].set_index("cpty").loc[cpty]
    csa = dd.CSAS[cpty]
    assert (r["threshold"], r["mta"], r["rounding"]) == (csa.threshold_cpty, csa.mta, csa.rounding)
    mtm = r["mtm_altrhein"] if r["call_basis"] != "Dealer MTM" else r["mtm_dealer"]
    owed = col.credit_support_amount(mtm, csa) - (r["collateral_held"] + r["in_transit"])     # + = to Altrhein
    if abs(owed) < csa.mta:
        assert r["action"] == "No call (below MTA)" and r["call_amount"] == 0
        return
    assert abs(r["call_amount"]) % csa.rounding == 0
    delivery = (owed > 0 and r["collateral_held"] >= 0) or (owed < 0 and r["collateral_held"] <= 0)
    expected = math.ceil(abs(owed) / csa.rounding) * csa.rounding if delivery else math.floor(abs(owed) / csa.rounding) * csa.rounding
    assert abs(r["call_amount"]) == expected                         # deliveries rounded up, returns down
    assert (r["call_amount"] > 0) == (owed > 0)
    kind = ("Call" if delivery else "Return call") + (" issued" if owed > 0 else " received")
    assert r["action"].split(",")[0] == kind
    assert r["undisputed"] + r["disputed"] == pytest.approx(r["call_amount"])


def test_margin_run_has_every_action_type(desk):
    acts = set(desk["FactMarginToday"]["action"])
    assert {"Call issued", "Return call issued", "Call received", "No call (below MTA)"} <= acts


def test_calls_before_cutoff_count_only_issued_calls(desk):
    c = desk["FactMarginToday"]
    issued = c[c["call_amount"] > 0]
    assert c.loc[c["call_amount"] <= 0, "issued_by_cutoff"].isna().all()
    assert (len(issued), int(issued["issued_by_cutoff"].astype(bool).sum())) == (3, 2)


def test_dealer_b_dispute_explained_by_its_ccs_breaks(desk):
    c = desk["FactMarginToday"].set_index("cpty").loc["Dealer B"]
    br = desk["FactRecBreaks"].query("cpty == 'Dealer B'")
    d = desk["FactDisputes"].query("cpty == 'Dealer B'")
    assert c["action"] == "Call received" and c["call_basis"] == "Dealer MTM"
    assert len(d) == 1 and d["amount"].iloc[0] == abs(c["disputed"])
    assert abs(br["mtm_diff"].sum() - abs(c["disputed"])) < dd.CSAS["Dealer B"].mtm_tolerance


def test_disputes_tie_to_margin_run(desk):
    d, c = desk["FactDisputes"].set_index("cpty"), desk["FactMarginToday"].set_index("cpty")
    for cpty in c.index[c["disputed"] != 0]:
        assert d.loc[cpty, "amount"] == abs(c.loc[cpty, "disputed"])
        assert d.loc[cpty, "cause"] == c.loc[cpty, "dispute_cause"]
    assert d.loc[d["escalate"], "amount"].sum() == 610_000


def test_every_dispute_and_exception_has_a_cause(desk):
    assert desk["FactDisputes"]["cause"].str.len().gt(0).all()
    assert desk["FactExceptions"]["cause"].str.len().gt(0).all()


def test_dealer_e_dispute_is_the_haircut_gap(desk):
    c = desk["FactMarginToday"].set_index("cpty").loc["Dealer E"]
    gap = 11_700_000 * (0.04 - 0.005)
    assert gap == pytest.approx(409_500)
    assert c["collateral_held_dealer_view"] - c["collateral_held"] == pytest.approx(gap)
    ours = math.ceil(c["shortfall"] / 50_000) * 50_000
    theirs = math.ceil((c["mtm_dealer"] - c["collateral_held_dealer_view"]) / 50_000) * 50_000
    assert (ours, theirs, ours - theirs) == (c["call_amount"], c["undisputed"], c["disputed"]) == (1_150_000, 750_000, 400_000)


def test_dealer_g_dispute_sized_to_missing_trade(desk):
    g = desk["FactDealerValuation"].query("trade_id == 'G-9001'")["mtm"].iloc[0]
    assert desk["FactDisputes"].set_index("cpty").loc["Dealer G", "amount"] == round(abs(g), -4)


def test_cutoffs_per_csa(desk):
    c = desk["FactMarginToday"].set_index("cpty")
    assert c.loc["Dealer E", "cutoff"] == "10:00" and c.loc["Dealer D", "cutoff"] == "13:00"
    issued = c[c["call_amount"] > 0]
    assert (issued["issued_by_cutoff"].astype(bool) == (issued["issued_at"] <= issued["cutoff"])).all()
    assert issued.index[~issued["issued_by_cutoff"].astype(bool)].tolist() == ["Dealer E"]


def test_three_way_risk_rec(desk):
    r = desk["FactRiskRec"]
    assert r.groupby("leg").size().to_dict() == {"1 Front office vs booking": 4, "2 Booking vs counterparty": 10, "3 Margin MTM vs risk MTM": 2}
    leg3 = r[r["leg"].str.startswith("3")].set_index("trade_id")
    assert leg3.loc["D-IRS-07", "value_chf"] == pytest.approx(dd.example_irs_coupon()["net_to_altrhein"])


def test_collateral_chain_and_interest(desk):
    mv = desk["FactCollateralMovements"]
    d = mv[mv["cpty"] == "Dealer D"]
    assert d["amount_chf"].iloc[0] == 300_000 and d["status"].iloc[-1] == "Matched"
    assert mv[mv["cpty"] == "Dealer H"]["amount_chf"].iloc[0] == 300_000
    i = desk["FactCollateralInterest"].set_index("cpty")
    r = i.loc["Dealer A"]
    assert r["interest_chf"] == pytest.approx(-r["cash_balance"] * r["rate"] * r["days"] / 360, abs=0.01)
    assert desk["FactCollateralBalances"].set_index("cpty").loc["Dealer D", "total_chf"] == 3_800_000


def test_pending_collateral_is_netted_in_the_margin_run(desk):
    """Dealer H's 24 Nov return (CHF 180k) is in transit: still in the holdings, netted before today's call."""
    h = desk["FactMarginToday"].set_index("cpty").loc["Dealer H"]
    assert h["collateral_held"] == pytest.approx(-869_280) and h["in_transit"] == 180_000
    assert h["shortfall"] == pytest.approx(483_435 - 180_000)
    assert (h["action"], h["call_amount"], h["undisputed"]) == ("Return call issued", 300_000, 300_000)
    assert "Dealer H" not in set(desk["FactDisputes"]["cpty"])
    fail = desk["FactExceptions"].query("cause == 'Settlement'")["exception"].iloc[0]
    assert fail.startswith("Settlement fail: 24 Nov return CHF 180k")


def test_late_call_settles_next_business_day(desk):
    e = desk["FactMarginToday"].set_index("cpty").loc["Dealer E"]
    assert e["action"] == "Call issued, settles 2 Dec" and e["undisputed"] == 750_000


# Repo and SLB -------------------------------------------------------------------
def test_repo_prices_and_margin_maintenance():
    r = we.repo_example()
    assert r["repo"].purchase_price == 49_980_000
    assert r["repo"].repurchase_price == pytest.approx(49_980_000 * (1 + 0.0025 * 30 / 360))
    assert r["mm"]["margin_call"] > 0 and r["mm"]["called_by"] == "Altrhein"


def test_securities_lending():
    s = we.slb_example()
    assert s["loan"].required_collateral == pytest.approx(4_137_000)
    assert s["remargin"] == pytest.approx(113_400)
    assert s["dividend"] == 124_000


# Reconciliation and FinfraG --------------------------------------------------
@pytest.mark.parametrize("n,freq", [(500, "Every business day"), (499, "Weekly"), (51, "Weekly"), (50, "Quarterly")])
def test_finfrag_reconciliation_bands(n, freq):
    assert recon.finfrag_frequency(n) == freq


def test_rec_statuses_found(desk):
    r = desk["FactRecTrades"]
    found = set(r["status"])
    assert {"Matched", "Field break", "Missing at counterparty", "Missing at Altrhein", "MTM outside tolerance"} <= found
    assert (r[r["cpty"] == "Dealer D"]["status"] != "Matched").sum() == 1


def test_compression_flag_only_for_dealer_a(desk):
    f = desk["FactRecFrequency"]
    assert f.loc[f["compression_check"], "cpty"].tolist() == ["Dealer A"]


def test_disputes_escalate_from_day_five(desk):
    d = desk["FactDisputes"]
    assert (d["escalate"] == (d["age_bd"] >= 5)).all()
    assert d["escalate"].sum() == 2


def test_lifecycle_flags(desk):
    lc = desk["FactLifecycle"]
    assert set(lc.loc[lc["status"] != "Ready", "trade_id"]) == {"C-0007", "F-0021"}


def test_worked_examples_doc_is_current():
    assert (ROOT / "docs" / "worked_examples.md").read_text(encoding="utf-8") == we.render()
