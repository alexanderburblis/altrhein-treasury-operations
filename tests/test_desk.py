"""Checks for the desk calculations and every figure in docs/worked_examples.md."""
import sys
from datetime import date
from pathlib import Path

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
    assert ret["amount"] == -500_000 and ret["action"] == "Return to counterparty"
    assert col.variation_margin(495_001, 1_000_000, csa)["amount"] == -500_000
    assert col.variation_margin(4_372_400, 3_800_000, col.CSA("X", threshold_cpty=1_000_000))["amount"] == -420_000  # threshold 1m: return 427,600 rounded down


def test_standardised_im_formula():
    im = we.im_example()
    assert im["gross_im"] == 3_180_000
    assert im["net_im"] == pytest.approx(0.4 * im["gross_im"] + 0.6 * im["ngr"] * im["gross_im"])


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
    assert d["escalate"].sum() == 3


def test_lifecycle_flags(desk):
    lc = desk["FactLifecycle"]
    assert set(lc.loc[lc["status"] != "Ready", "trade_id"]) == {"C-0007", "F-0021"}


def test_worked_examples_doc_is_current():
    assert (ROOT / "docs" / "worked_examples.md").read_text(encoding="utf-8") == we.render()
