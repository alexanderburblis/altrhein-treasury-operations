"""Desk report pages for Tuesday 1 December 2026, each titled by the signal it shows.

Pages follow the Power BI report layout in powerbi/ (same tables, same measures), rendered
here with matplotlib so the repository builds anywhere.
Run:  python src/desk_pages.py   (writes charts/desk_*.png)
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import pandas as pd

import desk_data as dd
import metrics as m

OUT = Path(__file__).resolve().parents[1] / "charts"
NAVY, BLUE, LIGHT, RED, AMBER, GREEN, GREY, INK = "#17365D", "#2E75B6", "#9DC3E6", "#C0392B", "#E69F00", "#2E7D32", "#8C8C8C", "#333333"
plt.rcParams.update({"font.family": "Liberation Sans", "font.size": 9, "axes.edgecolor": "#BFBFBF",
                     "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 10,
                     "axes.titleweight": "bold", "axes.titlecolor": NAVY, "axes.titlelocation": "left"})


def mchf(x: float) -> str:
    return f"CHF {x / 1e6:,.2f}m" if abs(x) >= 1e6 else f"CHF {x / 1e3:,.0f}k"


def page(title: str, signal: str, n: int):
    fig = plt.figure(figsize=(16, 9), dpi=150, facecolor="white")
    fig.text(0.015, 0.968, f"Altrhein Privatbank · Treasury Operations · Tue 1 Dec 2026 · page {n}", fontsize=9, color=GREY)
    fig.text(0.015, 0.935, title, fontsize=17, fontweight="bold", color=NAVY, va="top")
    fig.text(0.015, 0.885, signal, fontsize=12, color=RED, va="top")
    fig.text(0.985, 0.012, "Fictional bank, synthetic data · github.com/alexanderburblis/altrhein-treasury-operations",
             fontsize=7.5, color=GREY, ha="right")
    return fig


def cards(fig, items, y=0.74, h=0.10, x0=0.015, x1=0.985):
    n = len(items); w = (x1 - x0 - 0.01 * (n - 1)) / n
    for i, (k, v, flag) in enumerate(items):
        x = x0 + i * (w + 0.01)
        fig.patches.append(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.006",
                                          transform=fig.transFigure, fc="#F7F9FC", ec="#D9D9D9", lw=0.8))
        fig.text(x + 0.008, y + h - 0.02, k, fontsize=8.5, color=GREY, va="top")
        fig.text(x + 0.008, y + 0.016, v, fontsize=17, fontweight="bold", color=RED if flag else NAVY)


def table(ax, df: pd.DataFrame, col_w=None, flag_col=None, fs=8.2):
    ax.axis("off")
    t = ax.table(cellText=df.values, colLabels=df.columns, loc="upper left", cellLoc="left", colLoc="left",
                 colWidths=col_w)
    t.auto_set_font_size(False); t.set_fontsize(fs); t.scale(1, 1.32)
    for (r, c), cell in t.get_celld().items():
        cell.set_edgecolor("#E6E6E6")
        if r == 0:
            cell.set_text_props(color="white", weight="bold"); cell.set_facecolor(NAVY)
        elif flag_col is not None and df.iloc[r - 1][flag_col] not in ("Ready", "On track", "Matched", "OK", "Issued 09:40", "Settled"):
            cell.set_text_props(color=RED)
    return t


# Page 1 ---------------------------------------------------------------------
def morning(t, hist):
    cash, lc, calls, disp = t["FactCash"], t["FactLifecycle"], t["FactMarginToday"], t["FactDisputes"]
    unfunded = lc[lc["status"] == "Not funded"].iloc[0]
    usd_eod = cash.loc[cash["ccy"] == "USD", "actual_eod_m"].iloc[0]
    not_ready = (lc["status"] != "Ready").sum()
    sig = (f"USD {abs(unfunded['amount_ccy']) / 1e6:.1f}m CCS final exchange tomorrow is not funded (USD nostro end of day {usd_eod:.1f}m) · "
           f"{not_ready} of {len(lc)} lifecycle events need action · GBP statement late")
    fig = page("Morning desk overview", sig, 1)
    out_calls = calls[calls["call_amount"] > 0]
    in_calls = calls[calls["call_amount"] < 0]
    cards(fig, [("Statements received 07:30", f"{int(cash['received'].sum())} of {len(cash)}", not cash["received"].all()),
                ("Events today / tomorrow", f"{(lc['value_date'] == dd.DESK_DAY).sum()} / {(lc['value_date'] == dd.TOMORROW).sum()}", False),
                ("Events not ready", f"{not_ready}", not_ready > 0),
                ("Margin calls issued", f"{len(out_calls)} · {mchf(out_calls['call_amount'].sum())}", False),
                ("Margin calls received", f"{len(in_calls)} · {mchf(-in_calls['call_amount'].sum())}", False),
                ("Settlement fail rate, Nov", m.tiles(hist)["Settlement fails, Nov"], False)])
    gs = fig.add_gridspec(2, 2, left=0.05, right=0.985, top=0.66, bottom=0.06, hspace=0.45, wspace=0.12, width_ratios=[1, 1.5])
    ax = fig.add_subplot(gs[0, 0])
    c = cash[cash["ccy"] != "CHF"]
    x = range(len(c))
    ax.bar([i - 0.18 for i in x], c["forecast_eod_m"], 0.36, color=LIGHT, label="Forecast")
    ax.bar([i + 0.18 for i in x], c["actual_eod_m"], 0.36, color=NAVY, label="Actual")
    ax.axhline(40, color=RED, ls="--", lw=1); ax.text(-0.4, 44, "USD needed tomorrow: 40.0m", color=RED, fontsize=8)
    ax.set_xticks(list(x)); ax.set_xticklabels(c["ccy"]); ax.legend(frameon=False, fontsize=8)
    ax.set_title("End-of-day nostro balance vs forecast, m (CHF at SNB: 1,812.4m vs 1,806.1m)")
    ax = fig.add_subplot(gs[1, 0])
    st = hist["FactSettlements"]
    nov = st[st["settle_date"].dt.month == 11]
    fr = nov.groupby("cpty")["failed"].mean().mul(100).sort_values()
    ax.barh(fr.index, fr.values, color=[RED if v > 10 else BLUE for v in fr.values])
    ax.axvline(10, color=GREY, ls="--", lw=0.8)
    ax.set_title("Repo / SLB settlement fail rate by counterparty, November, %")
    ax = fig.add_subplot(gs[:, 1])
    v = lc.assign(when=lc["value_date"].map(lambda d: "Today" if d == dd.DESK_DAY else "Tomorrow"),
                  amount=lc.apply(lambda r: f"{r['ccy']} {r['amount_ccy']:,.0f}", axis=1))[["when", "trade_id", "cpty", "event", "amount", "status"]]
    v.columns = ["When", "Trade", "Counterparty", "Event", "Amount", "Status"]
    ax.set_title("Lifecycle events today and tomorrow: confirmed and funded?")
    table(ax, v, col_w=[0.08, 0.09, 0.1, 0.45, 0.17, 0.11], flag_col="Status", fs=8)
    fig.savefig(OUT / "desk_1_morning.png", facecolor="white"); plt.close(fig)


# Page 4 ---------------------------------------------------------------------
def collateral_page(t, hist):
    calls, disp, hold = t["FactMarginToday"], t["FactDisputes"], t["FactCollateral"]
    old = disp[disp["escalate"]]
    d = calls[calls["cpty"] == dd.EXAMPLE_CPTY].iloc[0]
    sig = (f"{len(old)} disputes open 5+ business days, {mchf(old['amount'].sum())}, escalated (FinfraV Art. 97) · "
           f"Dealer D call {mchf(d['call_amount'])}: {mchf(d['undisputed'])} received, {mchf(d['disputed'])} disputed (as of 11:00)")
    fig = page("Collateral and margin", sig, 4)
    issued = calls[calls["call_amount"] > 0]
    on_time = issued["issued_by_cutoff"].astype(bool).mean() * 100
    cards(fig, [("Calls issued / received", f"{(calls['call_amount'] > 0).sum()} / {(calls['call_amount'] < 0).sum()}", False),
                ("Issued before CSA cut-off", f"{on_time:.0f}%", on_time < 100),
                ("Open disputes", f"{len(disp)} · {mchf(disp['amount'].sum())}", False),
                ("Disputes 5+ business days", f"{len(old)} · {mchf(old['amount'].sum())}", len(old) > 0),
                ("Margin calls on time, Jul–Nov", f"{m.margin_on_time(hist['FactMarginCalls']):.1f}%", False)])
    gs = fig.add_gridspec(2, 2, left=0.11, right=0.985, top=0.66, bottom=0.06, hspace=0.3, wspace=0.18, width_ratios=[1.35, 1], height_ratios=[1.1, 1])
    ax = fig.add_subplot(gs[0, :])
    v = calls[["cpty", "mtm_altrhein", "mtm_dealer", "collateral_held", "shortfall", "threshold", "mta", "rounding", "action", "call_amount", "undisputed", "disputed"]].copy()
    for ccol in ["mtm_altrhein", "mtm_dealer", "collateral_held", "shortfall", "threshold", "mta", "rounding", "call_amount", "undisputed", "disputed"]:
        v[ccol] = v[ccol].map(lambda x: f"{x:,.0f}")
    v.columns = ["Counterparty", "MTM Altrhein", "MTM dealer", "Collateral held", "Shortfall", "Threshold", "MTA", "Rounding", "Action", "Call", "Undisputed", "Disputed"]
    ax.set_title("Margin run as of 11:00, CHF (+ = collateral to Altrhein; deliveries rounded up, returns down; Dealer B call on its own MTM)")
    table(ax, v, col_w=[0.07, 0.085, 0.085, 0.085, 0.075, 0.065, 0.065, 0.065, 0.12, 0.075, 0.075, 0.075], fs=7.6)
    ax = fig.add_subplot(gs[1, 0])
    dd_ = disp.sort_values("age_bd")
    ax.barh(dd_["cpty"] + " (" + dd_["opened"].map(lambda d: d.strftime("%d %b")) + ")", dd_["amount"] / 1e6, color=[RED if e else BLUE for e in dd_["escalate"]])
    for y, (a, age) in enumerate(zip(dd_["amount"], dd_["age_bd"])):
        ax.text(a / 1e6 + 0.01, y, f"{age} bd", va="center", fontsize=8)
    ax.set_title("Open disputes as of 11:00, CHF m (label: age in business days, red = escalated)")
    ax = fig.add_subplot(gs[1, 1])
    h = hold.assign(side=hold["collateral_value"].map(lambda x: "Held by Altrhein" if x > 0 else "Posted by Altrhein"))
    g = h.groupby(["asset", "side"])["collateral_value"].sum().abs().unstack(fill_value=0) / 1e6
    g.plot(kind="bar", ax=ax, color=[NAVY, LIGHT], width=0.6, rot=0)
    for cont in ax.containers:
        ax.bar_label(cont, fmt="%.1f", fontsize=8)
    ax.legend(frameon=False, fontsize=8); ax.set_xlabel("")
    ax.set_title("Collateral by type after haircut, CHF m")
    fig.savefig(OUT / "desk_4_collateral.png", facecolor="white"); plt.close(fig)


# Page 5 ---------------------------------------------------------------------
def recon_page(t):
    rec, freq = t["FactRecTrades"], t["FactRecFrequency"]
    br = rec[rec["status"] != "Matched"]
    sig = (f"{len(br)} breaks across {br['cpty'].nunique()} dealers, {int((br['age_bd'] > 5).sum())} older than 5 business days · "
           f"D-IRS-07 explains Dealer D's dispute (coupon settling today) · Dealer A at 512 trades: compression check due")
    fig = page("Portfolio reconciliation", sig, 5)
    cards(fig, [("Trades reconciled", f"{len(rec):,}", False), ("Matched", f"{(rec['status'] == 'Matched').mean():.1%}", False),
                ("Open breaks", f"{len(br)}", True), ("Breaks > 5 business days", f"{int((br['age_bd'] > 5).sum())}", (br['age_bd'] > 5).any()),
                ("Dealers on daily rec (policy)", f"{len(freq)} of {len(freq)}", False)])
    gs = fig.add_gridspec(2, 2, left=0.05, right=0.985, top=0.66, bottom=0.06, hspace=0.45, wspace=0.3, width_ratios=[1, 1.3])
    ax = fig.add_subplot(gs[0, 0])
    s = br.groupby(["cpty", "status"]).size().unstack(fill_value=0)
    s.plot(kind="barh", stacked=True, ax=ax, color=[RED, AMBER, BLUE, NAVY, GREY][: s.shape[1]], width=0.6)
    ax.legend(frameon=False, fontsize=7.5, loc="upper left", bbox_to_anchor=(1.0, 1.0)); ax.set_ylabel("")
    ax.set_title("Breaks by dealer and type")
    ax = fig.add_subplot(gs[1, 0])
    f = freq[["cpty", "outstanding", "finfrag_minimum", "altrhein_policy", "compression_check"]].copy()
    f["compression_check"] = f["compression_check"].map({True: "Due", False: "-"})
    f.columns = ["Dealer", "Outstanding", "FinfraV Art. 96 minimum", "Altrhein policy", "Compression"]
    ax.set_title("Reconciliation frequency: legal minimum vs policy")
    table(ax, f, col_w=[0.15, 0.15, 0.27, 0.25, 0.16], fs=8)
    ax = fig.add_subplot(gs[:, 1])
    v = br.sort_values(["age_bd"], ascending=False)[["trade_id", "cpty", "status", "field", "mtm_diff", "age_bd"]].copy()
    v["mtm_diff"] = v["mtm_diff"].map(lambda x: "" if pd.isna(x) else f"{x:,.0f}")
    v["age_bd"] = v["age_bd"].map(lambda x: f"{int(x)}")
    v["next"] = v.apply(lambda r: "Fixed today: valuation convention" if r["trade_id"] == "D-IRS-07" else
                        ("Escalate to dealer static data" if int(r["age_bd"]) > 5 else "Chase dealer"), axis=1)
    v.columns = ["Trade", "Dealer", "Status", "Field", "MTM diff", "Age bd", "Next step"]
    ax.set_title("Open breaks, oldest first")
    table(ax, v, col_w=[0.1, 0.1, 0.22, 0.08, 0.1, 0.07, 0.3], fs=8)
    fig.savefig(OUT / "desk_5_reconciliation.png", facecolor="white"); plt.close(fig)


# Page 8 ---------------------------------------------------------------------
def head_page(t, hist):
    disp, rec, freq, lc, calls = t["FactDisputes"], t["FactRecTrades"], t["FactRecFrequency"], t["FactLifecycle"], t["FactMarginToday"]
    conf = m.confirmed_within_t1(hist["FactConfirmations"])
    cs = dd.control_status(t, hist)
    status = list(cs[["duty", "source", "today", "status"]].itertuples(index=False, name=None))
    n_action = sum(s[3] == "Action" for s in status)
    sig = f"{n_action} of 8 FinfraG risk-mitigation controls need action today · Dealer F confirmations and 3 aged disputes are the recurring items"
    fig = page("Department Head pack", sig, 8)
    cards(fig, [("Controls on track", f"{8 - n_action} of 8", False), ("Open disputes", f"{len(disp)} · {mchf(disp['amount'].sum())}", False),
                ("Open rec breaks", f"{int((rec['status'] != 'Matched').sum())}", False),
                ("Lifecycle events not ready", f"{int((lc['status'] != 'Ready').sum())}", True),
                ("Margin calls on time, Jul–Nov", f"{m.margin_on_time(hist['FactMarginCalls']):.1f}%", False)])
    gs = fig.add_gridspec(2, 2, left=0.03, right=0.985, top=0.66, bottom=0.06, hspace=0.42, wspace=0.14, width_ratios=[1.55, 1], height_ratios=[1.25, 1])
    ax = fig.add_subplot(gs[0, 0])
    ax.set_title("FinfraG risk-mitigation duties: control status")
    table(ax, pd.DataFrame(status, columns=["Duty", "Source", "Today", "Status"]), col_w=[0.2, 0.2, 0.48, 0.1], flag_col="Status", fs=8.2)
    ax = fig.add_subplot(gs[1, 0])
    ax.set_title("Exceptions needing a decision today")
    ex = dd.exceptions().drop(columns="order").rename(columns={"exception": "Exception", "owner": "Owner", "due": "By"})
    table(ax, ex, col_w=[0.62, 0.2, 0.14], fs=8.2)
    ax = fig.add_subplot(gs[0, 1])
    legal = m.confirmed_within_deadline(hist["FactConfirmations"]).reindex(conf.index)
    yy = range(len(conf))
    ax.barh([i + 0.2 for i in yy], legal.values, 0.4, color=[RED if x < 100 else NAVY for x in legal.values], label="FinfraV Art. 95 deadline (2 bd)")
    ax.barh([i - 0.2 for i in yy], conf.values, 0.4, color=LIGHT, label="Internal target (T+1)")
    ax.set_yticks(list(yy)); ax.set_yticklabels(conf.index); ax.set_xlim(0, 105)
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=NAVY, label="FinfraV Art. 95 deadline, 2 bd (red: below 100%)"), Patch(color=LIGHT, label="Internal target, T+1")],
              frameon=False, fontsize=7.5, loc="lower right")
    ax.set_title("Confirmations matched in time, Jul–Nov, %")
    ax = fig.add_subplot(gs[1, 1])
    fr = m.fail_rate_by_month(hist["FactSettlements"])
    ax.plot(range(len(fr)), fr.values, color=NAVY, marker="o")
    ax.set_xticks(range(len(fr))); ax.set_xticklabels([d.strftime("%b") for d in fr.index])
    ax.set_title("Repo / SLB settlement fail rate trend, %")
    fig.savefig(OUT / "desk_8_department_head.png", facecolor="white"); plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    t = dd.build(); hist = m.load()
    morning(t, hist); collateral_page(t, hist); recon_page(t); head_page(t, hist)


if __name__ == "__main__":
    main()
