"""Draw the two Altrhein treasury operations dashboards as PNG files in charts/."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.patches import FancyBboxPatch
import pandas as pd

import metrics as m

OUT = Path(__file__).resolve().parents[1] / "charts"
NAVY, BLUE, LIGHT, PALE = "#17365D", "#2E75B6", "#9DC3E6", "#DEEBF7"
RED, AMBER, GREY, INK = "#C0392B", "#E69F00", "#8C8C8C", "#333333"
CCY = {"CHF": NAVY, "USD": BLUE, "EUR": LIGHT, "GBP": "#7F7F7F"}

plt.rcParams.update({
    "font.family": "Liberation Sans", "font.size": 9, "axes.edgecolor": "#BFBFBF",
    "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "axes.spines.top": False,
    "axes.spines.right": False, "axes.titlesize": 10.5, "axes.titleweight": "bold",
    "axes.titlecolor": NAVY, "axes.titlelocation": "left", "axes.titlepad": 8,
})


def header(fig, title, sub):
    fig.text(0.012, 0.975, title, fontsize=15, fontweight="bold", color=NAVY, va="top")
    fig.text(0.012, 0.938, sub, fontsize=9, color=GREY, va="top")


def tile_row(fig, tiles, y=0.80, h=0.10, flags=()):
    n = len(tiles)
    w = (0.976 - 0.012 * (n - 1)) / n
    for i, (k, v) in enumerate(tiles.items()):
        x = 0.012 + i * (w + 0.012)
        fig.patches.append(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.008",
                                          transform=fig.transFigure, fc="white", ec="#D9D9D9", lw=1))
        fig.text(x + 0.012, y + h - 0.022, k, fontsize=9, color=GREY, va="top")
        fig.text(x + 0.012, y + 0.018, v, fontsize=19, fontweight="bold", color=RED if k in flags else NAVY)


def finish(ax):
    ax.grid(axis="y", color="#EDEDED", lw=0.8)
    ax.set_axisbelow(True)


def daily_control_pack(t):
    fig = plt.figure(figsize=(16, 9), dpi=150, facecolor="white")
    header(fig, "Altrhein Privatbank · Treasury Operations Daily Control Pack",
           "As of 30 November 2026 · sources: core-banking bookings, dealer confirmations, nostro statements (MT950 / camt.053), weekly portfolio reconciliation, CSA margin calls · fictional bank, synthetic data")
    tile_row(fig, m.tiles(t))
    gs = fig.add_gridspec(2, 2, left=0.045, right=0.985, top=0.73, bottom=0.07, hspace=0.42, wspace=0.16,
                          width_ratios=[1.45, 1])

    # Open nostro breaks by age
    ax = fig.add_subplot(gs[0, 0])
    v = m.open_break_value_by_bucket(t["FactNostroBreaks"])
    ax.stackplot(v.index, [v[c] for c in m.AGE_BUCKETS], labels=m.AGE_BUCKETS,
                 colors=[LIGHT, BLUE, NAVY, RED], alpha=0.95)
    ax.set_title("Open nostro breaks by age, CHF m")
    peak = v.sum(axis=1).idxmax()
    ax.annotate("USD 4.2m duplicate receipt\nopen 14–27 Oct, 9 business days", xy=(peak, v.sum(axis=1).max()),
                xytext=(pd.Timestamp("2026-08-05"), 3.2), fontsize=8.5, color=RED,
                arrowprops=dict(arrowstyle="->", color=RED, lw=1))
    ax.legend(loc="upper left", frameon=False, ncol=4, fontsize=8, bbox_to_anchor=(0, 1.0))
    ax.set_ylim(0, 4.6)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    finish(ax)

    # Confirmations within T+1
    ax = fig.add_subplot(gs[0, 1])
    c = m.confirmed_within_t1(t["FactConfirmations"])
    ax.barh(c.index, c.values, color=[RED if x < 80 else BLUE for x in c.values])
    for y, x in enumerate(c.values):
        ax.text(x + 1, y, f"{x:.0f}%", va="center", fontsize=8.5, color=INK)
    ax.axvline(95, color=GREY, ls="--", lw=1)
    ax.text(95, len(c) - 0.4, " target 95%", fontsize=8, color=GREY)
    ax.set_xlim(0, 112)
    ax.set_title("OTC confirmations matched within the internal T+1 target, by dealer")
    ax.grid(axis="x", color="#EDEDED", lw=0.8); ax.set_axisbelow(True)

    # Cash ladder
    ax = fig.add_subplot(gs[1, 0])
    cl = m.cash_ladder(t["FactCashflows"])
    pos = cl.clip(lower=0); neg = cl.clip(upper=0)
    x = range(len(cl)); bp = [0] * len(cl); bn = [0] * len(cl)
    for ccy in ["CHF", "USD", "EUR", "GBP"]:
        if ccy in cl:
            ax.bar(x, pos[ccy], bottom=bp, color=CCY[ccy], label=ccy, width=0.7)
            ax.bar(x, neg[ccy], bottom=bn, color=CCY[ccy], width=0.7)
            bp = [a + b for a, b in zip(bp, pos[ccy])]; bn = [a + b for a, b in zip(bn, neg[ccy])]
    net = cl.sum(axis=1)
    ax.plot(x, net.values, color=AMBER, marker="o", lw=1.8, label="Net")
    ax.axhline(0, color="#BFBFBF", lw=1)
    ax.set_xticks(list(x)); ax.set_xticklabels([d.strftime("%d %b") for d in cl.index], fontsize=8)
    ax.set_title("Settlement ladder, next 10 business days, CHF m", pad=14)
    ax.legend(frameon=False, ncol=5, fontsize=8, loc="upper right", bbox_to_anchor=(1, 1.13))
    finish(ax)

    # Settlement fails
    ax = fig.add_subplot(gs[1, 1])
    fr = m.fail_rate_by_month(t["FactSettlements"])
    c2 = m.fail_rate_by_month(t["FactSettlements"], "Custodian 2")
    xs = range(len(fr))
    ax.bar(xs, fr.values, color=LIGHT, width=0.6, label="All repo and SLB legs")
    ax.plot(xs, c2.reindex(fr.index).values, color=RED, marker="o", lw=1.8, label="Custodian 2")
    ax.set_xticks(list(xs)); ax.set_xticklabels([d.strftime("%b") for d in fr.index])
    ax.annotate("SLB recalls returned late", xy=(3, c2.iloc[3]), xytext=(0.2, c2.iloc[3] - 2), fontsize=8.5,
                color=RED, arrowprops=dict(arrowstyle="->", color=RED, lw=1))
    ax.set_title("Repo and securities-lending settlement fails, %")
    ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(0, 0.82))
    finish(ax)

    fig.savefig(OUT / "1_daily_control_pack.png", facecolor="white")
    plt.close(fig)


def counterparty_pack(t):
    fig = plt.figure(figsize=(16, 9), dpi=150, facecolor="white")
    header(fig, "Altrhein Privatbank · Counterparties, Reconciliation & Collateral",
           "Weekly portfolio reconciliation with dealers, margin calls under CSAs, settlement fail reasons · fictional bank, synthetic data")
    gs = fig.add_gridspec(2, 3, left=0.085, right=0.985, top=0.85, bottom=0.07, hspace=0.5, wspace=0.55,
                          height_ratios=[1.1, 1])

    ax = fig.add_subplot(gs[0, :])
    mat = m.recon_matrix(t["FactPortfolioRecon"])
    im = ax.imshow(mat.values, aspect="auto", cmap="Blues", vmin=0, vmax=max(8, mat.values.max()))
    ax.set_yticks(range(len(mat.index))); ax.set_yticklabels(mat.index)
    ax.set_xticks(range(len(mat.columns))); ax.set_xticklabels([d.strftime("%d %b") for d in mat.columns], fontsize=7.5)
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            val = int(mat.values[i, j])
            if val:
                ax.text(j, i, val, ha="center", va="center", fontsize=7.5, color="white" if val > 5 else INK)
    ci = list(mat.index).index("Dealer C")
    ax.add_patch(plt.Rectangle((10.5, ci - 0.5), 7, 1, fill=False, ec=RED, lw=2))
    ax.set_title("Portfolio reconciliation breaks per dealer and week (all break types)", pad=18)
    ax.text(0, 1.02, "Red box: Dealer C cross-currency swap resets off a wrong calendar in static data, 18 Sep – 30 Oct, corrected 6 Nov", transform=ax.transAxes, fontsize=8.5, color=RED)
    for s in ax.spines.values(): s.set_visible(False)

    ax = fig.add_subplot(gs[1, 0])
    bt = m.recon_by_type(t["FactPortfolioRecon"])
    btc = m.recon_by_type(t["FactPortfolioRecon"], "Dealer C").reindex(bt.index)
    ax.barh(bt.index, bt.values, color=LIGHT, label="All dealers")
    ax.barh(btc.index, btc.values, color=NAVY, label="of which Dealer C")
    ax.set_title("Breaks by type, Jul–Nov")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    ax.grid(axis="x", color="#EDEDED"); ax.set_axisbelow(True)

    ax = fig.add_subplot(gs[1, 1])
    d = m.disputes_by_month(t["FactMarginCalls"])
    others = d.drop(columns="Dealer B").sum(axis=1)
    xs = range(len(d))
    ax.bar(xs, others.values, color=LIGHT, width=0.6, label="Other dealers")
    ax.bar(xs, d["Dealer B"].values, bottom=others.values, color=RED, width=0.6, label="Dealer B")
    ax.set_xticks(list(xs)); ax.set_xticklabels([x.strftime("%b") for x in d.index])
    ax.set_title(f"Disputed margin calls, CHF m (on time: {m.margin_on_time(t['FactMarginCalls']):.1f}%)")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    finish(ax)

    ax = fig.add_subplot(gs[1, 2])
    fr = m.fails_by_reason(t["FactSettlements"])
    ax.barh(fr.index, fr.values, color=[RED if "custodian" in r else BLUE for r in fr.index])
    for y, x in enumerate(fr.values):
        ax.text(x + 0.3, y, str(x), va="center", fontsize=8.5)
    ax.set_title("Settlement fails by reason, Jul–Nov")
    ax.grid(axis="x", color="#EDEDED"); ax.set_axisbelow(True)

    fig.savefig(OUT / "2_counterparties_collateral.png", facecolor="white")
    plt.close(fig)


def portrait_page(t):
    """One A4-portrait page combining the key panels, for PDF use."""
    plt.rcParams.update({"font.size": 8, "axes.titlesize": 9})
    fig = plt.figure(figsize=(8.27, 10.4), dpi=220, facecolor="white")
    tl = m.tiles(t)
    n = len(tl); w = (0.97 - 0.01 * (n - 1)) / n
    for i, (k, v) in enumerate(tl.items()):
        x = 0.015 + i * (w + 0.01)
        fig.patches.append(FancyBboxPatch((x, 0.925), w, 0.06, boxstyle="round,pad=0,rounding_size=0.006",
                                          transform=fig.transFigure, fc="white", ec="#D9D9D9", lw=0.8))
        fig.text(x + 0.01, 0.975, k, fontsize=7, color=GREY, va="top")
        fig.text(x + 0.01, 0.933, v, fontsize=13, fontweight="bold", color=NAVY)
    gs = fig.add_gridspec(4, 2, left=0.17, right=0.98, top=0.88, bottom=0.04, hspace=0.62, wspace=0.42,
                          height_ratios=[1, 1, 1.15, 1])

    ax = fig.add_subplot(gs[0, :])
    v = m.open_break_value_by_bucket(t["FactNostroBreaks"])
    ax.stackplot(v.index, [v[c] for c in m.AGE_BUCKETS], labels=m.AGE_BUCKETS, colors=[LIGHT, BLUE, NAVY, RED])
    ax.set_title("Nostro breaks by age, CHF m · signal: a large break still open on day two")
    ax.annotate("USD 4.2m duplicate receipt, open 9 business days", xy=(v.sum(axis=1).idxmax(), 3.9),
                xytext=(pd.Timestamp("2026-07-20"), 3.3), fontsize=7.5, color=RED,
                arrowprops=dict(arrowstyle="->", color=RED, lw=0.8))
    ax.legend(loc="upper left", frameon=False, ncol=4, fontsize=7)
    ax.set_ylim(0, 4.8); ax.xaxis.set_major_formatter(mdates.DateFormatter("%b")); finish(ax)

    ax = fig.add_subplot(gs[1, 0])
    c = m.confirmed_within_t1(t["FactConfirmations"])
    ax.barh(c.index, c.values, color=[RED if x < 80 else BLUE for x in c.values])
    for y, x in enumerate(c.values):
        ax.text(x + 1, y, f"{x:.0f}%", va="center", fontsize=7)
    ax.axvline(95, color=GREY, ls="--", lw=0.8); ax.set_xlim(0, 115)
    ax.set_title("Confirmations matched within internal T+1 target\nsignal: one dealer far below target")
    ax.grid(axis="x", color="#EDEDED"); ax.set_axisbelow(True)

    ax = fig.add_subplot(gs[1, 1])
    fr = m.fail_rate_by_month(t["FactSettlements"]); c2 = m.fail_rate_by_month(t["FactSettlements"], "Custodian 2")
    xs = range(len(fr))
    ax.bar(xs, fr.values, color=LIGHT, width=0.6, label="All repo / SLB legs")
    ax.plot(xs, c2.reindex(fr.index).values, color=RED, marker="o", lw=1.4, ms=4, label="Custodian 2")
    ax.set_xticks(list(xs)); ax.set_xticklabels([d.strftime("%b") for d in fr.index])
    ax.set_title("Repo and SLB settlement fails, %\nsignal: late recall returns, one custodian")
    ax.legend(frameon=False, fontsize=7, loc="upper left"); finish(ax)

    ax = fig.add_subplot(gs[2, :])
    mat = m.recon_matrix(t["FactPortfolioRecon"])
    ax.imshow(mat.values, aspect="auto", cmap="Blues", vmin=0, vmax=8)
    ax.set_yticks(range(len(mat.index))); ax.set_yticklabels(mat.index, fontsize=7)
    ax.set_xticks(range(0, len(mat.columns), 2)); ax.set_xticklabels([d.strftime("%d %b") for d in mat.columns[::2]], fontsize=6.5)
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            val = int(mat.values[i, j])
            if val:
                ax.text(j, i, val, ha="center", va="center", fontsize=6, color="white" if val > 4 else INK)
    ci = list(mat.index).index("Dealer C")
    ax.add_patch(plt.Rectangle((10.5, ci - 0.5), 7, 1, fill=False, ec=RED, lw=1.5))
    ax.set_title("Portfolio reconciliation breaks per dealer and week\nsignal: the same dealer breaking every week (Dealer C: swap reset calendar wrong in static data)")
    for s in ax.spines.values(): s.set_visible(False)

    ax = fig.add_subplot(gs[3, 0])
    bt = m.recon_by_type(t["FactPortfolioRecon"]); btc = m.recon_by_type(t["FactPortfolioRecon"], "Dealer C").reindex(bt.index)
    ax.barh(bt.index, bt.values, color=LIGHT, label="All dealers"); ax.barh(btc.index, btc.values, color=NAVY, label="Dealer C")
    ax.set_title("Reconciliation breaks by type, Jul–Nov\nsignal: one field dominating")
    ax.tick_params(axis="y", labelsize=7); ax.legend(frameon=False, fontsize=7, loc="lower right")
    ax.grid(axis="x", color="#EDEDED"); ax.set_axisbelow(True)

    ax = fig.add_subplot(gs[3, 1])
    d = m.disputes_by_month(t["FactMarginCalls"]); others = d.drop(columns="Dealer B").sum(axis=1); xs = range(len(d))
    ax.bar(xs, others.values, color=LIGHT, width=0.6, label="Other dealers")
    ax.bar(xs, d["Dealer B"].values, bottom=others.values, color=RED, width=0.6, label="Dealer B")
    ax.set_xticks(list(xs)); ax.set_xticklabels([x.strftime("%b") for x in d.index])
    ax.set_title("Disputed margin calls, CHF m\nsignal: disputes clustering at month-end")
    ax.legend(frameon=False, fontsize=7, loc="upper left"); finish(ax)

    fig.savefig(OUT / "3_portrait_control_pack.png", facecolor="white")
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    t = m.load()
    daily_control_pack(t)
    counterparty_pack(t)
    portrait_page(t)




if __name__ == "__main__":
    main()
