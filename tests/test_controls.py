"""Checks that every planted issue is found by the measures, plus basic invariants."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import generate_data as g  # noqa: E402
import metrics as m  # noqa: E402


@pytest.fixture(scope="session")
def t():
    g.main()
    return m.load()


def test_seed_is_reproducible(t):
    again = g.main()
    pd.testing.assert_frame_equal(again["FactTrades"].reset_index(drop=True),
                                  m.load()["FactTrades"].assign(trade_date=lambda d: d.trade_date, maturity=lambda d: d.maturity).reset_index(drop=True),
                                  check_dtype=False)


def test_breaks_close_after_they_open(t):
    nb = t["FactNostroBreaks"].dropna(subset=["close_date"])
    assert (nb["close_date"] >= nb["open_date"]).all()


def test_usd_duplicate_is_the_largest_open_break(t):
    v = m.open_break_value_by_bucket(t["FactNostroBreaks"]).sum(axis=1)
    peak = v.idxmax()
    assert g.DUPLICATE_OPEN <= peak < g.DUPLICATE_CLOSE
    assert v.max() >= g.DUPLICATE_USD * g.FX_TO_CHF["USD"] / 1e6


def test_duplicate_ages_into_six_to_ten_days(t):
    o = m.open_breaks(t["FactNostroBreaks"], pd.Timestamp("2026-10-26"))
    dup = o[o["reason"] == "Duplicate receipt"]
    assert len(dup) == 1 and dup["bucket"].iloc[0] == "6–10 days"


def test_dealer_f_is_the_only_dealer_below_target(t):
    c = m.confirmed_within_t1(t["FactConfirmations"])
    assert c.idxmin() == "Dealer F"
    assert (c.drop("Dealer F") >= 90).all() and c["Dealer F"] < 50


def test_dealer_c_reset_breaks_only_while_calendar_wrong(t):
    pr = t["FactPortfolioRecon"]
    c = pr[(pr["cpty"] == "Dealer C") & (pr["break_type"] == "Rate / reset")]
    during = c[(c["recon_date"] >= g.DEALER_C_START) & (c["recon_date"] < g.DEALER_C_FIX)]
    after = c[c["recon_date"] >= g.DEALER_C_FIX]
    assert (during["breaks"] >= 4).all()
    assert after["breaks"].max() <= 3


def test_dealer_b_month_end_disputes(t):
    d = m.disputes_by_month(t["FactMarginCalls"])
    for month in ["2026-09-01", "2026-10-01", "2026-11-01"]:
        row = d.loc[pd.Timestamp(month)]
        assert row.idxmax() == "Dealer B"


def test_custodian_2_october_recall_fails(t):
    st = t["FactSettlements"]
    c2 = m.fail_rate_by_month(st, "Custodian 2")
    assert c2.idxmax() == pd.Timestamp("2026-10-01") and c2.max() > 15
    assert (st[st["fail_reason"] == "Late return by custodian"]["cpty"] == "Custodian 2").all()


def test_margin_on_time_rate_is_a_percentage(t):
    assert 90 <= m.margin_on_time(t["FactMarginCalls"]) <= 100


def test_tiles_have_five_values(t):
    assert len(m.tiles(t)) == 5
