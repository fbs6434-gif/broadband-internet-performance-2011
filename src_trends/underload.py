import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import dates as mdates
from matplotlib import font_manager
import numpy as np
import pandas as pd

from . import config as C

PAPER_PROVIDERS = [
    "Comcast", "AT&T", "TimeWarner", "Verizon", "Cox", "Qwest",
    "Charter", "Cablevision",
]
COLORS = {provider: f"C{i}" for i, provider in enumerate(PAPER_PROVIDERS)}
BIN_EDGES = [0, 10, 20, 30, 40, 50, 60, np.inf]
BIN_LABELS = ["0-10", "10-20", "20-30", "30-40", "40-50", "50-60", "60+"]
BIN_COLORS = plt.get_cmap("viridis")(np.linspace(0.04, 0.94, len(BIN_LABELS)))


def setup_style():
    available = {f.name for f in font_manager.fontManager.ttflist}
    family = "Times New Roman" if "Times New Roman" in available else "Nimbus Roman"
    if family not in available:
        family = "Liberation Serif"
    plt.rcParams.update({
        "font.family": family,
        "font.size": 11,
        "axes.titlesize": 13,
        "axes.labelsize": 12,
        "xtick.labelsize": 10,
        "ytick.labelsize": 10,
        "legend.fontsize": 8,
    })


def load_units():
    path = C.OUT / "unit_month_metrics.parquet"
    cols = [
        "unit_id", "collection_year", "collection_month", "isp",
        "baseline_p10_ms", "underload_down_ratio", "underload_up_ratio",
    ]
    df = pd.read_parquet(path, columns=cols)
    return df.rename(columns={"collection_year": "year",
                              "collection_month": "month"})


def _bin_percentages(values):
    binned = pd.cut(values, bins=BIN_EDGES, labels=BIN_LABELS, right=False)
    counts = binned.value_counts().reindex(BIN_LABELS, fill_value=0)
    return 100.0 * counts / len(values)


def baseline_table(units, min_units=10):
    rows = []
    for year, year_df in units.groupby("year", sort=True):
        d = year_df[year_df["baseline_p10_ms"].notna()]
        groups = [("All units", d)]
        for provider, sub in d.groupby("isp", sort=True):
            if provider != "unknown":
                groups.append((provider, sub))
        for provider, sub in groups:
            if len(sub) < min_units:
                continue
            pct = _bin_percentages(sub["baseline_p10_ms"])
            for label in BIN_LABELS:
                rows.append({
                    "year": int(year),
                    "provider": provider,
                    "n_units": int(len(sub)),
                    "bin": label,
                    "pct": float(pct[label]),
                })
    return pd.DataFrame(rows)


def plot_baseline_distribution(table, out_path):
    years = [2011, 2023]
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2), sharey=True)
    for ax, year in zip(axes, years):
        sub = table[table["year"].eq(year)]
        present = [p for p in PAPER_PROVIDERS
                   if p in set(sub["provider"]) ]
        names = present + ["All units"]
        x = np.arange(len(names))
        bottom = np.zeros(len(names))
        for label, color in zip(BIN_LABELS, BIN_COLORS):
            vals = (sub[sub["bin"].eq(label)]
                    .set_index("provider")["pct"]
                    .reindex(names).fillna(0).to_numpy())
            ax.bar(x, vals, bottom=bottom, color=color, label=label,
                   edgecolor="white", linewidth=0.35)
            bottom += vals
        ax.set_xticks(x)
        ax.set_xticklabels(names, rotation=35, ha="right")
        ax.set_ylim(0, 100)
        ax.set_ylabel("Percentage of units" if year == years[0] else "")
        ax.set_title(str(year))
        ax.grid(axis="y", alpha=0.2)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, title="Baseline idle latency (ms)",
               loc="lower center", ncol=7, frameon=False,
               bbox_to_anchor=(0.5, -0.01))
    fig.suptitle("Fig. 12 analog: baseline latency distribution (idle RTT proxy)")
    fig.text(
        0.01, -0.055,
        "Per-unit p10 of idle ping RTT; FCC MBA does not provide a separate "
        "last-mile baseline ping. Only providers with at least 10 profiled "
        "units are shown; missing providers are not profiled in that year.",
        fontsize=8, color="#444444",
    )
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def unit_year_ratios(units, year):
    d = units[units["year"].eq(year)]
    return (d.groupby(["isp", "unit_id"], as_index=False)
            [["underload_down_ratio", "underload_up_ratio"]]
            .mean())


def reproduction_table(units, year=2011, min_units=10):
    g = unit_year_ratios(units, year)
    rows = []
    for direction, col in (("download", "underload_down_ratio"),
                           ("upload", "underload_up_ratio")):
        for provider in PAPER_PROVIDERS:
            s = g.loc[g["isp"].eq(provider), col].dropna()
            if len(s) < min_units:
                continue
            rows.append({
                "year": year,
                "direction": direction,
                "provider": provider,
                "n_units": int(len(s)),
                "p25": float(s.quantile(0.25)),
                "median": float(s.median()),
                "p75": float(s.quantile(0.75)),
                "mean": float(s.mean()),
            })
    return pd.DataFrame(rows)


def plot_reproduction(g, year, out_path):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    for ax, direction, col, title in [
        (axes[0], "download", "underload_down_ratio", "(a) Download saturated"),
        (axes[1], "upload", "underload_up_ratio", "(b) Upload saturated"),
    ]:
        data = []
        labels = []
        colors = []
        for provider in PAPER_PROVIDERS:
            s = g.loc[g["isp"].eq(provider), col].dropna()
            if len(s) < 10:
                continue
            data.append(s.to_numpy())
            labels.append(provider)
            colors.append(COLORS[provider])
        bp = ax.boxplot(data, labels=labels, showfliers=False,
                        patch_artist=True, widths=0.55)
        for patch, color in zip(bp["boxes"], colors):
            patch.set_facecolor(color)
            patch.set_alpha(0.65)
        for median in bp["medians"]:
            median.set_color("black")
            median.set_linewidth(1.3)
        ax.set_yscale("log")
        ax.set_ylim(0.5, 250)
        ax.set_ylabel("Latency under load / baseline")
        ax.set_title(title)
        ax.tick_params(axis="x", rotation=45)
        ax.grid(alpha=0.25, axis="y")
    fig.suptitle(f"Fig. 13 analog: latency under load, {year} "
                 "(per-unit ratios)")
    fig.text(
        0.01, -0.03,
        "Ratios are per-unit means across available months, from median "
        "curr_dlping/curr_ulping RTT divided by median idle curr_ping RTT; "
        "boxes show IQR and whiskers 1.5x IQR, outliers omitted.",
        fontsize=8, color="#444444",
    )
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def load_monthly():
    isp = pd.read_csv(C.OUT / "monthly_isp.csv")
    national = pd.read_csv(C.OUT / "monthly_national.csv")
    for df in (isp, national):
        df["date"] = pd.to_datetime(dict(year=df["year"].astype(int),
                                         month=df["month"].astype(int), day=1))
    isp_cols = [
        "year", "month", "date", "isp", "n_units", "n_active",
        "underload_down_ratio_med", "underload_up_ratio_med",
    ]
    nat_cols = [
        "year", "month", "date", "n_units", "n_active",
        "underload_down_ratio_med", "underload_down_ratio_p25",
        "underload_down_ratio_p75", "underload_up_ratio_med",
        "underload_up_ratio_p25", "underload_up_ratio_p75",
    ]
    return isp[isp_cols], national[nat_cols]


def plot_provider_series(isp, national, direction, out_path):
    col = f"underload_{direction}_ratio_med"
    fig, ax = plt.subplots(figsize=(14, 7.5))
    for provider in PAPER_PROVIDERS:
        sub = isp[(isp["isp"].eq(provider)) & isp[col].notna()].sort_values("date")
        if sub.empty:
            continue
        ax.plot(sub["date"], sub[col], marker="o", markersize=2.6,
                linewidth=1.4, color=COLORS[provider], label=provider)
    overall = national[national[col].notna()].sort_values("date")
    ax.plot(overall["date"], overall[col], color="black", linewidth=2.4,
            linestyle="--", label="Overall (all units)", zorder=5)
    ax.set_yscale("log")
    ax.set_xlim(pd.Timestamp("2011-01-01"), pd.Timestamp("2023-12-31"))
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.set_xlabel("Year")
    ax.set_ylabel(f"Median {direction} under-load / idle RTT (log scale)")
    ax.set_title(f"Latency under load, {direction} saturation, 2011-2023")
    ax.grid(True, alpha=0.25)
    ax.legend(fontsize=8, ncol=2, loc="center left",
              bbox_to_anchor=(1.01, 0.5), framealpha=0.9)
    fig.text(
        0.01, 0.01,
        "Monthly values from curr_dlping and curr_ulping relative to idle "
        "curr_ping; provider medians use months with >=10 units; gaps are "
        "months without data. Dashed black line is the overall median.",
        fontsize=8, color="#444444",
    )
    fig.tight_layout(rect=(0, 0.035, 1, 1))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_overall(national, out_path):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4))
    for ax, direction, label in [
        (axes[0], "down", "Download saturated"),
        (axes[1], "up", "Upload saturated"),
    ]:
        med = f"underload_{direction}_ratio_med"
        lo = f"underload_{direction}_ratio_p25"
        hi = f"underload_{direction}_ratio_p75"
        d = national[national[med].notna()].sort_values("date")
        ax.plot(d["date"], d[med], color="C0", linewidth=2.0)
        ax.fill_between(d["date"], d[lo], d[hi], color="C0", alpha=0.2,
                        linewidth=0)
        ax.set_yscale("log")
        ax.set_xlim(pd.Timestamp("2011-01-01"), pd.Timestamp("2023-12-31"))
        ax.xaxis.set_major_locator(mdates.YearLocator(2))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        ax.set_xlabel("Year")
        ax.set_ylabel("Under-load / idle RTT (log scale)")
        ax.set_title(label)
        ax.grid(True, alpha=0.25)
    fig.suptitle("Overall latency under load, all profiled units, 2011-2023")
    fig.text(
        0.01, 0.01,
        "Monthly median across units; shaded band is the 25th-75th "
        "percentile across units. Ratios use curr_dlping/curr_ulping and "
        "idle curr_ping.",
        fontsize=8, color="#444444",
    )
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def annual_table(units):
    d = units[units["isp"].ne("unknown")]
    rows = []
    for direction, col in (("download", "underload_down_ratio"),
                           ("upload", "underload_up_ratio")):
        unit_year = (d.groupby(["isp", "unit_id", "year"], as_index=False)
                     .agg(ratio=(col, "mean")))
        for (year, provider), g in unit_year.groupby(["year", "isp"], sort=True):
            s = g["ratio"].dropna()
            if len(s) < 10:
                continue
            rows.append({
                "year": int(year),
                "provider": provider,
                "direction": direction,
                "n_units": int(len(s)),
                "median": float(s.median()),
                "p25": float(s.quantile(0.25)),
                "p75": float(s.quantile(0.75)),
            })
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(C.OUT))
    ap.add_argument("--reports", default=str(C.REPORTS))
    args = ap.parse_args()
    out = Path(args.out)
    reports = Path(args.reports)
    setup_style()

    units = load_units()
    baseline = baseline_table(units)
    baseline.to_csv(out / "baseline_latency_distribution.csv", index=False)

    rep = reproduction_table(units, year=2011)
    rep.to_csv(out / "underload_2011_provider_summary.csv", index=False)
    g2011 = unit_year_ratios(units, 2011)

    isp, national = load_monthly()
    isp.to_csv(out / "underload_provider_month.csv", index=False)
    national.to_csv(out / "underload_overall_month.csv", index=False)
    annual_table(units).to_csv(out / "underload_provider_year.csv", index=False)

    names = [
        "fig12_baseline_latency_distribution.png",
        "fig13_underload_reproduction_2011.png",
        "fig13_underload_download_2011_2023.png",
        "fig13_underload_upload_2011_2023.png",
        "fig14_underload_overall_2011_2023.png",
    ]
    plot_baseline_distribution(baseline, out / "figures" / names[0])
    plot_reproduction(g2011, 2011, out / "figures" / names[1])
    plot_provider_series(isp, national, "down", out / "figures" / names[2])
    plot_provider_series(isp, national, "up", out / "figures" / names[3])
    plot_overall(national, out / "figures" / names[4])

    for name in names:
        src = out / "figures" / name
        reports.mkdir(parents=True, exist_ok=True)
        (reports / "figures").mkdir(parents=True, exist_ok=True)
        (reports / "figures" / name).write_bytes(src.read_bytes())

    print(f"wrote underload outputs to {out} and {reports / 'figures'}", flush=True)


if __name__ == "__main__":
    main()
