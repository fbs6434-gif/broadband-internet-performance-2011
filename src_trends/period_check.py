from __future__ import annotations

import argparse
import json
import tarfile
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import config as C
from .io import (
    download_tarball,
    inventory,
    load_profile,
    member_chunks,
    member_kind,
)
from .metrics import (
    add_jitter,
    add_ping,
    add_throughput,
    add_throughput_direction,
    finalize,
    new_acc,
)

ROOT = C.ROOT
OUT = ROOT / "output" / "2011" / "period_checks"
REP = ROOT / "reports" / "2011" / "period_checks"
VALIDATED_DIR = Path("/home/jovyan/work/project/data/raw/2011/validated-march")

ISP8 = [
    "Comcast",
    "AT&T",
    "TimeWarner",
    "Verizon",
    "Cox",
    "Qwest",
    "Charter",
    "Cablevision",
]

PERIOD_COLORS = {
    "2011 full (Feb-Jun)": "#1f77b4",
    "2011 Mar raw": "#ff7f0e",
    "2011 Mar validated": "#2ca02c",
    "2012-12-14..2013-01-14": "#d62728",
}

PERIOD_LABELS = [
    "2011 full (Feb-Jun)",
    "2011 Mar raw",
    "2011 Mar validated",
    "2012-12-14..2013-01-14",
]


def _dt_filter(chunk, start, end):
    if start is None and end is None:
        return chunk
    ts = pd.to_datetime(chunk["dtime"], errors="coerce", utc=True).dt.tz_localize(None)
    mask = ts.notna()
    if start is not None:
        mask &= ts >= start
    if end is not None:
        mask &= ts < end
    return chunk.loc[mask]


def _feed(acc, handle, kind, year, profile, start, end, stats):
    for chunk in member_chunks(handle, kind):
        stats["rows"] += len(chunk)
        chunk = _dt_filter(chunk, start, end)
        if chunk.empty:
            continue
        if kind in ("httpgetmt", "httppostmt"):
            tests = add_throughput(acc, chunk, year, profile)
            if tests is not None and not tests.empty:
                direction = "down" if kind == "httpgetmt" else "up"
                add_throughput_direction(acc, tests, direction)
        elif kind in ("ping", "dlping", "ulping"):
            add_ping(acc, chunk, kind)
        elif kind == "udpjitter":
            add_jitter(acc, chunk)


def _process_tar(acc, entry, profile, start, end, keep_raw=False):
    tar_path = download_tarball(entry)
    stats = {"key": entry["key"], "rows": 0, "members": []}
    started = time.time()
    try:
        with tarfile.open(tar_path, mode="r|gz") as tar:
            for member in tar:
                if not member.isfile():
                    continue
                base = Path(member.name).name
                kind = member_kind(base)
                if kind is None:
                    continue
                handle = tar.extractfile(member)
                if handle is None:
                    continue
                stats["members"].append(base)
                _feed(acc, handle, kind, entry["year"], profile, start, end, stats)
    finally:
        if not keep_raw and tar_path.exists():
            tar_path.unlink()
    stats["elapsed_s"] = round(time.time() - started, 1)
    return stats


def process_validated_mar(force=False):
    cache = OUT / "unit_2011_mar_validated.parquet"
    if cache.exists() and not force:
        return pd.read_parquet(cache)
    profile = load_profile(2011, 3)
    acc = new_acc()
    stats = {"dir": str(VALIDATED_DIR), "rows": 0, "members": []}
    started = time.time()
    for fname in sorted(VALIDATED_DIR.glob("curr_*.csv")):
        kind = member_kind(fname.name)
        if kind is None:
            continue
        stats["members"].append(fname.name)
        with open(fname, "rb") as handle:
            _feed(acc, handle, kind, 2011, profile, None, None, stats)
    df = finalize(acc, 2011, 3, profile)
    stats["elapsed_s"] = round(time.time() - started, 1)
    stats["n_units"] = int(len(df))
    cache.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(cache, index=False)
    (OUT / "validated_mar_stats.json").write_text(json.dumps(stats, indent=2))
    return df


def process_window(force=False, keep_raw=False):
    cache = OUT / "unit_2012_12_14_2013_01_14.parquet"
    if cache.exists() and not force:
        return pd.read_parquet(cache)
    inv = {(r["year"], r["month"]): r for r in inventory()}
    e12 = inv[(2012, 12)]
    e13 = inv[(2013, 1)]
    p12 = load_profile(2012, 9)
    p13 = load_profile(2013, 1)
    profile = pd.concat([p12, p13], ignore_index=True).drop_duplicates(
        "unit_id", keep="last"
    )
    start = pd.Timestamp("2012-12-14 00:00:00")
    end = pd.Timestamp("2013-01-15 00:00:00")
    acc = new_acc()
    stats = {}
    stats["2012-12"] = _process_tar(acc, e12, p12, start, end, keep_raw=keep_raw)
    stats["2013-01"] = _process_tar(acc, e13, p13, start, end, keep_raw=keep_raw)
    df = finalize(acc, 2012, 12, profile)
    stats["window"] = {"start": str(start), "end": str(end), "n_units": int(len(df))}
    cache.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(cache, index=False)
    (OUT / "window_stats.json").write_text(json.dumps(stats, indent=2))
    return df


def monthly_2011():
    return {
        m: pd.read_parquet(C.UNITS / f"2011-{m:02d}.parquet")
        for m in range(2, 7)
    }


def _wavg(values, weights):
    values = pd.to_numeric(values, errors="coerce")
    weights = pd.to_numeric(weights, errors="coerce").fillna(0)
    den = weights.sum()
    if den <= 0:
        return np.nan
    num = (values * weights).sum(min_count=1)
    return num / den if pd.notna(num) else np.nan


def _mode(series):
    s = series.dropna()
    if s.empty:
        return "unknown"
    return s.mode().iloc[0]


def combine_2011_full(months):
    rows = []
    for uid, sub in pd.concat(months.values(), ignore_index=True).groupby(
        "unit_id", sort=False
    ):
        rec = {"unit_id": uid}
        rec["isp"] = _mode(sub["isp"])
        rec["technology"] = _mode(sub["technology"])
        rec["mlab_n_down"] = int(sub["mlab_n_down"].fillna(0).sum())
        rec["mlab_n_up"] = int(sub["mlab_n_up"].fillna(0).sum())
        rec["mlab_n_idle"] = int(sub["mlab_n_idle"].fillna(0).sum())
        for direction in ("down", "up"):
            ncol = f"mlab_n_{direction}"
            rec[f"mlab_avg_{direction}"] = _wavg(
                sub[f"mlab_avg_{direction}"], sub[ncol]
            )
            rec[f"mlab_p95_{direction}"] = _wavg(
                sub[f"mlab_p95_{direction}"], sub[ncol]
            )
            rec[f"mlab_pb_{direction}"] = sub[f"mlab_pb_{direction}"].median()
            rec[f"mlab_underload_{direction}_ratio"] = sub[
                f"mlab_underload_{direction}_ratio"
            ].median()
            rec[f"diurnal_{direction}_pct"] = sub[
                f"diurnal_{direction}_pct"
            ].median()
        rec["mlab_baseline_p10_ms"] = sub["mlab_baseline_p10_ms"].median()
        rec["loss_idle"] = _wavg(sub["loss_idle"], sub["n_idle"])
        rec["n_down"] = int(sub["n_down"].fillna(0).sum())
        rows.append(rec)
    return pd.DataFrame(rows)


def _with_ratios(df):
    d = df.copy()
    d["avg_p95_down"] = d["mlab_avg_down"] / d["mlab_p95_down"].replace(0, np.nan)
    d["avg_p95_up"] = d["mlab_avg_up"] / d["mlab_p95_up"].replace(0, np.nan)
    return d


def summarize(df, period):
    d = _with_ratios(df)
    d = d[d["isp"].isin(ISP8)].copy()
    out = []
    for isp in ISP8:
        s = d[d["isp"] == isp]
        if s.empty:
            continue
        active = s[s["mlab_n_down"] > 100]
        active_u = s[s["mlab_n_up"] > 100]
        total = s["unit_id"].nunique()
        out.append(
            {
                "period": period,
                "isp": isp,
                "total_units": int(total),
                "active_dl": int(len(active)),
                "active_ul": int(len(active_u)),
                "active_share": float(len(active) / total) if total else np.nan,
                "median_p95_down": float(active["mlab_p95_down"].median()),
                "median_avg_p95_down": float(active["avg_p95_down"].median()),
                "median_p95_up": float(active_u["mlab_p95_up"].median()),
                "median_avg_p95_up": float(active_u["avg_p95_up"].median()),
                "median_pb_down": float(active["mlab_pb_down"].median()),
                "median_pb_up": float(active_u["mlab_pb_up"].median()),
                "median_diurnal_down_pct": float(
                    100 * active["diurnal_down_pct"].median()
                ),
                "median_diurnal_up_pct": float(
                    100 * active_u["diurnal_up_pct"].median()
                ),
                "median_baseline_p10_ms": float(
                    active["mlab_baseline_p10_ms"].median()
                ),
                "median_underload_down_ratio": float(
                    active["mlab_underload_down_ratio"].median()
                ),
                "median_underload_up_ratio": float(
                    active_u["mlab_underload_up_ratio"].median()
                ),
                "mean_loss_idle_pct": float(100 * active["loss_idle"].mean()),
            }
        )
    isp_df = pd.DataFrame(out)
    overall = {
        "period": period,
        "isp": "ALL8",
        "total_units": int(d["unit_id"].nunique()),
        "active_dl": int((d["mlab_n_down"] > 100).sum()),
        "active_ul": int((d["mlab_n_up"] > 100).sum()),
        "active_share": float((d["mlab_n_down"] > 100).mean()),
        "median_p95_down": float(
            d.loc[d["mlab_n_down"] > 100, "mlab_p95_down"].median()
        ),
        "median_avg_p95_down": float(
            d.loc[d["mlab_n_down"] > 100, "avg_p95_down"].median()
        ),
        "median_p95_up": float(
            d.loc[d["mlab_n_up"] > 100, "mlab_p95_up"].median()
        ),
        "median_avg_p95_up": float(
            d.loc[d["mlab_n_up"] > 100, "avg_p95_up"].median()
        ),
        "median_pb_down": float(
            d.loc[d["mlab_n_down"] > 100, "mlab_pb_down"].median()
        ),
        "median_pb_up": float(
            d.loc[d["mlab_n_up"] > 100, "mlab_pb_up"].median()
        ),
        "median_diurnal_down_pct": float(
            100 * d.loc[d["mlab_n_down"] > 100, "diurnal_down_pct"].median()
        ),
        "median_diurnal_up_pct": float(
            100 * d.loc[d["mlab_n_up"] > 100, "diurnal_up_pct"].median()
        ),
        "median_baseline_p10_ms": float(
            d.loc[d["mlab_n_down"] > 100, "mlab_baseline_p10_ms"].median()
        ),
        "median_underload_down_ratio": float(
            d.loc[d["mlab_n_down"] > 100, "mlab_underload_down_ratio"].median()
        ),
        "median_underload_up_ratio": float(
            d.loc[d["mlab_n_up"] > 100, "mlab_underload_up_ratio"].median()
        ),
        "mean_loss_idle_pct": float(
            100 * d.loc[d["mlab_n_down"] > 100, "loss_idle"].mean()
        ),
    }
    return pd.concat([isp_df, pd.DataFrame([overall])], ignore_index=True)


def ecdf(values):
    x = np.sort(pd.Series(values).dropna().to_numpy(dtype=float))
    if x.size == 0:
        return x, x
    y = np.arange(1, x.size + 1) / x.size
    return x, y


def fig_consistency_cdf(period_units, path):
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))
    for period in PERIOD_LABELS:
        df = period_units.get(period)
        if df is None:
            continue
        d = _with_ratios(df)
        d = d[(d["isp"].isin(ISP8)) & (d["mlab_n_down"] > 100)]
        for ax, col, title in (
            (axes[0], "avg_p95_down", "Download Avg/P95"),
            (axes[1], "avg_p95_up", "Upload Avg/P95"),
        ):
            x, y = ecdf(d[col])
            ax.step(x, y, where="post", lw=1.7, label=period,
                    color=PERIOD_COLORS[period])
            ax.set_xlim(0, 1.3)
            ax.set_xlabel(col)
            ax.set_ylabel("Fraction of active users")
            ax.set_title(title)
            ax.grid(alpha=0.25)
    axes[0].legend(fontsize=7, frameon=False)
    fig.suptitle("Consistency (Avg/P95) by period")
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def fig_isp_bars(summary, col, title, path, ylabel):
    d = summary[summary["isp"] != "ALL8"]
    periods = [p for p in PERIOD_LABELS if p in set(d["period"])]
    x = np.arange(len(ISP8))
    width = 0.8 / max(len(periods), 1)
    fig, ax = plt.subplots(figsize=(11, 4.5))
    for i, period in enumerate(periods):
        s = d[d["period"] == period].set_index("isp").reindex(ISP8)
        ax.bar(x + (i - (len(periods) - 1) / 2) * width, s[col], width,
               label=period, color=PERIOD_COLORS[period])
    ax.set_xticks(x)
    ax.set_xticklabels(ISP8, rotation=30, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(axis="y", alpha=0.25)
    ax.legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def fig_p95_cdf(period_units, path):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for period in PERIOD_LABELS:
        df = period_units.get(period)
        if df is None:
            continue
        d = df[(df["isp"].isin(ISP8)) & (df["mlab_n_down"] > 100)]
        x, y = ecdf(d["mlab_p95_down"])
        ax.step(x, y, where="post", lw=1.6, label=period,
                color=PERIOD_COLORS[period])
    ax.set_xscale("log")
    ax.set_xlabel("Per-user 95th-percentile download throughput (Mbit/s)")
    ax.set_ylabel("Fraction of active users")
    ax.set_title("Download throughput distribution")
    ax.grid(alpha=0.25)
    ax.legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def fig_monthly_2011(monthly_summary, path):
    d = monthly_summary[monthly_summary["isp"] == "ALL8"].copy()
    d["month"] = d["period"].str.extract(r"2011-(\d+)").astype(int)
    d = d.sort_values("month")
    panels = [
        ("median_p95_down", "Median P95 download (Mbit/s)"),
        ("median_avg_p95_down", "Median consistency (Avg/P95)"),
        ("median_pb_down", "Median PowerBoost (last/first)"),
        ("median_diurnal_down_pct", "Median diurnal drop (%)"),
        ("median_baseline_p10_ms", "Median baseline p10 (ms)"),
        ("median_underload_up_ratio", "Median uplink under-load ratio"),
    ]
    fig, axes = plt.subplots(2, 3, figsize=(13, 7))
    for ax, (col, title) in zip(axes.ravel(), panels):
        ax.plot(d["month"], d[col], marker="o", color="#1f77b4")
        ax.set_title(title)
        ax.set_xlabel("2011 month")
        ax.grid(alpha=0.25)
    fig.suptitle("2011 monthly trajectory (available months)")
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)



def validated_compare(raw, val, csv_path, fig_path):
    cols = [
        "unit_id",
        "isp",
        "mlab_n_down",
        "mlab_avg_down",
        "mlab_p95_down",
        "mlab_baseline_p10_ms",
        "mlab_pb_down",
        "mlab_underload_down_ratio",
        "loss_idle",
    ]
    r = raw.loc[raw["isp"].isin(ISP8), cols].copy()
    v = val.loc[val["isp"].isin(ISP8), cols].copy()
    for frame in (r, v):
        frame["consistency"] = frame["mlab_avg_down"] / frame["mlab_p95_down"].replace(0, np.nan)
    m = r.merge(v, on="unit_id", suffixes=("_raw", "_val"))
    rows = []
    groups = [(isp, r[r["isp"] == isp], v[v["isp"] == isp], m[m["isp_raw"] == isp]) for isp in ISP8]
    groups.append(("ALL8", r, v, m))
    for isp, rr, vv, mm in groups:
        ar = rr[rr["mlab_n_down"] > 100]
        av = vv[vv["mlab_n_down"] > 100]
        paired = mm[(mm["mlab_n_down_raw"] > 100) & (mm["mlab_n_down_val"] > 100)]
        rel_p95 = 100 * (paired["mlab_p95_down_val"] / paired["mlab_p95_down_raw"] - 1)
        base_diff = paired["mlab_baseline_p10_ms_val"] - paired["mlab_baseline_p10_ms_raw"]
        rows.append(
            {
                "isp": isp,
                "raw_units": int(rr["unit_id"].nunique()),
                "val_units": int(vv["unit_id"].nunique()),
                "paired_units": int(mm["unit_id"].nunique()),
                "raw_active_dl": int(len(ar)),
                "val_active_dl": int(len(av)),
                "raw_median_p95_down": float(ar["mlab_p95_down"].median()),
                "val_median_p95_down": float(av["mlab_p95_down"].median()),
                "raw_median_avg_p95_down": float(ar["consistency"].median()),
                "val_median_avg_p95_down": float(av["consistency"].median()),
                "raw_median_baseline_p10_ms": float(ar["mlab_baseline_p10_ms"].median()),
                "val_median_baseline_p10_ms": float(av["mlab_baseline_p10_ms"].median()),
                "raw_median_underload_down_ratio": float(ar["mlab_underload_down_ratio"].median()),
                "val_median_underload_down_ratio": float(av["mlab_underload_down_ratio"].median()),
                "raw_mean_loss_idle_pct": float(100 * ar["loss_idle"].mean()),
                "val_mean_loss_idle_pct": float(100 * av["loss_idle"].mean()),
                "paired_p95_pct_diff_median": float(rel_p95.median()),
                "paired_baseline_diff_median_ms": float(base_diff.median()),
                "paired_p95_corr": float(
                    paired["mlab_p95_down_raw"].corr(paired["mlab_p95_down_val"])
                ),
            }
        )
    out = pd.DataFrame(rows)
    out.to_csv(csv_path, index=False)
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
    for tag, frame in (("raw", r), ("validated", v)):
        active = frame[frame["mlab_n_down"] > 100]
        x, y = ecdf(active["consistency"])
        axes[0].step(x, y, where="post", lw=1.6, label=tag)
        x, y = ecdf(active["mlab_p95_down"])
        axes[1].step(x, y, where="post", lw=1.6, label=tag)
    axes[0].set_xlabel("Avg/P95 download throughput")
    axes[0].set_ylabel("Fraction of active users")
    axes[0].set_title("Raw vs validated: consistency")
    axes[0].grid(alpha=0.25)
    axes[0].legend(fontsize=8, frameon=False)
    axes[1].set_xscale("log")
    axes[1].set_xlabel("P95 download throughput (Mbit/s)")
    axes[1].set_title("Raw vs validated: throughput")
    axes[1].grid(alpha=0.25)
    rel = 100 * (m["mlab_p95_down_val"] / m["mlab_p95_down_raw"] - 1)
    rel = rel[np.isfinite(rel)].clip(-5, 5)
    axes[2].hist(rel, bins=80, color="#2ca02c", alpha=0.75)
    axes[2].axvline(0, color="black", lw=1)
    axes[2].set_xlabel("Per-user P95 change, validated vs raw (%)")
    axes[2].set_ylabel("Units")
    axes[2].set_title("Paired per-user change (clipped +/-5%)")
    axes[2].grid(alpha=0.25)
    fig.suptitle("March 2011: raw vs validated release")
    fig.tight_layout()
    fig.savefig(fig_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--keep-raw", action="store_true")
    ap.add_argument("--skip-window", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    REP.mkdir(parents=True, exist_ok=True)

    months = monthly_2011()
    full_2011 = combine_2011_full(months)
    raw_mar = months[3]
    val_mar = process_validated_mar(force=args.force)
    period_units = {
        "2011 full (Feb-Jun)": full_2011,
        "2011 Mar raw": raw_mar,
        "2011 Mar validated": val_mar,
    }
    if not args.skip_window:
        period_units["2012-12-14..2013-01-14"] = process_window(
            force=args.force, keep_raw=args.keep_raw
        )

    summary_frames = []
    for period, df in period_units.items():
        summary_frames.append(summarize(df, period))
    summary = pd.concat(summary_frames, ignore_index=True)
    summary.to_csv(OUT / "period_summary.csv", index=False)
    summary[summary["isp"] == "ALL8"].to_csv(
        OUT / "period_summary_overall.csv", index=False
    )

    monthly_summary = []
    for m, df in months.items():
        monthly_summary.append(summarize(df, f"2011-{m:02d}"))
    monthly_summary = pd.concat(monthly_summary, ignore_index=True)
    monthly_summary.to_csv(OUT / "monthly_2011_summary.csv", index=False)

    fig_consistency_cdf(period_units, REP / "fig_consistency_cdf.png")
    fig_p95_cdf(period_units, REP / "fig_p95_cdf.png")
    fig_isp_bars(
        summary,
        "median_avg_p95_down",
        "Median download consistency (Avg/P95) by ISP",
        REP / "fig_consistency_by_isp.png",
        "Avg/P95",
    )
    fig_isp_bars(
        summary,
        "median_p95_down",
        "Median download P95 throughput by ISP",
        REP / "fig_p95_by_isp.png",
        "Mbit/s",
    )
    fig_isp_bars(
        summary,
        "median_underload_up_ratio",
        "Median uplink latency-under-load ratio by ISP",
        REP / "fig_underload_up_by_isp.png",
        "loaded / baseline",
    )
    fig_monthly_2011(monthly_summary, REP / "fig_2011_monthly.png")
    validated_compare(
        raw_mar,
        val_mar,
        OUT / "validated_vs_raw_march.csv",
        REP / "fig_validated_vs_raw.png",
    )

    if "2012-12-14..2013-01-14" in period_units:
        summary[summary["period"] == "2012-12-14..2013-01-14"].to_csv(
            OUT / "window_summary.csv", index=False
        )
    summary[summary["period"] == "2011 Mar validated"].to_csv(
        OUT / "validated_mar_summary.csv", index=False
    )
    print(summary[summary["isp"] == "ALL8"].round(3).to_string(index=False))
    print("\nmonthly 2011:")
    print(
        monthly_summary[monthly_summary["isp"] == "ALL8"]
        .round(3)
        .to_string(index=False)
    )
    print("\nvalidated vs raw marched paired units:")
    raw = raw_mar.merge(
        val_mar[["unit_id", "mlab_n_down", "mlab_p95_down", "mlab_avg_down",
                 "mlab_baseline_p10_ms"]],
        on="unit_id",
        suffixes=("_raw", "_val"),
    )
    print(
        raw[
            ["mlab_n_down_raw", "mlab_n_down_val", "mlab_p95_down_raw",
             "mlab_p95_down_val", "mlab_baseline_p10_ms_raw",
             "mlab_baseline_p10_ms_val"]
        ].describe().round(3).to_string()
    )


if __name__ == "__main__":
    main()
