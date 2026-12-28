import argparse
import io
import ipaddress
import json
import os
import re
import sys
import tarfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from .io import PrependReader, download_tarball, inventory, s3

LATENCY_DIR = C.DATA / "latency"
UDP_DIR = LATENCY_DIR / "udp"
TRACE_DIR = LATENCY_DIR / "trace"
META_DIR = LATENCY_DIR / "meta"
PLOT_DIR = C.REPORTS / "figures"

UDP_SCHEMAS = {
    9: [
        "unit_id", "dtime", "target", "rtt_avg", "rtt_min", "rtt_max",
        "rtt_std", "successes", "failures",
    ],
    10: [
        "unit_id", "dtime", "target", "rtt_avg", "rtt_min", "rtt_max",
        "rtt_std", "successes", "failures", "location_id",
    ],
}

TRACE_SCHEMAS = {
    13: [
        "unit_id", "dtime", "target", "address", "protocol", "hop",
        "hop_address", "hop_name", "sent", "received", "rtt_avg",
        "successes", "failures",
    ],
    14: [
        "unit_id", "dtime", "target", "address", "protocol", "hop",
        "hop_address", "hop_name", "sent", "received", "rtt_avg",
        "successes", "failures", "location_id",
    ],
}

UDP_COLS = ["unit_id", "rtt_avg", "successes"]
TRACE_COLS = [
    "unit_id", "dtime", "target", "protocol", "hop", "hop_address",
    "rtt_avg", "successes",
]

MEMBER_RE = re.compile(r"^curr_(udplatency|traceroute)(?:_\d{4}_\d{2})?\.csv$")
BATCH_BYTES = int(os.environ.get("LATENCY_BATCH_BYTES", str(32 * 1024 * 1024)))
PAPER_LATENCY = {
    "Comcast": 10.36,
    "AT&T": 25.23,
    "TimeWarner": 11.87,
    "Verizon": 12.41,
    "Cox": 13.88,
    "Qwest": 39.42,
    "Charter": 11.87,
    "Cablevision": 10.21,
}
PRIVATE_NETS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]


def _schema_for(kind, ncols):
    if kind == "udp":
        return UDP_SCHEMAS.get(ncols)
    return TRACE_SCHEMAS.get(ncols)


def _prepare_reader(handle, kind):
    first = handle.readline()
    while first and not first.strip():
        first = handle.readline()
    if not first:
        return None, None, None, None
    text = first.decode("utf-8", "replace").strip().lstrip("\ufeff")
    is_header = text.startswith("#") or text.lower().startswith("unit_id")
    if is_header:
        header_text = text.lstrip("#").strip()
        names = [c.strip().strip('"').lower() for c in header_text.split(",")]
        first_data = None
    else:
        ncols = len(text.split(","))
        names = _schema_for(kind, ncols)
        if names is None:
            raise ValueError(f"unknown headerless {kind} schema: {ncols} columns")
        first_data = first
    if kind == "udp":
        needed = [c for c in UDP_COLS if c in names]
    else:
        needed = [c for c in TRACE_COLS if c in names]
    if len(needed) < 3:
        raise ValueError(f"unexpected {kind} schema: {names}")
    return names, needed, is_header, first_data


def _fix_trace_line(line, nfields, has_location):
    if b'"' in line:
        return line
    if line.count(b",") < nfields:
        return line
    parts = line.rstrip(b"\r\n").split(b",")
    if len(parts) <= nfields:
        return line
    trail = 6 if has_location else 5
    if len(parts) < 6 + trail + 2:
        return line
    fixed = parts[:6] + [b";".join(t for t in parts[6:-trail] if t), b""] + parts[-trail:]
    return b",".join(fixed) + b"\n"


def _iter_csv_chunks(handle, kind):
    first = handle.readline()
    while first and not first.strip():
        first = handle.readline()
    if not first:
        return
    text = first.decode("utf-8", "replace").strip().lstrip("\ufeff")
    is_header = text.startswith("#") or text.lower().startswith("unit_id")
    if is_header:
        header_text = text.lstrip("#").strip()
        names = [c.strip().strip('"').lower() for c in header_text.split(",")]
        reader = io.BufferedReader(PrependReader(b"", handle))
    else:
        ncols = len(text.split(","))
        names = _schema_for(kind, ncols)
        if names is None:
            raise ValueError(f"unknown headerless {kind} schema: {ncols} columns")
        reader = io.BufferedReader(PrependReader(first, handle))
    if kind == "udp":
        needed = [c for c in UDP_COLS if c in names]
        chunksize = C.CHUNK_ROWS
    else:
        needed = [c for c in TRACE_COLS if c in names]
        chunksize = min(C.CHUNK_ROWS, 300000)
    if len(needed) < 3:
        raise ValueError(f"unexpected {kind} schema: {names}")
    dtype = {}
    if kind == "trace":
        dtype.update({"dtime": "object", "target": "object",
                      "protocol": "object", "hop_address": "object"})
    for chunk in pd.read_csv(
        reader,
        names=names,
        header=None,
        usecols=needed,
        dtype=dtype,
        chunksize=chunksize,
        on_bad_lines="skip",
        low_memory=False,
    ):
        yield chunk


def _is_public_addr(value):
    if not isinstance(value, str) or not value:
        return False
    for token in re.split(r"[;,]", value):
        token = token.strip()
        if not token:
            continue
        try:
            ip = ipaddress.ip_address(token)
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            continue
        if any(ip in net for net in PRIVATE_NETS if ip.version == net.version):
            continue
        return True
    return False


def process_udp(handle):
    acc = {}
    for df in _iter_csv_chunks(handle, "udp"):
        if df.empty:
            continue
        rtt = pd.to_numeric(df.get("rtt_avg"), errors="coerce")
        succ = pd.to_numeric(df.get("successes"), errors="coerce")
        unit = pd.to_numeric(df.get("unit_id"), errors="coerce")
        mask = (rtt > 0) & (succ > 0) & unit.notna()
        if not mask.any():
            continue
        unit = unit[mask].astype("int64")
        rtt = rtt[mask] / 1000.0
        succ = succ[mask]
        g = pd.DataFrame({"u": unit.to_numpy(), "wr": (rtt * succ).to_numpy(),
                          "s": succ.to_numpy()}).groupby("u", sort=False).sum()
        for u, wr, ss in zip(g.index.to_numpy(), g["wr"].to_numpy(), g["s"].to_numpy()):
            prev = acc.get(u)
            if prev is None:
                acc[u] = [float(wr), float(ss)]
            else:
                prev[0] += float(wr)
                prev[1] += float(ss)
    rows = [{"unit_id": u, "avg_ms": wr / ss, "n_tests": ss}
            for u, (wr, ss) in acc.items() if ss > 0]
    return pd.DataFrame(rows, columns=["unit_id", "avg_ms", "n_tests"])


def process_trace(handle, addr_cache):
    acc = {}
    carry = None
    key_cols = ["unit_id", "dtime", "target", "protocol"]

    def consume(df):
        if df is None or df.empty:
            return
        key = (df["unit_id"].astype("int64").astype(str) + "|" +
               df["dtime"].astype(str) + "|" + df["target"].astype(str) + "|" +
               df["protocol"].astype(str))
        df = df.assign(_k=key)
        sort_cols = ["_k", "hop"]
        df = df.sort_values(sort_cols, kind="mergesort")
        first = df.drop_duplicates("_k", keep="first")
        g = pd.DataFrame({
            "u": first["unit_id"].astype("int64").to_numpy(),
            "ms": (pd.to_numeric(first["rtt_avg"], errors="coerce") / 1000.0).to_numpy(),
        }).dropna()
        g = g.groupby("u", sort=False)["ms"].agg(["sum", "count"])
        for u, s, n in zip(g.index.to_numpy(), g["sum"].to_numpy(), g["count"].to_numpy()):
            prev = acc.get(u)
            if prev is None:
                acc[u] = [float(s), int(n)]
            else:
                prev[0] += float(s)
                prev[1] += int(n)

    for chunk in _iter_csv_chunks(handle, "trace"):
        if chunk.empty:
            continue
        unit = pd.to_numeric(chunk["unit_id"], errors="coerce")
        hop = pd.to_numeric(chunk["hop"], errors="coerce")
        rtt = pd.to_numeric(chunk["rtt_avg"], errors="coerce")
        succ = pd.to_numeric(chunk["successes"], errors="coerce")
        addr = chunk["hop_address"]
        mask = (unit.notna() & hop.notna() & (hop > 0) & (rtt > 0) & (succ > 0) &
                addr.notna() & chunk["dtime"].notna() & chunk["target"].notna() &
                chunk["protocol"].notna())
        if not mask.any():
            continue
        sub = chunk.loc[mask, ["unit_id", "dtime", "target", "protocol", "hop",
                               "hop_address", "rtt_avg"]].copy()
        uniq = sub["hop_address"].astype(str).unique()
        for value in uniq:
            if value not in addr_cache:
                addr_cache[value] = _is_public_addr(value)
        keep = sub["hop_address"].astype(str).map(addr_cache).to_numpy(dtype=bool)
        sub = sub.loc[keep]
        if sub.empty:
            continue
        sub["unit_id"] = pd.to_numeric(sub["unit_id"], errors="coerce").astype("int64")
        sub["hop"] = pd.to_numeric(sub["hop"], errors="coerce")
        sub["rtt_avg"] = pd.to_numeric(sub["rtt_avg"], errors="coerce")
        if carry is not None and not carry.empty:
            sub = pd.concat([carry, sub], ignore_index=True)
        last = sub.iloc[-1]
        last_key = (str(int(last["unit_id"])) + "|" + str(last["dtime"]) + "|" +
                    str(last["target"]) + "|" + str(last["protocol"]))
        k = (sub["unit_id"].astype(str) + "|" + sub["dtime"].astype(str) + "|" +
             sub["target"].astype(str) + "|" + sub["protocol"].astype(str))
        is_last = (k == last_key).to_numpy()
        if (~is_last).any():
            consume(sub.loc[~is_last])
        carry = sub.loc[is_last]
    if carry is not None and not carry.empty:
        consume(carry)
    rows = [{"unit_id": u, "avg_ms": s / n, "n_tests": n}
            for u, (s, n) in acc.items() if n > 0]
    return pd.DataFrame(rows, columns=["unit_id", "avg_ms", "n_tests"])


def _empty(kind):
    return pd.DataFrame(columns=["unit_id", "avg_ms", "n_tests"])


def _write_month(entry, udp_df, trace_df, meta):
    y = int(entry["year"])
    m = int(entry["month"])
    stem = f"{y:04d}-{m:02d}"
    UDP_DIR.mkdir(parents=True, exist_ok=True)
    TRACE_DIR.mkdir(parents=True, exist_ok=True)
    META_DIR.mkdir(parents=True, exist_ok=True)
    up = UDP_DIR / f"{stem}.parquet"
    tp = TRACE_DIR / f"{stem}.parquet"
    tmp = up.with_suffix(".tmp")
    udp_df.to_parquet(tmp, index=False)
    tmp.replace(up)
    tmp = tp.with_suffix(".tmp")
    trace_df.to_parquet(tmp, index=False)
    tmp.replace(tp)
    mp = META_DIR / f"{stem}.json"
    tmp = mp.with_suffix(".tmp")
    tmp.write_text(json.dumps(meta, indent=2))
    tmp.replace(mp)


def process_entry(entry, force=False):
    y = int(entry["year"])
    m = int(entry["month"])
    stem = f"{y:04d}-{m:02d}"
    meta_path = META_DIR / f"{stem}.json"
    if (not force and meta_path.exists() and
            (UDP_DIR / f"{stem}.parquet").exists() and
            (TRACE_DIR / f"{stem}.parquet").exists()):
        meta = json.loads(meta_path.read_text())
        meta["cached"] = True
        return meta
    last_err = None
    for attempt in range(3):
        tar_path = None
        try:
            tar_path = download_tarball(entry)
            udp_df = None
            trace_df = None
            udp_found = False
            trace_found = False
            n_members = 0
            with tarfile.open(tar_path, mode="r|gz") as tf:
                for member in tf:
                    n_members += 1
                    base = os.path.basename(member.name)
                    match = MEMBER_RE.match(base)
                    if not match:
                        continue
                    kind = match.group(1)
                    if kind == "udplatency" and not udp_found:
                        handle = tf.extractfile(member)
                        if handle is not None:
                            udp_df = process_udp(handle)
                            udp_found = True
                    elif kind == "traceroute" and not trace_found:
                        handle = tf.extractfile(member)
                        if handle is not None:
                            trace_df = process_trace(handle, {})
                            trace_found = True
                    if udp_found and trace_found:
                        break
            if tar_path is not None and not os.environ.get("TRENDS_KEEP_RAW"):
                tar_path.unlink()
            tar_path = None
            if udp_df is None:
                udp_df = _empty("udp")
            if trace_df is None:
                trace_df = _empty("trace")
            meta = {
                "year": y,
                "month": m,
                "key": entry["key"],
                "udp_found": bool(udp_found),
                "trace_found": bool(trace_found),
                "udp_units": int(len(udp_df)),
                "trace_units": int(len(trace_df)),
                "udp_tests": int(udp_df["n_tests"].sum()) if len(udp_df) else 0,
                "trace_tests": int(trace_df["n_tests"].sum()) if len(trace_df) else 0,
                "members_scanned": n_members,
                "cached": False,
            }
            _write_month(entry, udp_df, trace_df, meta)
            return meta
        except Exception as exc:
            last_err = exc
            if tar_path is not None and not os.environ.get("TRENDS_KEEP_RAW"):
                try:
                    tar_path.unlink()
                except Exception:
                    pass
            time.sleep(min(30, 2 ** attempt))
    raise RuntimeError(f"{stem}: {last_err}")


def run_months(entries, workers=None, force=False):
    if not entries:
        return []
    workers = workers or C.MAX_WORKERS
    if workers <= 1:
        results = []
        for e in entries:
            t = time.time()
            meta = process_entry(e, force=force)
            meta["seconds"] = round(time.time() - t, 1)
            print(meta, flush=True)
            results.append(meta)
        return results
    results = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(process_entry, e, force): e for e in entries}
        for fut in as_completed(futs):
            e = futs[fut]
            try:
                meta = fut.result()
                meta["seconds"] = None
                print(f"{meta['year']:04d}-{meta['month']:02d} "
                      f"udp={meta['udp_found']}({meta['udp_units']}) "
                      f"trace={meta['trace_found']}({meta['trace_units']})"
                      f"{' cached' if meta.get('cached') else ''}", flush=True)
                results.append(meta)
            except Exception as exc:
                print(f"FAILED {e['year']}-{e['month']:02d}: {exc}", flush=True,
                      file=sys.stderr)
                results.append({"year": int(e["year"]), "month": int(e["month"]),
                                "error": str(exc)})
    return results


def load_month_frame(kind, meta_entries):
    d = UDP_DIR if kind == "udp" else TRACE_DIR
    frames = []
    for meta in sorted(meta_entries, key=lambda x: (x["year"], x["month"])):
        if not meta.get(f"{kind}_found"):
            continue
        y, m = int(meta["year"]), int(meta["month"])
        p = d / f"{y:04d}-{m:02d}.parquet"
        if not p.exists():
            continue
        df = pd.read_parquet(p)
        if df.empty:
            continue
        df = df.assign(year=y, month=m,
                       month_str=f"{y:04d}-{m:02d}")
        frames.append(df)
    if not frames:
        return pd.DataFrame(columns=["unit_id", "avg_ms", "n_tests", "year",
                                     "month", "month_str", "isp"])
    return pd.concat(frames, ignore_index=True)


def attach_isp(df):
    if df.empty:
        return df.assign(isp=pd.Series(dtype="object"))
    pieces = []
    for month_str, sub in df.groupby("month_str"):
        p = C.UNITS / f"{month_str}.parquet"
        if p.exists():
            meta = pd.read_parquet(p, columns=["unit_id", "isp"])
            pieces.append(sub.merge(meta, on="unit_id", how="left"))
        else:
            pieces.append(sub.assign(isp=np.nan))
    return pd.concat(pieces, ignore_index=True)


def annual_provider_series(df, providers):
    if df.empty:
        return pd.DataFrame(columns=["provider", "year", "mean_ms", "median_ms",
                                     "n_units", "n_units_months", "n_months"])
    sub = df[df["isp"].isin(providers)].copy()
    if sub.empty:
        return pd.DataFrame(columns=["provider", "year", "mean_ms", "median_ms",
                                     "n_units", "n_units_months", "n_months"])
    unit_year = (sub.groupby(["isp", "unit_id", "year"], as_index=False)
                 .agg(unit_ms=("avg_ms", "mean"), n_months=("month", "nunique")))
    rows = []
    for (isp, year), g in unit_year.groupby(["isp", "year"]):
        vals = g["unit_ms"].to_numpy(dtype=float)
        rows.append({
            "provider": isp,
            "year": int(year),
            "mean_ms": float(np.mean(vals)),
            "median_ms": float(np.median(vals)),
            "n_units": int(len(vals)),
            "n_units_months": int(g["n_months"].sum()),
            "n_months": int(sub[(sub["isp"] == isp) & (sub["year"] == year)]["month"].nunique()),
        })
    return pd.DataFrame(rows).sort_values(["provider", "year"]).reset_index(drop=True)


def monthly_provider_series(df, providers):
    cols = ["provider", "year", "month", "date", "mean_ms", "median_ms",
            "n_units", "n_tests"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    sub = df[df["isp"].isin(providers)].copy()
    if sub.empty:
        return pd.DataFrame(columns=cols)
    g = (sub.groupby(["isp", "year", "month"], as_index=False)
         .agg(mean_ms=("avg_ms", "mean"), median_ms=("avg_ms", "median"),
              n_units=("unit_id", "nunique"), n_tests=("n_tests", "sum")))
    g = g.rename(columns={"isp": "provider"})
    g["date"] = pd.to_datetime(dict(year=g["year"], month=g["month"], day=1))
    return g[cols].sort_values(["provider", "date"]).reset_index(drop=True)


def plot_latency(series, paper_values, title, ylabel, out_path, footnote):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import dates as mdates
    from matplotlib import font_manager

    available = {f.name for f in font_manager.fontManager.ttflist}
    family = "Times New Roman" if "Times New Roman" in available else "Nimbus Roman"
    if family not in available:
        family = "Liberation Serif"
    plt.rcParams.update({"font.family": family, "font.size": 11,
                         "axes.titlesize": 13, "axes.labelsize": 12,
                         "xtick.labelsize": 10, "ytick.labelsize": 10,
                         "legend.fontsize": 8})

    providers = list(paper_values)
    colors = {p: f"C{i}" for i, p in enumerate(providers)}
    fig, ax = plt.subplots(figsize=(14, 7.5))
    for p in providers:
        sub = series[(series["provider"] == p) & (series["n_units"] >= 10)].sort_values("date")
        if not sub.empty:
            ax.plot(sub["date"], sub["median_ms"], marker="o", linewidth=1.5,
                    markersize=2.8, color=colors[p], label=f"{p} measured")
        ax.axhline(paper_values[p], linestyle="--", linewidth=1.3,
                   color=colors[p], alpha=0.8,
                   label=f"{p} paper ({paper_values[p]:.2f} ms)")
    ax.set_xlim(pd.Timestamp("2011-01-01"), pd.Timestamp("2023-12-31"))
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.set_xlabel("Year")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(True, alpha=0.25)
    ax.legend(fontsize=8, ncol=2, loc="center left",
              bbox_to_anchor=(1.01, 0.5), framealpha=0.9)
    fig.text(0.01, 0.01, footnote, fontsize=8, color="#444444")
    fig.tight_layout(rect=(0, 0.035, 1, 1))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", nargs="*", default=None,
                    help="YYYY-MM filters (default: all inventory months)")
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--plot-only", action="store_true")
    ap.add_argument("--no-plot", action="store_true")
    args = ap.parse_args()
    entries = inventory()
    if args.months:
        wanted = set(args.months)
        entries = [e for e in entries
                   if f"{int(e['year']):04d}-{int(e['month']):02d}" in wanted]
    if not args.plot_only:
        run_months(entries, workers=args.workers, force=args.force)
    meta = []
    for p in sorted(META_DIR.glob("*.json")):
        meta.append(json.loads(p.read_text()))
    if args.months:
        wanted = set(args.months)
        meta = [m for m in meta if f"{int(m['year']):04d}-{int(m['month']):02d}" in wanted]
    if not meta:
        print("no processed months", file=sys.stderr)
        return
    providers = list(PAPER_LATENCY)
    summary = []
    for kind, title, ylabel, fname in [
        ("udp", "UDP latency measurement test, 2011-2023",
         "Latency (ms; monthly median across units)", "fig09_udp_latency_2011_2023.png"),
        ("trace", "Traceroute first-public-hop latency, 2011-2023",
         "Latency (ms; monthly median across units)", "fig10_traceroute_latency_2011_2023.png"),
    ]:
        selected = [m for m in meta if m.get(f"{kind}_found") and m.get(f"{kind}_units", 0) > 0]
        pd.DataFrame(selected).to_csv(C.OUT / f"{kind}_latency_coverage.csv", index=False)
        raw = load_month_frame(kind, selected)
        raw = attach_isp(raw)
        out_csv = C.OUT / f"{kind}_latency_unit_month.csv"
        raw.to_csv(out_csv, index=False)
        annual = annual_provider_series(raw, providers)
        annual.to_csv(C.OUT / f"{kind}_latency_provider_year.csv", index=False)
        series = monthly_provider_series(raw, providers)
        series.to_csv(C.OUT / f"{kind}_latency_provider_month.csv", index=False)
        summary.append(annual.assign(kind=kind))
        if not args.no_plot:
            if kind == "udp":
                note = ("Monthly values for all available months (2011-2023); median across units; "
                        "dashed lines are paper Table 4 averages.")
            else:
                note = ("Monthly values for all available months (traceroute from July 2014); "
                        "median first-public-hop RTT across units; providers with <10 profiled "
                        "units omitted. Dashed lines are paper Table 4 averages.")
            plot_latency(series, PAPER_LATENCY, title, ylabel,
                         PLOT_DIR / fname, note)
    pd.concat(summary, ignore_index=True).to_csv(
        C.OUT / "latency_provider_year_both.csv", index=False)
    avail = pd.DataFrame(meta)
    avail.to_csv(C.OUT / "latency_month_coverage.csv", index=False)
    print(f"wrote plots to {PLOT_DIR}, csvs to {C.OUT}", flush=True)


if __name__ == "__main__":
    main()
